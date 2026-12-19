"""Servidor local do Rio (só em 127.0.0.1).

  GET  /         página do avatar (ui/avatar.html)
  GET  /events   eventos ao vivo (Server-Sent Events): estado, volume, falas
  GET  /status   estado atual em JSON (usado pela barra de menus)
  POST /control  {"action": "talk" | "stop" | "mute" | "unmute" | "toggle_mute" | "quit"}
"""
import asyncio
import contextlib
import json
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.routing import Route

ROOT = Path(__file__).resolve().parent.parent


def make_app(rio) -> Starlette:
    async def avatar(request: Request):
        return FileResponse(ROOT / "ui" / "avatar.html")

    async def status(request: Request):
        return JSONResponse(rio.snapshot())

    async def control(request: Request):
        # Exigir JSON bloqueia formulários de sites tentando mandar comandos ao Rio.
        if "application/json" not in request.headers.get("content-type", ""):
            return JSONResponse({"ok": False, "error": "use JSON"}, status_code=415)
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"ok": False, "error": "JSON inválido"}, status_code=400)
        return JSONResponse(rio.control(str(body.get("action", ""))))

    async def events(request: Request):
        q = rio.subscribe()

        async def stream():
            try:
                yield f"data: {json.dumps(rio.snapshot())}\n\n"
                while True:
                    try:
                        event = await asyncio.wait_for(q.get(), timeout=15)
                        yield f"data: {json.dumps(event)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"          # mantém a conexão viva
            finally:
                rio.unsubscribe(q)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    return Starlette(routes=[
        Route("/", avatar),
        Route("/status", status),
        Route("/control", control, methods=["POST"]),
        Route("/events", events),
    ])


async def start_server(rio, port: int):
    """Sobe o servidor no laço asyncio atual. Retorna (server, task)."""
    import uvicorn

    config = uvicorn.Config(make_app(rio), host="127.0.0.1", port=port,
                            log_level="warning", lifespan="off")
    server = uvicorn.Server(config)
    server.capture_signals = contextlib.nullcontext   # Ctrl+C continua com o Rio
    task = asyncio.create_task(server.serve())
    return server, task
