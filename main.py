"""Jarvis local.

    python main.py          -> modo texto (Fase 1)
    python main.py --voz    -> modo voz: Enter para falar (Fase 2)
"""
import argparse
import asyncio
import os
from pathlib import Path

import yaml

from modules.llm_mcp import JarvisBrain

ROOT = Path(__file__).parent


async def text_loop(brain: JarvisBrain):
    print("\nJarvis pronto. Digite sua mensagem ('/reset' limpa, 'sair' encerra).\n")
    while True:
        try:
            text = (await asyncio.to_thread(input, "Você: ")).strip()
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
        print(f"Jarvis: {await brain.ask(text)}\n")


async def voice_loop(brain: JarvisBrain, config: dict):
    from modules.audio import chime, record_utterance
    from modules.stt import Transcriber

    stt = Transcriber(config["stt"])
    print("Carregando o Whisper (no primeiro uso ele é baixado, ~1.6 GB)...")
    await asyncio.to_thread(stt.warmup)
    audio_cfg = config.get("audio", {})

    print("\nJarvis ouvindo. Aperte Enter e fale. Digite 'sair' + Enter para encerrar.\n")
    while True:
        try:
            cmd = (await asyncio.to_thread(input, "[Enter para falar] ")).strip()
        except (EOFError, KeyboardInterrupt):
            break
        if cmd.lower() in {"sair", "exit", "quit"}:
            break

        chime("Tink")
        audio = await asyncio.to_thread(record_utterance, **audio_cfg)
        chime("Pop")
        if audio is None:
            print("(não ouvi nada)\n")
            continue

        text = await asyncio.to_thread(stt.transcribe, audio)
        if not text:
            print("(não entendi)\n")
            continue
        print(f"Você: {text}")
        print(f"Jarvis: {await brain.ask(text)}\n")


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--voz", action="store_true", help="usar o microfone")
    args = parser.parse_args()

    config = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    brain = JarvisBrain(config)
    await brain.start()
    try:
        if args.voz:
            await voice_loop(brain, config)
        else:
            await text_loop(brain)
    finally:
        await brain.close()


if __name__ == "__main__":
    os.chdir(ROOT)
    asyncio.run(main())
