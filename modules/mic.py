"""Microfone contínuo.

Um único fluxo de entrada fica aberto o tempo todo e guarda os blocos numa
fila. Quem precisa ouvir (palavra de ativação, gravação do pedido, detector
de interrupção) lê dessa fila, e pode parar a qualquer momento com um Event.
"""
import queue
import threading
from typing import Iterator, Optional

import numpy as np

SAMPLE_RATE = 16000
BLOCK = 480                     # 30 ms, igual ao VAD de modules/audio.py


class Mic:
    def __init__(self, sample_rate: int = SAMPLE_RATE, block: int = BLOCK):
        self.sample_rate = sample_rate
        self.block = block
        self.q: "queue.Queue[np.ndarray]" = queue.Queue(maxsize=2000)   # ~60 s
        self.level = 0.0
        self._stream = None

    def start(self) -> None:
        import sounddevice as sd
        if self._stream is not None:
            return
        self._stream = sd.InputStream(samplerate=self.sample_rate, channels=1,
                                      dtype="float32", blocksize=self.block,
                                      callback=self._callback)
        self._stream.start()

    def _callback(self, indata, frames, time_info, status):
        block = indata[:, 0].copy()
        self.level = float(np.sqrt(np.mean(block ** 2)))
        try:
            self.q.put_nowait(block)
        except queue.Full:                      # descarta o mais antigo
            try:
                self.q.get_nowait()
            except queue.Empty:
                pass
            self.q.put_nowait(block)

    def flush(self) -> None:
        """Descarta o que foi ouvido até agora (ex.: a própria voz do Rio)."""
        while True:
            try:
                self.q.get_nowait()
            except queue.Empty:
                return

    def blocks(self, cancel: Optional[threading.Event] = None) -> Iterator[np.ndarray]:
        while cancel is None or not cancel.is_set():
            try:
                yield self.q.get(timeout=0.1)
            except queue.Empty:
                continue

    def close(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
