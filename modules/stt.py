"""Transcrição local com mlx-whisper (acelerado no Apple Silicon)."""
import time

import numpy as np

from modules.mlx_lock import MLX_LOCK

# Frases que o Whisper costuma "alucinar" quando recebe silêncio ou ruído.
HALLUCINATIONS = {
    "legendas pela comunidade amara.org",
    "obrigado.", "obrigado por assistir.", "obrigada.",
    "tchau.", "...", "",
    "thank you.", "thanks for watching!", "thanks for watching.", "you",
    "bye.", "thank you for watching.",
}


class Transcriber:
    def __init__(self, cfg: dict):
        import mlx_whisper  # import aqui: só carrega quando a voz é usada
        self._mlx_whisper = mlx_whisper
        self.model = cfg.get("model", "mlx-community/whisper-large-v3-turbo")
        self.language = cfg.get("language", "en")
        self.initial_prompt = cfg.get("initial_prompt")

    def warmup(self) -> None:
        """Carrega o modelo na memória (no 1º uso ele também é baixado, ~1.6 GB)."""
        self.transcribe(np.zeros(16000, dtype=np.float32))

    def transcribe(self, audio: np.ndarray) -> str:
        with MLX_LOCK:
            result = self._mlx_whisper.transcribe(
                audio,
                path_or_hf_repo=self.model,
                language=self.language,
                initial_prompt=self.initial_prompt,
                condition_on_previous_text=False,
                verbose=None,
            )
        text = result.get("text", "").strip()
        return "" if text.lower() in HALLUCINATIONS else text


if __name__ == "__main__":
    # Teste isolado da Fase 2:  python -m modules.stt
    from pathlib import Path

    import yaml

    from modules.audio import chime, record_utterance

    cfg = yaml.safe_load((Path(__file__).parent.parent / "config.yaml").read_text())
    stt = Transcriber(cfg["stt"])
    print("Carregando o Whisper (no primeiro uso ele é baixado)...")
    stt.warmup()

    while True:
        try:
            input("\nAperte Enter e fale (Ctrl+C sai)...")
        except (KeyboardInterrupt, EOFError):
            break
        chime("Tink")
        audio = record_utterance(**cfg.get("audio", {}), verbose=True)
        chime("Pop")
        if audio is None:
            print("(não ouvi nada)")
            continue
        t0 = time.time()
        text = stt.transcribe(audio)
        print(f"Você disse: {text!r}  ({len(audio)/16000:.1f}s de áudio, "
              f"transcrito em {time.time()-t0:.2f}s)")
