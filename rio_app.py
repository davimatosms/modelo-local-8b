"""Rio na barra de menus do macOS.

    python rio_app.py

Inicia o núcleo (main.py --ui) e o avatar (avatar.py), mostra o estado do Rio
no ícone da barra de menus e oferece: falar agora, parar de falar, mudo,
mostrar/esconder avatar, abrir o log, reiniciar e sair.
Se o núcleo cair, ele é reiniciado sozinho (até 3 vezes seguidas).
"""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import rumps
import yaml

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / "logs"
PY = sys.executable

ICONS = {
    "starting": "⏳", "idle": "◉", "listening": "👂", "thinking": "💭",
    "speaking": "🗣", "muted": "🔇", "offline": "⚠️",
}
LABELS = {
    "starting": "Starting…", "idle": "Waiting for “Rio”", "listening": "Listening",
    "thinking": "Thinking", "speaking": "Speaking", "muted": "Microphone off",
    "offline": "Not running",
}


def hide_dock_icon():
    try:
        from AppKit import NSApplication, NSApplicationActivationPolicyAccessory
        NSApplication.sharedApplication().setActivationPolicy_(
            NSApplicationActivationPolicyAccessory)
    except Exception:
        pass


class RioApp(rumps.App):
    def __init__(self):
        super().__init__("Rio", title="⏳ Rio", quit_button=None)
        cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
        ui = cfg.get("ui", {})
        self.base = f"http://127.0.0.1:{int(ui.get('port', 8765))}"
        self.want_avatar = bool(ui.get("avatar", True))
        self.core = self.avatar = None
        self.crashes, self.last_start = 0, 0.0
        LOGS.mkdir(exist_ok=True)

        self.status_item = rumps.MenuItem("Starting…")
        self.mute_item = rumps.MenuItem("Mute microphone", callback=self.toggle_mute)
        self.avatar_item = rumps.MenuItem("Show avatar", callback=self.toggle_avatar)
        self.avatar_item.state = int(self.want_avatar)
        self.menu = [
            self.status_item,
            None,
            rumps.MenuItem("Talk now", callback=lambda _: self.send("talk")),
            rumps.MenuItem("Stop talking", callback=lambda _: self.send("stop")),
            self.mute_item,
            self.avatar_item,
            None,
            rumps.MenuItem("Open log", callback=self.open_log),
            rumps.MenuItem("Restart Rio", callback=self.restart),
            None,
            rumps.MenuItem("Quit Rio", callback=self.quit),
        ]
        hide_dock_icon()
        self.start_core()
        if self.want_avatar:
            self.start_avatar()
        self.timer = rumps.Timer(self.poll, 1)
        self.timer.start()

    # ---------------------------------------------------------- processos
    def start_core(self):
        log = open(LOGS / "rio.log", "a", buffering=1)
        log.write(f"\n===== Rio iniciado {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
        self.core = subprocess.Popen([PY, "-u", "main.py", "--ui"], cwd=ROOT,
                                     stdout=log, stderr=subprocess.STDOUT)
        self.last_start = time.time()

    def start_avatar(self):
        if self.avatar is None or self.avatar.poll() is not None:
            log = open(LOGS / "avatar.log", "a", buffering=1)
            self.avatar = subprocess.Popen([PY, "-u", "avatar.py"], cwd=ROOT,
                                           stdout=log, stderr=subprocess.STDOUT)

    def stop_avatar(self):
        if self.avatar is not None and self.avatar.poll() is None:
            self.avatar.terminate()
        self.avatar = None

    def stop_core(self):
        if self.core is None or self.core.poll() is not None:
            return
        self.send("quit")
        try:
            self.core.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.core.terminate()
            try:
                self.core.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.core.kill()

    # ---------------------------------------------------------- comunicação
    def send(self, action: str):
        try:
            req = urllib.request.Request(
                self.base + "/control", data=json.dumps({"action": action}).encode(),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=2) as r:
                return json.loads(r.read())
        except Exception:
            return None

    def status(self):
        try:
            with urllib.request.urlopen(self.base + "/status", timeout=1) as r:
                return json.loads(r.read())
        except Exception:
            return None

    # ---------------------------------------------------------- laço
    def poll(self, _):
        if self.core is not None and self.core.poll() is not None:
            # O núcleo caiu: reinicia (mas não fica em loop se ele cai sempre).
            if time.time() - self.last_start > 60:
                self.crashes = 0
            if self.crashes < 3:
                self.crashes += 1
                self.start_core()
            else:
                self.show("offline")
                self.status_item.title = "Rio stopped — see Open log"
                return
        if self.want_avatar and self.avatar is not None and self.avatar.poll() is not None:
            self.avatar = None                    # janela fechada: atualiza o menu
            self.want_avatar = False
            self.avatar_item.state = 0
        snap = self.status()
        if snap is None:
            self.show("starting")
            return
        state = "muted" if snap.get("muted") else snap.get("state", "idle")
        self.show(state)
        self.mute_item.state = int(bool(snap.get("muted")))

    def show(self, state: str):
        self.title = f"{ICONS.get(state, '◉')} Rio"
        self.status_item.title = LABELS.get(state, state)

    # ---------------------------------------------------------- menu
    def toggle_mute(self, _):
        self.send("toggle_mute")

    def toggle_avatar(self, item):
        self.want_avatar = not self.want_avatar
        item.state = int(self.want_avatar)
        if self.want_avatar:
            self.start_avatar()
        else:
            self.stop_avatar()

    def open_log(self, _):
        subprocess.Popen(["open", "-a", "Console", str(LOGS / "rio.log")])

    def restart(self, _):
        self.stop_core()
        self.crashes = 0
        self.start_core()

    def quit(self, _):
        self.timer.stop()
        self.stop_avatar()
        self.stop_core()
        rumps.quit_application()


if __name__ == "__main__":
    RioApp().run()
