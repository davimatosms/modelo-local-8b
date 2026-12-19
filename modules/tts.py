"""Síntese de voz (boca do Rio).

Motores (config.yaml -> tts.engine):
  - caramel: Caramel-2 (1.1B, MLX). Voz muito humana, só em INGLÊS.
             Vozes: caramel-2-male / caramel-2-female.
             Tons: normal, thinking, happy, excited, serious, shout.
  - kokoro:  Kokoro-82M (MLX). Leve, tem vozes PT-BR (pm_alex, pf_dora...).
  - say:     voz nativa do macOS. Zero RAM extra; usada como reserva.

O áudio é gerado numa thread enquanto toca num fluxo contínuo de saída,
para o Rio começar a falar rápido e sem cortes entre os pedaços.
"""
import queue
import re
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent

# Remove o que não deve ser lido em voz alta (markdown, emojis, URLs).
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]")
_URL = re.compile(r"https?://\S+")
_MD = re.compile(r"[*_#`>|]+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def clean_for_speech(text: str) -> str:
    text = _URL.sub("link", text)
    text = _EMOJI.sub("", text)
    text = _MD.sub("", text)
    text = re.sub(r"^\s*[-•]\s*", "", text, flags=re.M)   # marcadores de lista
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def sentence_groups(text: str, max_sentences: int = 2) -> list[str]:
    """O Caramel erra menos com 1–3 frases por vez: divide respostas longas."""
    sentences = [s for s in _SENTENCE.split(text) if s.strip()]
    return [" ".join(sentences[i:i + max_sentences])
            for i in range(0, len(sentences), max_sentences)]


class Speaker:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.engine = cfg.get("engine", "caramel")
        self.say_voice = cfg.get("say_voice", "Samantha")
        self._tts = None
        try:
            if self.engine == "caramel":
                self._load_caramel()
            elif self.engine == "kokoro":
                from kokoro_mlx import KokoroTTS
                self._tts = KokoroTTS.from_pretrained(
                    cfg.get("kokoro_model", "mlx-community/Kokoro-82M-bf16"))
        except Exception as e:
            print(f"[tts] {self.engine} indisponível ({e}); usando a voz do macOS.")
            self.engine = "say"

    # ---------- Caramel-2 ----------
    def _load_caramel(self):
        caramel_dir = (ROOT / self.cfg.get("caramel_dir", "vendor/caramel-2")).resolve()
        if not (caramel_dir / "caramel.py").exists():
            raise FileNotFoundError(
                f"Caramel-2 não encontrado em {caramel_dir}. Rode: bash scripts/setup_caramel.sh")
        if str(caramel_dir) not in sys.path:
            sys.path.insert(0, str(caramel_dir))
        import caramel
        self._caramel = caramel
        self._tts = caramel.CaramelEngine(caramel_dir / "weights")
        self.sample_rate = caramel.SAMPLE_RATE
        self.voice = self.cfg.get("voice", "caramel-2-male")
        self.tone = self.cfg.get("tone", "normal")
        self.steps = int(self.cfg.get("steps", 7))

    def _caramel_chunks(self, text: str):
        import mlx.core as mx
        has_internal = hasattr(self._tts, "_patches") and hasattr(self._tts, "vocoder")
        for group in sentence_groups(text):
            if not has_internal:
                # Se a API interna mudar, usa o streaming público (sem tom).
                yield from self._tts.stream(group, self.voice)
                continue
            # Mesmo caminho do engine.stream(), mas com o tom configurado.
            state, pending = {}, []
            for patch in self._tts._patches(group, self.voice, 697, self.steps,
                                            self.tone, "cosine125_180"):
                pending.append(patch)
                if len(pending) == 2:            # ~320 ms de áudio
                    yield self._tts.vocoder.decode(mx.concatenate(pending, axis=1), state)
                    pending.clear()
            if pending:
                yield self._tts.vocoder.decode(pending[0], state)

    # ---------- Kokoro ----------
    def _kokoro_chunks(self, text: str):
        self.sample_rate = 24000
        yield from self._tts.generate_stream(
            text, voice=self.cfg.get("kokoro_voice", "pm_alex"),
            speed=float(self.cfg.get("speed", 1.0)), sample_rate=24000)

    # ---------- comum ----------
    def warmup(self) -> None:
        if self._tts is None:
            return
        try:
            for _ in self._chunks("Hi."):
                pass
        except Exception as e:
            print(f"[tts] {self.engine} falhou no teste ({type(e).__name__}: {e}); "
                  "usando a voz do macOS.")
            self.engine, self._tts = "say", None

    def _chunks(self, text: str):
        if self.engine == "caramel":
            return self._caramel_chunks(text)
        return self._kokoro_chunks(text)

    def speak(self, text: str) -> None:
        text = clean_for_speech(text)
        if not text:
            return
        if self.engine == "say":
            subprocess.run(["say", "-v", self.say_voice, text])
            return
        try:
            self._play_stream(text)
        except Exception as e:
            print(f"[tts] erro no {self.engine} ({e}); usando a voz do macOS.")
            subprocess.run(["say", "-v", self.say_voice, text])

    def _play_stream(self, text: str) -> None:
        import sounddevice as sd

        q: "queue.Queue" = queue.Queue(maxsize=8)
        error: list = []

        def produce():
            try:
                for chunk in self._chunks(text):
                    q.put(np.asarray(chunk, dtype=np.float32).reshape(-1, 1))
            except Exception as e:          # repassa o erro para a thread principal
                error.append(e)
            finally:
                q.put(None)

        threading.Thread(target=produce, daemon=True).start()
        first = q.get()                     # espera o 1º pedaço para saber a taxa
        if first is not None:
            with sd.OutputStream(samplerate=self.sample_rate, channels=1,
                                 dtype="float32") as out:
                out.write(first)
                while (chunk := q.get()) is not None:
                    out.write(chunk)
        if error:
            raise error[0]


if __name__ == "__main__":
    # Teste isolado:  python -m modules.tts "optional text"
    import time

    import yaml

    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    print("Carregando a voz...")
    spk = Speaker(cfg["tts"])
    spk.warmup()
    frase = " ".join(sys.argv[1:]) or (
        "Hey Davi! I'm Rio. I can hear you and talk back now. What can I do for you?")
    t0 = time.time()
    spk.speak(frase)
    print(f"[{spk.engine}] {time.time()-t0:.1f}s para falar")
