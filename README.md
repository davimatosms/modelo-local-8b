# Rio — assistente local (qwen3:8b + MCP)

Assistente local para MacBook Air M5 (16 GB): wake word → STT → LLM com ferramentas via MCP → TTS.
Arquitetura completa em [`docs/arquitetura.md`](docs/arquitetura.md).

## Status

- [x] **Fase 1 — Cérebro + MCP (texto no terminal)**
- [x] Fase 2 — Ouvido (mlx-whisper, Enter para falar)
- [x] Fase 3 — Boca (Kokoro-82M em MLX, voz PT-BR)
- [x] Fase 4 — Ativação pelo nome ("Rio, abre o Safari")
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

## Rodando a Fase 3 (voz do Jarvis)

```bash
pip install -r requirements.txt
python -m modules.tts            # testa só a voz
python main.py --voz             # você fala, ele responde falando
```

Troque a voz em `config.yaml` → `tts.voice` (`pm_alex`, `pm_santa`, `pf_dora`).

> **Decisão:** o documento original previa o Caramel-2, mas ele só tem vozes em
> inglês e chega a ~5.3 GB de RAM. Como o Jarvis conversa em português, a Fase 3
> usa o **Kokoro-82M** (MLX, vozes PT-BR, poucas centenas de MB). Se o Kokoro
> falhar, o Jarvis cai automaticamente para a voz nativa do macOS (`say`).

## Rodando a Fase 4 (sempre ouvindo)

```bash
python -m modules.wakeword
python main.py --sempre
```

Chame pelo nome, com o pedido junto ou separado: **"Rio, abre o Safari"** ou
**"Rio"** → *tink* → "abre o Safari".

Por padrão a ativação usa o Whisper (`wakeword.engine: whisper`), que entende o
nome em português. A alternativa `openwakeword` gasta menos bateria, mas precisa
de um modelo treinado para "Rio" (ainda não existe).

## Estrutura

```text
config.yaml              # modelo, num_ctx, prompt do sistema, servidores MCP
main.py                  # loop principal (texto ou --voz)
modules/audio.py         # microfone + detecção de voz (VAD)
modules/stt.py           # transcrição com mlx-whisper
modules/tts.py           # voz com Kokoro (reserva: say do macOS)
modules/wakeword.py      # palavra de ativação (openWakeWord)
modules/llm_mcp.py       # cliente Ollama + MCP (ciclo de tool calling)
mcp_servers/mac_utils.py # ferramentas locais do macOS
docs/arquitetura.md      # documento de arquitetura
```
