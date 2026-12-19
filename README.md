# Rio — assistente local (qwen3:8b + MCP)

Assistente local para MacBook Air M5 (16 GB): wake word → STT → LLM com ferramentas via MCP → TTS.
Arquitetura completa em [`docs/arquitetura.md`](docs/arquitetura.md).

## Status

- [x] **Fase 1 — Cérebro + MCP (texto no terminal)**
- [x] Fase 2 — Ouvido (mlx-whisper, Enter para falar)
- [x] Fase 3 — Boca (Caramel-2 em MLX, inglês)
- [x] Fase 4 — Ativação pelo nome ("Rio, abre o Safari")
- [x] Interrupção ("Rio, stop" / "Rio, <outro pedido>" / clique)
- [x] Avatar flutuante + barra de menus + iniciar com o Mac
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

Exemplos: "What day is it?", "How is my battery?", "Open Safari".

## Rodando a Fase 2 (voz)

```bash
pip install -r requirements.txt
python -m modules.stt     # testa só o microfone + transcrição
python main.py --voz      # Jarvis completo: Enter, fala, ele responde
```

Na primeira vez o macOS pede permissão de microfone para o Terminal, e o
Whisper (~1.6 GB) é baixado.

## Rodando a Fase 3 (voz do Rio)

O Rio conversa em **inglês** com a voz do **Caramel-2** (muito humana, ~2.4 GB
de pesos, até ~5.3 GB de RAM no pico).

```bash
bash scripts/setup_caramel.sh
python -m modules.tts
```

Em `config.yaml` → `tts`: `voice` (`caramel-2-male` / `caramel-2-female`) e
`tone` (`normal`, `thinking`, `happy`, `excited`, `serious`, `shout`).

> O script instala só `pyloudnorm` e `tokenizers`, e não o `requirements.txt` do
> Caramel, porque ele trava versões antigas de `mlx`/`numpy` que quebrariam o
> Whisper. O código do Caramel foi testado com as versões do Rio.
> Alternativas em `tts.engine`: `kokoro` (PT-BR, leve) e `say` (macOS).

## Rodando a Fase 4 (sempre ouvindo)

```bash
python -m modules.wakeword
python main.py --sempre
```

Chame pelo nome, com o pedido junto ou separado: **"Rio, open Safari"** ou
**"Rio"** → *tink* → "open Safari".

Por padrão a ativação usa o Whisper (`wakeword.engine: whisper`), que reconhece o
nome dentro da frase. A alternativa `openwakeword` gasta menos bateria, mas precisa
de um modelo treinado para "Rio" (ainda não existe).

## Rio completo: avatar, barra de menus e início automático

```bash
pip install -r requirements.txt
python rio_app.py
```

Aparece o ícone **◉ Rio** na barra de menus e o avatar no canto da tela.

- **Avatar:** clique = falar / parar de falar · botão direito = mudo ·
  arraste pela alça que aparece no topo.
- **Interromper:** enquanto ele fala, diga "Rio, stop", "stop", ou
  "Rio, <outro pedido>". Só "Rio" faz ele parar e ouvir.
- **Menu:** Talk now, Stop talking, Mute microphone, Show avatar, Open log,
  Restart Rio, Quit Rio.

Para abrir sozinho quando você entra no Mac:

```bash
bash scripts/install_autostart.sh
```

Desfazer: `bash scripts/uninstall_autostart.sh`. Logs em `logs/`.

## Estrutura

```text
config.yaml              # modelo, num_ctx, prompt do sistema, servidores MCP
rio_app.py               # app da barra de menus (inicia núcleo + avatar)
avatar.py                # janela flutuante do avatar (pywebview)
ui/avatar.html           # o personagem (HTML/CSS)
main.py                  # núcleo: texto, --voz, --sempre, --ui
modules/agent.py         # agente com estados + interrupção
modules/ui_server.py     # servidor local (eventos/controle) em 127.0.0.1
modules/mic.py           # microfone contínuo
modules/audio.py         # microfone + detecção de voz (VAD)
modules/stt.py           # transcrição com mlx-whisper
modules/tts.py           # voz: Caramel-2 (alternativas: Kokoro, say)
scripts/setup_caramel.sh # instala o Caramel-2 em vendor/
scripts/install_autostart.sh  # iniciar com o Mac (LaunchAgent)
modules/wakeword.py      # palavra de ativação (openWakeWord)
modules/llm_mcp.py       # cliente Ollama + MCP (ciclo de tool calling)
mcp_servers/mac_utils.py # ferramentas locais do macOS
docs/arquitetura.md      # documento de arquitetura
```
