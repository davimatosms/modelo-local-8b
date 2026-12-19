"""Janela flutuante do avatar do Rio (sempre por cima, sem bordas, fundo transparente).

    python avatar.py

Clique no Rio: fala / para de falar. Botão direito: liga/desliga o microfone.
Arraste pela alça que aparece no topo ao passar o mouse.
Precisa do núcleo rodando com --ui (o app da barra de menus já faz isso).
"""
import time
import urllib.request
from pathlib import Path

import webview
import yaml

ROOT = Path(__file__).resolve().parent
WIDTH, HEIGHT = 220, 270


def hide_dock_icon():
    """Sem ícone no Dock: o Rio vive na barra de menus."""
    try:
        from AppKit import NSApplication, NSApplicationActivationPolicyAccessory
        from PyObjCTools import AppHelper
        AppHelper.callAfter(lambda: NSApplication.sharedApplication()
                            .setActivationPolicy_(NSApplicationActivationPolicyAccessory))
    except Exception:
        pass


def wait_for_server(url: str, timeout: float = 90) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(url + "status", timeout=1)
            return
        except Exception:
            time.sleep(0.5)


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    port = int(cfg.get("ui", {}).get("port", 8765))
    url = f"http://127.0.0.1:{port}/"
    wait_for_server(url)

    x = y = None
    try:                                   # canto inferior direito da tela
        screen = webview.screens[0]
        x, y = screen.width - WIDTH - 24, screen.height - HEIGHT - 90
    except Exception:
        pass

    webview.create_window(
        "Rio", url, width=WIDTH, height=HEIGHT, x=x, y=y,
        frameless=True, easy_drag=False, on_top=True, transparent=True,
        resizable=False, background_color="#000000",
    )
    webview.start(hide_dock_icon)


if __name__ == "__main__":
    main()
