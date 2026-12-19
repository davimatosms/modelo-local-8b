"""O Rio como um agente com estados.

Estados: starting -> idle (esperando o nome) -> listening -> thinking ->
speaking -> idle ...  e muted (microfone desligado).

Enquanto fala, um detector escuta por cima: "Rio, stop", "wait", ou
"Rio, <outro pedido>" interrompem a fala. Também dá para interromper pelo
avatar (clique) ou pela barra de menus.

Tudo que acontece vira um evento ({"type": "state" | "level" | "transcript"})
publicado para quem estiver ouvindo (o avatar, via modules/ui_server.py).
"""
import asyncio
import threading
import time
from typing import Optional

from modules.audio import chime, segment_speech
from modules.wakeword import interrupt_decision


class RioAgent:
    def __init__(self, config: dict, brain):
        self.config = config
        self.brain = brain
        self.ui_cfg = config.get("ui", {})
        self.audio_cfg = config.get("audio", {})
        self.names = config["wakeword"].get("names", ["rio"])

        self.state = "starting"
        self.muted = False
        self.last_rio_text = ""
        self.stt = self.speaker = self.mic = self.listener = None

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._subscribers: set[asyncio.Queue] = set()
        self._cancel_listen = threading.Event()
        self._quit = threading.Event()
        self._talk_requested = False
        self._followup: Optional[tuple[str, str]] = None
        self._unmuted = asyncio.Event()

    # ------------------------------------------------------------ eventos
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def snapshot(self) -> dict:
        return {"type": "snapshot", "state": self.state, "muted": self.muted,
                "last": self.last_rio_text}

    def publish(self, event: dict) -> None:
        """Pode ser chamado de qualquer thread."""
        if self._loop is None:
            return

        def _deliver():
            for q in list(self._subscribers):
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                q.put_nowait(event)
        self._loop.call_soon_threadsafe(_deliver)

    def set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            print(f"[estado] {state}")
            self.publish({"type": "state", "state": state, "muted": self.muted})

    # ------------------------------------------------------------ controle
    def control(self, action: str) -> dict:
        """Ações vindas do avatar / barra de menus (qualquer thread)."""
        if action == "talk":                    # clique no avatar
            if self.state == "speaking":
                self._interrupt(("stop", ""))
            elif self.state == "idle" and not self.muted:
                self._talk_requested = True
                self._cancel_listen.set()
        elif action == "stop":
            self._interrupt(("stop", ""))
        elif action in ("mute", "unmute", "toggle_mute"):
            mute = {"mute": True, "unmute": False}.get(action, not self.muted)
            self._set_muted(mute)
        elif action == "quit":
            self._quit.set()
            self._cancel_listen.set()
            if self.speaker:
                self.speaker.stop()
            self._call(self._unmuted.set)
        else:
            return {"ok": False, "error": f"ação desconhecida: {action}"}
        return {"ok": True, **self.snapshot()}

    def _call(self, fn):
        if self._loop is not None:
            self._loop.call_soon_threadsafe(fn)

    def _set_muted(self, mute: bool) -> None:
        self.muted = mute
        if mute:
            self._cancel_listen.set()
            if self.speaker:
                self.speaker.stop()
            self._call(self._unmuted.clear)
        else:
            self._call(self._unmuted.set)
        self.publish({"type": "state", "state": "muted" if mute else self.state,
                      "muted": mute})

    def _interrupt(self, decision: tuple[str, str]) -> None:
        self._followup = decision
        if self.speaker:
            self.speaker.stop()

    @property
    def quitting(self) -> bool:
        return self._quit.is_set()

    # ------------------------------------------------------------ preparo
    async def setup(self) -> None:
        """Carrega os modelos (o servidor do avatar já pode estar no ar)."""
        from modules.mic import Mic
        from modules.stt import Transcriber
        from modules.tts import Speaker
        from modules.wakeword import make_listener

        self._loop = asyncio.get_running_loop()
        self._unmuted.set()
        self.set_state("starting")
        print("Carregando o Whisper...")
        self.stt = Transcriber(self.config["stt"])
        await asyncio.to_thread(self.stt.warmup)
        print("Carregando a voz...")
        self.speaker = Speaker(self.config["tts"])
        await asyncio.to_thread(self.speaker.warmup)
        self.mic = Mic()
        self.mic.start()
        self.listener = make_listener(self.config, self.stt, self.mic)

    # ------------------------------------------------------------ laço
    async def run(self) -> None:
        ticker = asyncio.create_task(self._level_ticker())
        try:
            while not self.quitting:
                if self.muted:
                    self.set_state("muted")
                    await self._unmuted.wait()
                    continue

                self.set_state("idle")
                self.mic.flush()
                self._cancel_listen.clear()
                text = await asyncio.to_thread(self.listener.wait, self._cancel_listen)
                if self.quitting or self.muted:
                    continue
                if text is None:
                    if not self._talk_requested:
                        continue
                    self._talk_requested = False
                    text = ""

                chime("Tink")
                if not text:
                    text = await self._listen_for_command()
                    if not text:
                        continue
                await self._converse(text)
        finally:
            ticker.cancel()
            if self.mic:
                self.mic.close()

    async def _listen_for_command(self) -> str:
        self.set_state("listening")
        await asyncio.sleep(0.15)               # deixa o "tink" passar
        self.mic.flush()
        noise = getattr(self.listener, "noise_floor", None)
        audio = await asyncio.to_thread(
            lambda: segment_speech(self.mic.blocks(self._cancel_listen),
                                   **self.audio_cfg, noise_floor=noise))
        chime("Pop")
        if audio is None or self.muted or self.quitting:
            return ""
        self.set_state("thinking")
        return await asyncio.to_thread(self.stt.transcribe, audio)

    async def _converse(self, text: str) -> None:
        """Responde e trata interrupções (que podem trazer um novo pedido)."""
        while text and not self.quitting and not self.muted:
            print(f"Você: {text}")
            self.publish({"type": "transcript", "role": "user", "text": text})
            self.set_state("thinking")
            answer = await self.brain.ask(text)
            print(f"Rio: {answer}")
            self.last_rio_text = answer
            self.publish({"type": "transcript", "role": "rio", "text": answer})
            if self.muted or self.quitting:
                return

            self.set_state("speaking")
            self._followup = None
            await asyncio.to_thread(self._speak_with_barge_in, answer)
            kind, followup = self._followup or ("done", "")
            if kind == "command" and followup:
                print(f"[interrompido] novo pedido: {followup}")
                text = followup
            elif kind == "command":                # só chamou "Rio": escuta o pedido
                chime("Tink")
                text = await self._listen_for_command()
            else:
                if kind == "stop":
                    print("[interrompido]")
                return

    def _speak_with_barge_in(self, text: str) -> None:
        done = threading.Event()
        monitor = None
        if self.ui_cfg.get("barge_in", True) and self.mic is not None:
            self.mic.flush()
            monitor = threading.Thread(target=self._barge_in_monitor,
                                       args=(text, done), daemon=True)
            monitor.start()
        try:
            self.speaker.speak(text)
        finally:
            done.set()
            if monitor:
                monitor.join(timeout=2)

    def _barge_in_monitor(self, spoken: str, done: threading.Event) -> None:
        """Escuta enquanto o Rio fala. A voz dele também chega ao microfone,
        então o limiar é mais alto e o que ele mesmo está dizendo é ignorado."""
        floor = getattr(self.listener, "noise_floor", None) or 0.003
        while not done.is_set():
            audio = segment_speech(
                self.mic.blocks(done), silence_seconds=0.5, max_seconds=6,
                wait_seconds=None, noise_floor=floor, threshold_factor=6.0,
                min_threshold=float(self.ui_cfg.get("barge_in_threshold", 0.02)))
            if done.is_set() or audio is None:
                return
            heard = self.stt.transcribe(audio)
            decision = interrupt_decision(heard, self.names, spoken)
            if decision is not None and not done.is_set():
                self._interrupt(decision)
                return

    async def _level_ticker(self) -> None:
        """Manda o volume (ouvindo / falando) para a boca e o brilho do avatar."""
        while True:
            await asyncio.sleep(0.07)
            if not self._subscribers:
                continue
            if self.state == "speaking" and self.speaker:
                value = min(1.0, self.speaker.level * 6)
            elif self.state in ("listening", "idle") and self.mic:
                value = min(1.0, self.mic.level * 10)
            else:
                continue
            self.publish({"type": "level", "value": round(value, 3),
                          "t": round(time.time(), 2)})
