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
import threading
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


# Palavras que, ditas enquanto o Rio fala, mandam ele parar.
STOP_WORDS = {"stop", "wait", "enough", "quiet", "shut", "pause", "cancel", "hold", "okay", "ok"}
STOP_PHRASES = {"", "stop", "wait", "enough", "quiet", "be quiet", "shut up", "pause",
                "cancel", "hold on", "stop talking", "never mind", "nevermind", "okay",
                "ok", "thanks", "thank you", "got it", "stop it", "please stop", "stop please"}


def interrupt_decision(heard: str, names: list[str], spoken: str,
                       max_position: int = 3) -> Optional[tuple[str, str]]:
    """Decide se o que foi ouvido durante a fala do Rio é uma interrupção.

    `spoken` é o texto que o Rio está falando: o microfone também ouve a voz
    dele, então palavras que estão na fala dele não contam como interrupção.
    Retorna None (não é interrupção), ("stop", "") ou ("command", pedido);
    ("command", "") quando você só chamou "Rio" (ele para e escuta o pedido).
    """
    spoken_words = {normalize(w) for w in spoken.split()}
    targets = {normalize(n) for n in names}
    words = heard.split()
    norm = [normalize(w) for w in words]

    for i, w in enumerate(norm[:max_position]):
        if w in targets and w not in spoken_words:
            rest = " ".join(words[i + 1:]).lstrip(" ,.!?;:-").strip()
            if not normalize_phrase(rest):
                return ("command", "")          # só chamou "Rio": para e escuta
            if normalize_phrase(rest) in STOP_PHRASES:
                return ("stop", "")
            return ("command", rest)
    if norm and norm[0] in STOP_WORDS and norm[0] not in spoken_words:
        return ("stop", "")
    return None


def normalize_phrase(text: str) -> str:
    return " ".join(normalize(w) for w in text.split() if normalize(w))


class NameListener:
    """Ativação pelo nome usando o Whisper e o microfone contínuo."""

    def __init__(self, cfg: dict, stt, audio_cfg: dict, mic=None):
        self.stt = stt
        self.mic = mic
        self.names = cfg.get("names", ["rio"])
        self.max_position = int(cfg.get("max_position", 3))
        self.audio_cfg = {k: v for k, v in audio_cfg.items() if k != "wait_seconds"}
        self.noise_floor: Optional[float] = None

    def _record(self, cancel):
        from modules.audio import record_utterance, segment_speech

        state: dict = {}
        if self.mic is None:            # modo simples (sem microfone contínuo)
            audio = record_utterance(**self.audio_cfg, wait_seconds=None,
                                     noise_floor=self.noise_floor, state=state)
        else:
            audio = segment_speech(self.mic.blocks(cancel), **self.audio_cfg,
                                   wait_seconds=None, noise_floor=self.noise_floor,
                                   state=state)
        if self.noise_floor is None and "noise_floor" in state:
            self.noise_floor = state["noise_floor"]
        return audio

    def wait(self, cancel: Optional[threading.Event] = None) -> Optional[str]:
        """Bloqueia até ouvir o nome. Devolve o pedido dito junto ('' se só
        chamou), ou None se `cancel` foi acionado."""
        while cancel is None or not cancel.is_set():
            audio = self._record(cancel)
            if cancel is not None and cancel.is_set():
                return None
            if audio is None:
                continue
            text = self.stt.transcribe(audio)
            if not text:
                continue
            command = split_wake(text, self.names, self.max_position)
            if command is not None:
                return command
            print(f"  (ignorado: {text})")
        return None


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

    def wait(self, cancel: Optional[threading.Event] = None) -> Optional[str]:
        """Bloqueia até ouvir a palavra de ativação. Devolve '' (sem pedido junto),
        ou None se `cancel` foi acionado."""
        import sounddevice as sd

        q: "queue.Queue[np.ndarray]" = queue.Queue()

        def callback(indata, frames, time_info, status):
            q.put(indata[:, 0].copy())

        self.model.reset()
        with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                            blocksize=FRAME, callback=callback):
            while cancel is None or not cancel.is_set():
                try:
                    frame = q.get(timeout=0.1)
                except queue.Empty:
                    continue
                self._levels.append(float(np.sqrt(np.mean(
                    (frame.astype(np.float32) / 32768.0) ** 2))))
                score = self.model.predict(frame).get(self.name, 0.0)
                if score >= self.threshold:
                    self.noise_floor = float(np.percentile(self._levels, 20))
                    self.model.reset()
                    return ""
        return None


def make_listener(config: dict, stt=None, mic=None):
    cfg = config["wakeword"]
    if cfg.get("engine", "whisper") == "openwakeword":
        return WakeWordListener(cfg)
    return NameListener(cfg, stt, config.get("audio", {}), mic=mic)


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
