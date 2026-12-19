"""Palavra de ativação com openWakeWord ("Hey Jarvis").

Fica escutando o microfone em blocos de 80 ms com custo mínimo de CPU e
retorna assim que detecta a palavra. Também mede o ruído do ambiente
enquanto espera, para a gravação seguinte não precisar recalibrar.
"""
import queue
from collections import deque

import numpy as np

SAMPLE_RATE = 16000
FRAME = 1280            # 80 ms, tamanho ideal para o openWakeWord


class WakeWordListener:
    def __init__(self, cfg: dict):
        import openwakeword
        from openwakeword.model import Model
        from openwakeword.utils import download_models

        self.name = cfg.get("model", "hey_jarvis")
        self.threshold = float(cfg.get("threshold", 0.5))
        # Baixa (só na 1ª vez, ~5 MB) o modelo da palavra + modelos auxiliares.
        if not any(self.name in p for p in _existing(openwakeword)):
            download_models([f"{self.name}_v0.1"])
        # No Mac não existe tflite: usamos ONNX.
        self.model = Model(
            wakeword_models=[self.name],
            inference_framework="onnx",
            vad_threshold=float(cfg.get("vad_threshold", 0.5)),
        )
        self.noise_floor = None
        self._levels = deque(maxlen=60)          # ~5 s de níveis de áudio

    def wait(self) -> float:
        """Bloqueia até ouvir a palavra de ativação. Retorna a pontuação."""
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
                    # Ruído de fundo = níveis mais baixos dos últimos segundos.
                    self.noise_floor = float(np.percentile(self._levels, 20))
                    self.model.reset()
                    return float(score)


def _existing(openwakeword):
    import os
    folder = os.path.join(os.path.dirname(openwakeword.__file__), "resources", "models")
    return os.listdir(folder) if os.path.isdir(folder) else []


if __name__ == "__main__":
    # Teste isolado da Fase 4:  python -m modules.wakeword
    from pathlib import Path

    import yaml

    from modules.audio import chime

    cfg = yaml.safe_load((Path(__file__).parent.parent / "config.yaml").read_text())
    ww = WakeWordListener(cfg["wakeword"])
    print("Diga 'Hey Jarvis' (Ctrl+C sai)...")
    try:
        while True:
            score = ww.wait()
            chime("Tink")
            print(f"Ativado! pontuação={score:.2f} ruído={ww.noise_floor:.4f}")
    except KeyboardInterrupt:
        pass
