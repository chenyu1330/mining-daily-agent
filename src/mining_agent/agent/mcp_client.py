"""MCP client —— 以子进程方式拉起 3 个 MCP server（stdio 传输），发现并调用其工具。

这是 Agent 的"工具总线"：
- 通过官方 mcp SDK 的 stdio_client + ClientSession 连接每个 server；
- list_tools() 发现工具，转换成 OpenAI 兼容（DeepSeek）的 function tool 定义；
- call_tool() 把 Claude 的工具调用路由到对应 server。
"""
from __future__ import annotations

import os
import sys
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mining_agent.core.logging import get_logger

log = get_logger("agent.mcp")

# 3 个 MCP server 的启动命令（python -m ...），可直接复用到 mcp-config.json
SERVER_MODULES: dict[str, str] = {
    "mining-news-mcp": "mining_agent.servers.mining_news_server",
    "mineral-pdf-mcp": "mining_agent.servers.mineral_pdf_server",
    "lme-price-mcp": "mining_agent.servers.lme_price_server",
}


@dataclass
class MCPToolHub:
    """聚合多个 MCP server 的工具，提供统一发现/调用接口。"""

    _stack: AsyncExitStack = field(default_factory=AsyncExitStack)
    _tool_to_session: dict[str, ClientSession] = field(default_factory=dict)
    _tool_defs: list[dict[str, Any]] = field(default_factory=list)

    async def __aenter__(self) -> "MCPToolHub":
        await self.connect()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def connect(self) -> None:
        """拉起所有 server 并发现工具。"""
        for name, module in SERVER_MODULES.items():
            params = StdioServerParameters(
                command=sys.executable,
                args=["-m", module],
                env=os.environ.copy(),
            )
            read, write = await self._stack.enter_async_context(stdio_client(params))
            session = await self._stack.enter_async_context(ClientSession(read, write))
            await session.initialize()

            tools = (await session.list_tools()).tools
            for tool in tools:
                self._tool_to_session[tool.name] = session
                self._tool_defs.append({
                    "name": tool.name,
                    "description": tool.description or "",
                    "input_schema": tool.inputSchema,
                })
            log.info("mcp.server_connected", server=name,
                     tools=[t.name for t in tools])

    @property
    def openai_tools(self) -> list[dict[str, Any]]:
        """供 OpenAI 兼容接口（DeepSeek）使用的 function-calling tools 列表。"""
        return [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["input_schema"],
                },
            }
            for t in self._tool_defs
        ]

    async def call(self, name: str, arguments: dict[str, Any]) -> str:
        """调用某个工具，返回文本（FastMCP 把 dict 结果序列化为 JSON 文本）。"""
        session = self._tool_to_session.get(name)
        if session is None:
            raise KeyError(f"未知工具: {name}")
        log.info("mcp.tool_call", tool=name, args=arguments)
        result = await session.call_tool(name, arguments)
        parts = [c.text for c in result.content if getattr(c, "type", None) == "text"]
        return "\n".join(parts) if parts else "{}"

    async def aclose(self) -> None:
        await self._stack.aclose()
