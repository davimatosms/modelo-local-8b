# Jarvis Local (qwen3:8b + MCP)

Assistente local para MacBook Air M5 (16 GB): wake word → STT → LLM com ferramentas via MCP → TTS.
Arquitetura completa em [`docs/arquitetura.md`](docs/arquitetura.md).

## Status

- [x] **Fase 1 — Cérebro + MCP (texto no terminal)**
- [x] Fase 2 — Ouvido (mlx-whisper, Enter para falar)
- [ ] Fase 3 — Boca (Caramel-2)
- [ ] Fase 4 — Wake word (openWakeWord)
- [ ] Fase 5 — Memória / visão

## Rodando a Fase 1

Requer **Python 3.10+** (o `python3` do macOS é 3.9 e não serve para a biblioteca `mcp`).

```bash
brew install python@3.12
ollama pull qwen3:8b
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Exemplos: "Que dia é hoje?", "Como está minha bateria?", "Abre o Safari".

## Rodando a Fase 2 (voz)

```bash
pip install -r requirements.txt
python -m modules.stt     # testa só o microfone + transcrição
python main.py --voz      # Jarvis completo: Enter, fala, ele responde
```

Na primeira vez o macOS pede permissão de microfone para o Terminal, e o
Whisper (~1.6 GB) é baixado.

## Estrutura

```text
config.yaml              # modelo, num_ctx, prompt do sistema, servidores MCP
main.py                  # loop principal (texto ou --voz)
modules/audio.py         # microfone + detecção de voz (VAD)
modules/stt.py           # transcrição com mlx-whisper
modules/llm_mcp.py       # cliente Ollama + MCP (ciclo de tool calling)
mcp_servers/mac_utils.py # ferramentas locais do macOS
docs/arquitetura.md      # documento de arquitetura
```
