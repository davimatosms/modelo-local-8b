"""Captura do microfone com detecção de voz (VAD) por energia.

Grava a partir do momento em que você começa a falar e para sozinho
quando detecta silêncio. Sem dependências pesadas (só sounddevice + numpy).
"""
import queue
import subprocess
from collections import deque
from typing import Iterable, Optional

import numpy as np

SAMPLE_RATE = 16000          # o Whisper espera 16 kHz mono
BLOCK_MS = 30
BLOCK = SAMPLE_RATE * BLOCK_MS // 1000


def _rms(block: np.ndarray) -> float:
    return float(np.sqrt(np.mean(block.astype(np.float32) ** 2)))


def segment_speech(
    blocks: Iterable[np.ndarray],
    silence_seconds: float = 1.0,
    max_seconds: float = 15.0,
    wait_seconds: Optional[float] = 6.0,
    calib_seconds: float = 0.3,
    min_threshold: float = 0.008,
    threshold_factor: float = 3.0,
    noise_floor: Optional[float] = None,
    state: Optional[dict] = None,
    verbose: bool = False,
) -> Optional[np.ndarray]:
    """Recebe blocos de áudio e devolve só o trecho com fala (ou None).

    Separado da captura para poder ser testado sem microfone.
    Se `noise_floor` for informado (medido pela palavra de ativação), pula a
    calibração: assim funciona mesmo se você já estiver falando.
    `wait_seconds=None` espera para sempre. Se `state` for um dict, recebe
    o ruído medido em state['noise_floor'].
    """
    per_sec = 1000 // BLOCK_MS
    calib_n = max(1, int(calib_seconds * per_sec))
    silence_n = int(silence_seconds * per_sec)
    max_n = int(max_seconds * per_sec)
    wait_n = None if wait_seconds is None else int(wait_seconds * per_sec)
    start_n = 3                                  # ~90 ms de voz seguidos para começar

    noise, threshold = [], None
    if noise_floor is not None:
        threshold = max(noise_floor * threshold_factor, min_threshold)
    preroll = deque(maxlen=int(0.3 * per_sec))   # guarda 300 ms antes da fala
    voiced_run, silent_run = 0, 0
    recording, out = False, []

    for i, block in enumerate(blocks):
        level = _rms(block)

        if threshold is None:
            noise.append(level)
            if len(noise) >= calib_n:
                noise_floor = float(np.median(noise))
                threshold = max(noise_floor * threshold_factor, min_threshold)
                if state is not None:
                    state["noise_floor"] = noise_floor
                if verbose:
                    print(f"  [vad] ruído={np.median(noise):.4f} limiar={threshold:.4f}")
            continue

        voiced = level > threshold
        if not recording:
            preroll.append(block)
            voiced_run = voiced_run + 1 if voiced else 0
            if voiced_run >= start_n:
                recording = True
                out = list(preroll)
                silent_run = 0
                if verbose:
                    print("  [vad] fala detectada")
            elif wait_n is not None and i > wait_n:
                return None                      # ninguém falou
            continue

        out.append(block)
        silent_run = 0 if voiced else silent_run + 1
        if silent_run >= silence_n or len(out) >= max_n:
            break

    if not out:
        return None
    return np.concatenate(out).astype(np.float32).flatten()


def record_utterance(**vad_kwargs) -> Optional[np.ndarray]:
    """Abre o microfone, grava uma fala e devolve o áudio em float32 16 kHz."""
    import sounddevice as sd

    q: "queue.Queue[np.ndarray]" = queue.Queue()

    def callback(indata, frames, time_info, status):
        q.put(indata[:, 0].copy())

    def blocks():
        while True:
            yield q.get()

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                        blocksize=BLOCK, callback=callback):
        return segment_speech(blocks(), **vad_kwargs)


def chime(name: str = "Tink") -> None:
    """Som curto de feedback usando os sons do sistema do macOS."""
    path = f"/System/Library/Sounds/{name}.aiff"
    try:
        subprocess.Popen(["afplay", path], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        pass
