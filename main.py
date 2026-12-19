"""Fase 1: Jarvis por texto no terminal (texto -> qwen3 -> MCP -> resposta)."""
import asyncio
from pathlib import Path

import yaml

from modules.llm_mcp import JarvisBrain

ROOT = Path(__file__).parent


async def main():
    config = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    brain = JarvisBrain(config)
    await brain.start()
    print("\nJarvis pronto. Digite sua mensagem ('/reset' limpa, 'sair' encerra).\n")
    try:
        while True:
            try:
                text = input("Você: ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not text:
                continue
            if text.lower() in {"sair", "exit", "quit"}:
                break
            if text == "/reset":
                brain.reset()
                print("(conversa limpa)\n")
                continue
            answer = await brain.ask(text)
            print(f"Jarvis: {answer}\n")
    finally:
        await brain.close()


if __name__ == "__main__":
    import os
    os.chdir(ROOT)
    asyncio.run(main())
