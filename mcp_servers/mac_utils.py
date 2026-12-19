"""Servidor MCP com ferramentas simples do macOS (Fase 1 do Jarvis)."""
import subprocess
from datetime import datetime

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("mac-utils")

DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def _run(cmd: list[str]) -> str:
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    return (out.stdout or out.stderr).strip()


@mcp.tool()
def data_hora_atual() -> str:
    """Retorna a data, o dia da semana e a hora atuais do computador."""
    agora = datetime.now()
    return f"{DIAS[agora.weekday()]}, {agora:%d/%m/%Y %H:%M}"


@mcp.tool()
def status_bateria() -> str:
    """Retorna o nível da bateria e se o Mac está carregando."""
    return _run(["pmset", "-g", "batt"])


@mcp.tool()
def abrir_aplicativo(nome: str) -> str:
    """Abre um aplicativo do macOS pelo nome (ex.: 'Safari', 'Notes', 'Figma')."""
    out = subprocess.run(["open", "-a", nome], capture_output=True, text=True)
    if out.returncode != 0:
        return f"Não consegui abrir '{nome}': {out.stderr.strip()}"
    return f"Aplicativo '{nome}' aberto."


@mcp.tool()
def mostrar_notificacao(titulo: str, mensagem: str) -> str:
    """Mostra uma notificação na Central de Notificações do macOS."""
    t = titulo.replace('"', "'")
    m = mensagem.replace('"', "'")
    _run(["osascript", "-e", f'display notification "{m}" with title "{t}"'])
    return "Notificação exibida."


if __name__ == "__main__":
    mcp.run()  # transporte stdio
