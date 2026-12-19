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

from modules.mlx_lock import MLX_LOCK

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
        self._stop = threading.Event()
        self._say_proc = None
        self.level = 0.0                      # volume atual da fala (para o avatar)
        self.sample_rate = 48000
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
            if self._stop.is_set():
                return
            if not has_internal:
                # Se a API interna mudar, usa o streaming público (sem tom).
                yield from _locked(self._tts.stream(group, self.voice), self._stop)
                continue
            # Mesmo caminho do engine.stream(), mas com o tom configurado.
            state, pending = {}, []
            patches = self._tts._patches(group, self.voice, 697, self.steps,
                                         self.tone, "cosine125_180")
            for patch in _locked(patches, self._stop):
                pending.append(patch)
                if len(pending) == 2:            # ~320 ms de áudio
                    with MLX_LOCK:
                        audio = self._tts.vocoder.decode(mx.concatenate(pending, axis=1), state)
                    pending.clear()
                    yield audio
            if pending and not self._stop.is_set():
                with MLX_LOCK:
                    audio = self._tts.vocoder.decode(pending[0], state)
                yield audio

    # ---------- Kokoro ----------
    def _kokoro_chunks(self, text: str):
        self.sample_rate = 24000
        yield from _locked(self._tts.generate_stream(
            text, voice=self.cfg.get("kokoro_voice", "pm_alex"),
            speed=float(self.cfg.get("speed", 1.0)), sample_rate=24000), self._stop)

    # ---------- comum ----------
    def warmup(self) -> None:
        if self._tts is None:
            return
        try:
            self._stop.clear()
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

    def stop(self) -> None:
        """Interrompe a fala atual (pode ser chamado de qualquer thread)."""
        self._stop.set()
        if self._say_proc is not None and self._say_proc.poll() is None:
            self._say_proc.terminate()

    def speak(self, text: str) -> bool:
        """Fala o texto. Retorna True se foi interrompido."""
        self._stop.clear()
        text = clean_for_speech(text)
        if not text:
            return False
        try:
            if self.engine == "say":
                self._speak_say(text)
            else:
                try:
                    self._play_stream(text)
                except Exception as e:
                    print(f"[tts] erro no {self.engine} ({e}); usando a voz do macOS.")
                    self._speak_say(text)
        finally:
            self.level = 0.0
        return self._stop.is_set()

    def _speak_say(self, text: str) -> None:
        self._say_proc = subprocess.Popen(["say", "-v", self.say_voice, text])
        while self._say_proc.poll() is None:
            self.level = 0.3                    # sem nível real: boca média
            if self._stop.wait(0.05):
                self._say_proc.terminate()
                break
        self._say_proc = None

    def _play_stream(self, text: str) -> None:
        import sounddevice as sd

        q: "queue.Queue" = queue.Queue(maxsize=12)
        error: list = []
        stop = self._stop

        def put(item):
            while True:
                try:
                    q.put(item, timeout=0.1)
                    return
                except queue.Full:
                    if stop.is_set():           # ninguém mais vai ler: abre espaço
                        try:
                            q.get_nowait()
                        except queue.Empty:
                            pass

        def produce():
            try:
                for chunk in self._chunks(text):
                    if stop.is_set():
                        break
                    put(np.asarray(chunk, dtype=np.float32).reshape(-1, 1))
            except Exception as e:          # repassa o erro para a thread principal
                error.append(e)
            finally:
                put(None)

        threading.Thread(target=produce, daemon=True).start()

        def get():
            while not stop.is_set():
                try:
                    return q.get(timeout=0.1)
                except queue.Empty:
                    continue
            return None

        first = get()                       # espera o 1º pedaço para saber a taxa
        if first is not None:
            piece = max(1, self.sample_rate // 20)      # escreve em pedaços de 50 ms
            with sd.OutputStream(samplerate=self.sample_rate, channels=1,
                                 dtype="float32") as out:
                chunk = first
                while chunk is not None:
                    for i in range(0, len(chunk), piece):
                        if stop.is_set():
                            out.abort()
                            return
                        sub = chunk[i:i + piece]
                        self.level = float(np.sqrt(np.mean(sub ** 2)))
                        out.write(sub)
                    chunk = get()
        if error and not stop.is_set():
            raise error[0]


def _locked(iterator, stop: threading.Event):
    """Avança um gerador MLX segurando a trava só durante cada passo."""
    it = iter(iterator)
    while not stop.is_set():
        with MLX_LOCK:
            item = next(it, _END)
        if item is _END:
            return
        yield item


_END = object()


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
