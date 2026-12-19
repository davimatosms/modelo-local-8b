"""Cliente Ollama + MCP: conecta o qwen3 aos servidores de ferramentas."""
import sys
from contextlib import AsyncExitStack

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from ollama import AsyncClient


class Brain:
    def __init__(self, config: dict):
        self.cfg = config
        self.llm = AsyncClient()
        self.stack = AsyncExitStack()
        self.tools: list[dict] = []           # formato Ollama
        self.tool_owner: dict[str, ClientSession] = {}
        self.history = [{"role": "system", "content": config["system_prompt"]}]

    async def start(self):
        for name, srv in self.cfg.get("mcp_servers", {}).items():
            cmd = sys.executable if srv["command"] == "python" else srv["command"]
            params = StdioServerParameters(command=cmd, args=srv.get("args", []))
            read, write = await self.stack.enter_async_context(stdio_client(params))
            session = await self.stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            listed = await session.list_tools()
            for t in listed.tools:
                self.tool_owner[t.name] = session
                self.tools.append({
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description or "",
                        "parameters": t.inputSchema,
                    },
                })
            print(f"[MCP] {name}: {[t.name for t in listed.tools]}")

    async def wait_for_ollama(self, timeout: float = 120) -> None:
        """Ao iniciar junto com o Mac, o Ollama pode ainda estar subindo."""
        import asyncio
        import time
        deadline = time.time() + timeout
        while True:
            try:
                await self.llm.list()
                return
            except Exception as e:
                if time.time() > deadline:
                    raise RuntimeError(
                        "Ollama não respondeu. Abra o app Ollama ou rode "
                        "'brew services start ollama'.") from e
                print("[ollama] aguardando o Ollama iniciar...")
                await asyncio.sleep(3)

    async def close(self):
        await self.stack.aclose()

    async def _call_tool(self, name: str, args: dict) -> str:
        session = self.tool_owner.get(name)
        if not session:
            return f"Ferramenta desconhecida: {name}"
        try:
            result = await session.call_tool(name, args or {})
            texts = [c.text for c in result.content if getattr(c, "text", None)]
            return "\n".join(texts) or "(sem retorno)"
        except Exception as e:
            return f"Erro ao executar {name}: {e}"

    async def ask(self, text: str) -> str:
        llm_cfg = self.cfg["llm"]
        self.history.append({"role": "user", "content": text})

        for _ in range(llm_cfg.get("max_tool_rounds", 5)):
            resp = await self.llm.chat(
                model=llm_cfg["model"],
                messages=self.history,
                tools=self.tools or None,
                think=llm_cfg.get("think", False),
                keep_alive=llm_cfg.get("keep_alive", "10m"),
                options={"num_ctx": llm_cfg.get("num_ctx", 4096)},
            )
            msg = resp.message
            self.history.append(msg)

            if not msg.tool_calls:
                return msg.content.strip()

            for tc in msg.tool_calls:
                name, args = tc.function.name, tc.function.arguments
                print(f"  [tool] {name}({args})")
                output = await self._call_tool(name, args)
                print(f"  [tool] -> {output[:200]}")
                self.history.append(
                    {"role": "tool", "content": output, "tool_name": name}
                )

        return "Desculpe, não consegui concluir essa tarefa."

    def reset(self):
        self.history = self.history[:1]
