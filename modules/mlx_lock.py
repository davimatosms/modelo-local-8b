"""Trava global do MLX.

Whisper (ouvido) e Caramel/Kokoro (voz) rodam no MLX. Para o Rio poder ouvir
enquanto fala (interrupção), os dois trabalham em threads diferentes; esta
trava faz eles se revezarem em pedaços pequenos em vez de disputarem a GPU.
"""
import threading

MLX_LOCK = threading.RLock()
