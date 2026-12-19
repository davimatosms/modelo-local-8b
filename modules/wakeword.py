"""Palavra de ativação do Rio.

Dois motores (escolha em config.yaml -> wakeword.engine):

  whisper       Ativa pelo NOME em português. Fica atento a qualquer fala,
                transcreve com o Whisper que já está carregado e só responde se
                o nome ("Rio") estiver entre as primeiras palavras. Permite
                falar tudo de uma vez: "Rio, abre o Safari".
                Custo: o Whisper roda sempre que alguém fala perto do Mac.

  openwakeword  Modelo dedicado e levíssimo (~0% de CPU). Precisa de um
                modelo treinado para a palavra (ex.: models/hey_rio.onnx).
"""
import queue
import re
import unicodedata
from collections import deque
from typing import Optional

import numpy as np

SAMPLE_RATE = 16000
FRAME = 1280            # 80 ms, tamanho ideal para o openWakeWord


def normalize(word: str) -> str:
    word = unicodedata.normalize("NFKD", word.lower())
    word = "".join(c for c in word if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", word)


# "Rio de Janeiro", "Rio Grande"... são lugares, não chamadas.
NOT_A_CALL = ("de janeiro", "grande", "branco", "negro", "claro", "verde", "preto",
              "olympics", "carnival")


def split_wake(text: str, names: list[str], max_position: int = 3) -> Optional[str]:
    """Se o nome aparece entre as primeiras palavras, devolve o resto da frase
    (o pedido, possivelmente vazio). Senão, devolve None."""
    words = text.split()
    targets = {normalize(n) for n in names}
    for i, w in enumerate(words[:max_position]):
        after = " ".join(normalize(x) for x in words[i + 1:i + 3])
        if normalize(w) in targets and not after.startswith(NOT_A_CALL):
            rest = " ".join(words[i + 1:])
            return rest.lstrip(" ,.!?;:-").strip()
    return None


class NameListener:
    """Ativação pelo nome usando o Whisper."""

    def __init__(self, cfg: dict, stt, audio_cfg: dict):
        self.stt = stt
        self.names = cfg.get("names", ["rio"])
        self.max_position = int(cfg.get("max_position", 3))
        self.audio_cfg = {k: v for k, v in audio_cfg.items() if k != "wait_seconds"}
        self.noise_floor: Optional[float] = None

    def wait(self) -> str:
        """Bloqueia até ouvir o nome. Devolve o pedido dito junto ('' se só chamou)."""
        from modules.audio import record_utterance

        while True:
            state: dict = {}
            audio = record_utterance(**self.audio_cfg, wait_seconds=None,
                                     noise_floor=self.noise_floor, state=state)
            if self.noise_floor is None and "noise_floor" in state:
                self.noise_floor = state["noise_floor"]
            if audio is None:
                continue
            text = self.stt.transcribe(audio)
            if not text:
                continue
            command = split_wake(text, self.names, self.max_position)
            if command is not None:
                return command
            print(f"  (ignorado: {text})")


class WakeWordListener:
    """Ativação com modelo dedicado do openWakeWord."""

    def __init__(self, cfg: dict):
        import os

        import openwakeword
        from openwakeword.model import Model
        from openwakeword.utils import download_models

        model = cfg.get("model", "hey_jarvis")
        self.threshold = float(cfg.get("threshold", 0.5))
        if os.path.exists(model):                       # modelo treinado por você
            self.name = os.path.splitext(os.path.basename(model))[0]
        else:                                           # modelo pronto
            self.name = model
            folder = os.path.join(os.path.dirname(openwakeword.__file__),
                                  "resources", "models")
            have = os.listdir(folder) if os.path.isdir(folder) else []
            if not any(model in f for f in have):
                download_models([f"{model}_v0.1"])
        # No Mac não existe tflite: usamos ONNX.
        self.model = Model(wakeword_models=[model], inference_framework="onnx",
                           vad_threshold=float(cfg.get("vad_threshold", 0.5)))
        self.noise_floor: Optional[float] = None
        self._levels = deque(maxlen=60)                 # ~5 s de níveis de áudio

    def wait(self) -> str:
        """Bloqueia até ouvir a palavra de ativação. Devolve '' (sem pedido junto)."""
        import sounddevice as sd

        q: "queue.Queue[np.ndarray]" = queue.Queue()

        def callback(indata, frames, time_info, status):
            q.put(indata[:, 0].copy())

        self.model.reset()
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                            blocksize=FRAME, callback=callback):
            while True:
                frame = q.get()
                self._levels.append(float(np.sqrt(np.mean(
                    (frame.astype(np.float32) / 32768.0) ** 2))))
                score = self.model.predict(frame).get(self.name, 0.0)
                if score >= self.threshold:
                    self.noise_floor = float(np.percentile(self._levels, 20))
                    self.model.reset()
                    return ""


def make_listener(config: dict, stt=None):
    cfg = config["wakeword"]
    if cfg.get("engine", "whisper") == "openwakeword":
        return WakeWordListener(cfg)
    return NameListener(cfg, stt, config.get("audio", {}))


if __name__ == "__main__":
    # Teste isolado:  python -m modules.wakeword
    from pathlib import Path

    import yaml

    from modules.audio import chime

    config = yaml.safe_load((Path(__file__).parent.parent / "config.yaml").read_text())
    stt = None
    if config["wakeword"].get("engine", "whisper") == "whisper":
        from modules.stt import Transcriber
        stt = Transcriber(config["stt"])
        print("Carregando o Whisper...")
        stt.warmup()
    listener = make_listener(config, stt)
    print("Chame o Rio (ex.: 'Rio, what time is it?'). Ctrl+C sai.")
    try:
        while True:
            command = listener.wait()
            chime("Tink")
            print(f"Ativado! pedido: {command!r}")
    except KeyboardInterrupt:
        pass
