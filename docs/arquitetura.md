# Arquitetura: Jarvis Local no MacBook Air M5 (16 GB)

Este documento consolida a arquitetura, o orçamento de memória unificada, as decisões técnicas e o roteiro de implementação do agente local controlado por voz e integrado a ferramentas via **MCP (Model Context Protocol)** — sem depender de *Computer Use* (mouse/teclado clicando em pixels).

---

## 1. Visão Geral e Princípios de Design

* **100% Local e Privado:** Todo o processamento (wake word, transcrição, raciocínio, chamada de ferramentas e síntese de voz) roda localmente no Apple Silicon M5.
* **Sem "Mãos" (*No Computer Use*):** Em vez de usar `pyautogui` + modelo de visão para clicar em coordenadas da tela (alto custo de RAM e baixa confiabilidade), o agente interage com serviços externos (Google Calendar, FigJam, Figma, scripts locais) diretamente via **MCP (Model Context Protocol)**.
* **Modularidade em Estágios:** Cada camada é isolada. Você pode trocar o modelo de voz (TTS), o transcritor (STT) ou o LLM sem reescrever o restante do sistema.
* **Sempre Escutando com Custo Mínimo:** Apenas o detector de palavra-chave (*wake word*) fica ativo em tempo integral no microfone. Os modelos pesados só trabalham sob demanda.

---

## 2. Diagrama do Pipeline em Estágios

```text
[ Microfone ]
     │
     ▼
1. Wake Word (openWakeWord)             ~20–50 MB RAM | CPU ~0%
     │  (ativo 100% do tempo; dispara ao ouvir o nome do agente)
     ▼
2. VAD + Transcrição / STT              ~0.5–1.5 GB RAM (sob demanda)
     │  (mlx-whisper large-v3-turbo com initial_prompt personalizado)
     ▼
3. Cérebro + Orquestração (Ollama)      ~5.5 GB RAM (qwen3:8b em 4-bit)
     │  (interpreta intenção, decide se responde ou chama tool)
     │
     ├──► Servidor MCP: Google Calendar (cria/lista/edita eventos via API)
     ├──► Servidor MCP: FigJam / Figma  (lê/cria notas e elementos via API)
     └──► Servidor MCP: macOS Utils     (scripts locais e screencapture opcional)
     │
     ▼
4. Síntese de Voz / TTS                 ~2.4–5.3 GB RAM (Caramel-2 via MLX)
     │  (CaramelEngine em streaming — latência ~0.2s em inglês)
     ▼
[ Alto-falante ]
```

---

## 3. Orçamento de Memória Unificada (16 GB)

| Componente | Tecnologia / Modelo | Estado | Consumo Estimado de RAM |
| :--- | :--- | :--- | :--- |
| **Wake Word** | `openWakeWord` | Sempre ativo | 20–50 MB |
| **STT (Ouvido)** | `mlx-whisper` (`large-v3-turbo`) | Sob demanda | 0.5–1.5 GB |
| **LLM (Cérebro)** | `qwen3:8b` (4-bit no Ollama) | Quente em uso | ~5.5 GB |
| **Servidores MCP** | Python / Node.js (stdio/HTTP) | Sempre ativo (leve) | 50–150 MB |
| **TTS (Boca)** | `naklecha/caramel-2` (1.1B MLX) | Sob demanda / streaming | 2.4 GB (disco) / até 5.3 GB (pico) |
| **Total no pico** | — | — | **~8.5 a 12.5 GB** |

> **Atenção:** Com o pico próximo de 12.5 GB, o agente cabe nos **16 GB** do MacBook Air M5, mas é recomendável evitar deixar muitos apps pesados abertos simultaneamente (como dezenas de abas no Chrome + Figma pesado) enquanto o Caramel-2 estiver gerando áudio.

---

## 4. Detalhamento de Cada Camada

### Estágio 1: Wake Word (`openWakeWord`)
* **Função:** Ficar escutando o microfone em segundo plano com consumo desprezível de bateria e RAM.
* **Comportamento:** Ao detectar a palavra-chave configurada, toca um som curto de feedback (ex.: chime) e abre a gravação para o Estágio 2.

### Estágio 2: STT — Ouvido (`mlx-whisper`)
* **Por que não Superwhisper diretamente:** O Superwhisper é um app fechado ótimo para ditar texto manualmente, mas não foi feito para ser acoplado programaticamente a um pipeline em Python.
* **Solução:** Usar `mlx-whisper` com o modelo `large-v3-turbo` (acelerado nativamente no M5).
* **Otimização (`initial_prompt`):** Injetar vocabulário recorrente no prompt inicial do Whisper (ex.: *"Jarvis, Google Calendar, FigJam, Figma, MCP, Python, SQL"*) para reduzir drasticamente erros de transcrição.

### Estágio 3: Cérebro + MCP (`Ollama` + `qwen3:8b`)
* **Modelo:** `qwen3:8b` (excelente equilíbrio entre português, velocidade, raciocínio e suporte a *Tool Calling*).
* **Contexto recomendado:** `num_ctx: 4096` para manter o **KV Cache** controlado dentro dos 16 GB.
* **Protocolo MCP:** Em vez de clicar na tela, o cliente MCP conecta o Ollama aos servidores de ferramentas:
  * **Google Calendar MCP:** Autenticação OAuth local para criar, listar e remover eventos via API.
  * **FigJam / Figma MCP:** Manipulação programática de arquivos, componentes ou notas.
  * **macOS Utils MCP (opcional):** Execução de scripts locais seguros ou `screencapture` caso, no futuro, você queira adicionar análise visual sob demanda (usando `qwen2.5vl:7b`).

### Estágio 4: TTS — Boca (`Caramel-2`)
* **Repositório:** `https://github.com/naklecha/caramel-2` (1.1B parâmetros, MLX nativo).
* **Vantagens:** Voz extremamente humana (pausas, respirações, risadas e 6 tons) e baixa latência em streaming (`~0.2s` para o primeiro áudio).
* **Ponto de atenção (Idioma):** As vozes oficiais (`caramel-2-female` e `caramel-2-male`) são treinadas para **inglês**.
  * Se você falar com o Jarvis em **inglês**, o Caramel-2 entrega o melhor resultado.
  * Se optar por conversar em **português**, vale isolar o TTS em um serviço local (ex.: FastAPI em `localhost:8001/falar`) para poder alternar facilmente para um TTS focado em PT-BR no futuro.

---

## 5. Estrutura de Pastas Sugerida

```text
jarvis-local/
├── .venv/                  # Ambiente virtual Python
├── config.yaml             # Configurações (modelo Ollama, wake word, idioma, voz)
├── main.py                 # Loop principal (Wake Word -> STT -> LLM/MCP -> TTS)
├── modules/
│   ├── wakeword.py         # Detector openWakeWord + VAD
│   ├── stt.py              # Transcrição com mlx-whisper (large-v3-turbo)
│   ├── llm_mcp.py          # Cliente Ollama + conexão com servidores MCP
│   └── tts_client.py       # Integração com Caramel-2 em streaming
├── mcp_servers/
│   ├── calendar_server.py  # Servidor MCP para Google Calendar
│   └── mac_utils.py        # Ferramentas locais (opcional)
└── logs/                   # Histórico local de comandos (base para futuro RAG/memória)
```

---

## 6. Roteiro de Implementação (Passo a Passo)

1. **Fase 1 — Base (Cérebro + MCP sem voz):**
   * Instalar Ollama (`brew install ollama`) e baixar o modelo (`ollama pull qwen3:8b`).
   * Criar o ambiente virtual Python e conectar o primeiro servidor MCP (ex.: uma ferramenta local simples e depois Google Calendar).
   * Validar o fluxo via terminal (texto → `qwen3:8b` → chamada MCP → resposta).

2. **Fase 2 — Ouvido (STT):**
   * Instalar `mlx-whisper` e testar a transcrição de áudio do microfone com `large-v3-turbo` e `initial_prompt`.

3. **Fase 3 — Boca (TTS):**
   * Clonar e configurar o `naklecha/caramel-2` via MLX.
   * Testar geração em streaming (`CaramelEngine`) e monitorar o uso de RAM no Monitor de Atividade.

4. **Fase 4 — Always-On (Wake Word):**
   * Configurar o `openWakeWord` para ficar em espera e disparar as Fases 2 → 1 → 3 em sequência.

5. **Fase 5 — Evolução Futura (Opcional):**
   * Salvar preferências e correções em um SQLite local para simular **memória contínua (RAG leve)**.
   * Adicionar uma tool MCP com `screencapture` + `qwen2.5vl:7b` caso surja a necessidade de "olhos" sob demanda.