"""Rio — assistente local.

    python main.py          -> modo texto (Fase 1)
    python main.py --voz    -> modo voz: Enter para falar, ele responde falando
    python main.py --falar  -> modo texto, mas ele responde falando
    python main.py --sempre -> sempre ouvindo: "Rio, open Safari" (interrompível)
    python main.py --ui     -> como --sempre + avatar/barra de menus (use rio_app.py)
"""
import argparse
import asyncio
import os
from pathlib import Path

import yaml

from modules.llm_mcp import Brain

ROOT = Path(__file__).parent


def load_speaker(config: dict):
    from modules.tts import Speaker
    print("Carregando a voz...")
    spk = Speaker(config["tts"])
    spk.warmup()
    return spk


async def reply(brain: Brain, text: str, speaker=None):
    answer = await brain.ask(text)
    print(f"Rio: {answer}\n")
    if speaker:
        await asyncio.to_thread(speaker.speak, answer)


async def text_loop(brain: Brain, speaker=None):
    print("\nRio pronto. Digite sua mensagem ('/reset' limpa, 'sair' encerra).\n")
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
        await reply(brain, text, speaker)


async def voice_loop(brain: Brain, config: dict):
    """Modo simples: aperte Enter para falar."""
    from modules.audio import chime, record_utterance
    from modules.stt import Transcriber

    stt = Transcriber(config["stt"])
    print("Carregando o Whisper...")
    await asyncio.to_thread(stt.warmup)
    speaker = await asyncio.to_thread(load_speaker, config)
    audio_cfg = config.get("audio", {})

    print("\nRio ouvindo. Aperte Enter e fale. Digite 'sair' + Enter para encerrar.\n")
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
        await reply(brain, text, speaker)


async def agent_loop(brain: Brain, config: dict, ui: bool):
    """Sempre ouvindo, com estados, interrupção e (com --ui) avatar/barra de menus."""
    from modules.agent import RioAgent

    rio = RioAgent(config, brain)
    rio._loop = asyncio.get_running_loop()
    server = None
    if ui:
        from modules.ui_server import start_server
        port = int(config.get("ui", {}).get("port", 8765))
        server, _ = await start_server(rio, port)
        print(f"[ui] http://127.0.0.1:{port}/")
    try:
        await rio.setup()
        print("\nRio em espera. Chame pelo nome (ex.: 'Rio, open Safari'). Ctrl+C encerra.\n")
        await rio.run()
    finally:
        if server is not None:
            server.should_exit = True
            await asyncio.sleep(0.3)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--voz", action="store_true", help="Enter para falar")
    parser.add_argument("--falar", action="store_true", help="modo texto com resposta falada")
    parser.add_argument("--sempre", action="store_true",
                        help="sempre ouvindo: ativa quando você chama 'Rio'")
    parser.add_argument("--ui", action="store_true",
                        help="como --sempre, com servidor para o avatar e a barra de menus")
    args = parser.parse_args()

    config = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    brain = Brain(config)
    await brain.wait_for_ollama()
    await brain.start()
    try:
        if args.sempre or args.ui:
            await agent_loop(brain, config, ui=args.ui)
        elif args.voz:
            await voice_loop(brain, config)
        else:
            speaker = load_speaker(config) if args.falar else None
            await text_loop(brain, speaker)
    finally:
        await brain.close()


if __name__ == "__main__":
    os.chdir(ROOT)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
