"""Síntese de voz (boca do Jarvis).

Motores:
  - kokoro: Kokoro-82M via MLX, voz neural em PT-BR (pf_dora, pm_alex, pm_santa).
  - say:    voz nativa do macOS (ex.: Luciana). Zero RAM extra; usado como reserva.

A geração é feita frase a frase numa thread enquanto a anterior toca,
para o Jarvis começar a falar rápido.
"""
import queue
import re
import subprocess
import threading

# Remove o que não deve ser lido em voz alta (markdown, emojis, URLs).
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]")
_URL = re.compile(r"https?://\S+")
_MD = re.compile(r"[*_#`>|]+")


def clean_for_speech(text: str) -> str:
    text = _URL.sub("link", text)
    text = _EMOJI.sub("", text)
    text = _MD.sub("", text)
    text = re.sub(r"^\s*[-•]\s*", "", text, flags=re.M)   # marcadores de lista
    text = re.sub(r"\s+", " ", text)
    return text.strip()


class Speaker:
    def __init__(self, cfg: dict):
        self.engine = cfg.get("engine", "kokoro")
        self.voice = cfg.get("voice", "pf_dora")
        self.speed = float(cfg.get("speed", 1.0))
        self.say_voice = cfg.get("say_voice", "Luciana")
        self._tts = None
        if self.engine == "kokoro":
            try:
                from kokoro_mlx import KokoroTTS
                self._tts = KokoroTTS.from_pretrained(
                    cfg.get("model", "mlx-community/Kokoro-82M-bf16"))
            except Exception as e:
                print(f"[tts] Kokoro indisponível ({e}); usando a voz do macOS.")
                self.engine = "say"

    def warmup(self) -> None:
        if self._tts is not None:
            self._tts.generate("Oi.", voice=self.voice, speed=self.speed)

    def speak(self, text: str) -> None:
        text = clean_for_speech(text)
        if not text:
            return
        if self.engine == "say":
            subprocess.run(["say", "-v", self.say_voice, text])
            return
        try:
            self._speak_kokoro(text)
        except Exception as e:
            print(f"[tts] erro no Kokoro ({e}); usando a voz do macOS.")
            subprocess.run(["say", "-v", self.say_voice, text])

    def _speak_kokoro(self, text: str) -> None:
        import sounddevice as sd

        q: "queue.Queue" = queue.Queue(maxsize=4)
        sr = 24000
        error: list = []

        def produce():
            try:
                for chunk in self._tts.generate_stream(
                        text, voice=self.voice, speed=self.speed, sample_rate=sr):
                    q.put(chunk)
            except Exception as e:      # repassa o erro para a thread principal
                error.append(e)
            finally:
                q.put(None)

        threading.Thread(target=produce, daemon=True).start()
        while (chunk := q.get()) is not None:
            sd.play(chunk, sr, blocking=True)
        if error:
            raise error[0]


if __name__ == "__main__":
    # Teste isolado da Fase 3:  python -m modules.tts "texto opcional"
    import sys
    import time
    from pathlib import Path

    import yaml

    cfg = yaml.safe_load((Path(__file__).parent.parent / "config.yaml").read_text())
    print("Carregando a voz (no primeiro uso o modelo é baixado)...")
    spk = Speaker(cfg["tts"])
    spk.warmup()
    frase = " ".join(sys.argv[1:]) or (
        "Olá, Davi! Eu sou o Jarvis. Agora eu consigo ouvir e falar com você. "
        "Como posso ajudar?")
    t0 = time.time()
    spk.speak(frase)
    print(f"[{spk.engine}] {time.time()-t0:.1f}s para falar")
