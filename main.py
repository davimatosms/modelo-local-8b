"""Rio — assistente local.

    python main.py          -> modo texto (Fase 1)
    python main.py --voz    -> modo voz: Enter para falar, ele responde falando
    python main.py --falar  -> modo texto, mas ele responde falando
    python main.py --sempre -> sempre ouvindo: "Rio, abre o Safari"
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
    print("Carregando a voz (no primeiro uso o modelo é baixado)...")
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


async def voice_loop(brain: Brain, config: dict, always: bool = False):
    from modules.audio import chime, record_utterance
    from modules.stt import Transcriber

    stt = Transcriber(config["stt"])
    print("Carregando o Whisper (no primeiro uso ele é baixado, ~1.6 GB)...")
    await asyncio.to_thread(stt.warmup)
    speaker = await asyncio.to_thread(load_speaker, config)
    audio_cfg = config.get("audio", {})

    listener = None
    if always:
        from modules.wakeword import make_listener
        listener = await asyncio.to_thread(make_listener, config, stt)
        print("\nRio em espera. Chame pelo nome (ex.: 'Rio, abre o Safari'). Ctrl+C encerra.\n")
    else:
        print("\nRio ouvindo. Aperte Enter e fale. Digite 'sair' + Enter para encerrar.\n")

    while True:
        text = ""
        try:
            if listener:
                text = await asyncio.to_thread(listener.wait)
                chime("Tink")
                print("[ativado]")
            else:
                cmd = (await asyncio.to_thread(input, "[Enter para falar] ")).strip()
                if cmd.lower() in {"sair", "exit", "quit"}:
                    break
                chime("Tink")
        except (EOFError, KeyboardInterrupt):
            break

        if not text:   # só chamou o nome (ou apertou Enter): grava o pedido agora
            noise = listener.noise_floor if listener else None
            audio = await asyncio.to_thread(record_utterance, **audio_cfg, noise_floor=noise)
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


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--voz", action="store_true", help="usar o microfone")
    parser.add_argument("--falar", action="store_true", help="responder com voz")
    parser.add_argument("--sempre", action="store_true",
                        help="sempre ouvindo: ativa quando você chama 'Rio'")
    args = parser.parse_args()

    config = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    brain = Brain(config)
    await brain.start()
    try:
        if args.sempre:
            await voice_loop(brain, config, always=True)
        elif args.voz:
            await voice_loop(brain, config)
        else:
            speaker = load_speaker(config) if args.falar else None
            await text_loop(brain, speaker)
    finally:
        await brain.close()


if __name__ == "__main__":
    os.chdir(ROOT)
    asyncio.run(main())
