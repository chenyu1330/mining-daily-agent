"""Agent 编排器 —— 用真实 DeepSeek LLM 做任务规划与多工具调用，产出 Markdown 简报。

采用**手写 ReAct 风格的 agentic loop**（OpenAI 兼容 function calling），以便：
- 全程结构化日志；
- 逐次捕获工具返回里的引用来源与 mock 标记（用于溯源与 abstain）；
- 精确控制最大迭代次数与异常降级。

LLM 走真实 DeepSeek（deepseek-chat，OpenAI 兼容接口），需要 DEEPSEEK_API_KEY。
"""
from __future__ import annotations

import json

from openai import AsyncOpenAI

from mining_agent.core.config import get_settings
from mining_agent.core.logging import get_logger
from mining_agent.core.schemas import BriefingResult, Citation
from mining_agent.agent.mcp_client import MCPToolHub
from mining_agent.agent.prompts import build_system_prompt
from mining_agent.agent.report import (
    assemble,
    collect_citations,
    is_mock_payload,
    parse_tool_payload,
)

log = get_logger("agent.orchestrator")


class MissingAPIKeyError(RuntimeError):
    """未配置 DEEPSEEK_API_KEY。"""


def _require_api_key() -> str:
    key = get_settings().deepseek_api_key
    if not key:
        raise MissingAPIKeyError(
            "未检测到 DEEPSEEK_API_KEY。Agent 的规划与摘要走真实 DeepSeek，必须配置该 Key。\n"
            "请执行：cp .env.example .env 并填入 DEEPSEEK_API_KEY，"
            "或 export DEEPSEEK_API_KEY=sk-..."
        )
    return key


async def run_briefing(topic: str) -> BriefingResult:
    """对给定主题运行 Agent，返回完整简报。"""
    settings = get_settings()
    api_key = _require_api_key()

    client = AsyncOpenAI(api_key=api_key, base_url=settings.deepseek_base_url)
    system = build_system_prompt()

    citations: list[Citation] = []
    used_mock = False
    tool_calls = 0
    final_text = ""

    log.info("briefing.start", topic=topic, model=settings.agent_model)

    async with MCPToolHub() as hub:
        tools = hub.openai_tools
        messages: list[dict] = [
            {"role": "system", "content": system},
            {"role": "user", "content": topic},
        ]

        for iteration in range(settings.agent_max_iterations):
            resp = await client.chat.completions.create(
                model=settings.agent_model,
                max_tokens=settings.agent_max_tokens,
                messages=messages,
                tools=tools,
                tool_choice="auto",
            )
            msg = resp.choices[0].message
            log.info("briefing.turn", iteration=iteration,
                     finish_reason=resp.choices[0].finish_reason,
                     tool_calls=len(msg.tool_calls or []))

            # 回写 assistant 消息（含 tool_calls）
            assistant_msg: dict = {"role": "assistant", "content": msg.content or ""}
            if msg.tool_calls:
                assistant_msg["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name,
                                     "arguments": tc.function.arguments},
                    }
                    for tc in msg.tool_calls
                ]
            messages.append(assistant_msg)

            if msg.tool_calls:
                for tc in msg.tool_calls:
                    tool_calls += 1
                    name = tc.function.name
                    try:
                        args = json.loads(tc.function.arguments or "{}")
                        raw = await hub.call(name, args)
                    except Exception as exc:  # noqa: BLE001 - 失败也回传给模型
                        log.warning("briefing.tool_error", tool=name, error=str(exc))
                        raw = json.dumps({"error": str(exc)})
                    payload = parse_tool_payload(raw)
                    citations.extend(collect_citations(payload))
                    used_mock = used_mock or is_mock_payload(payload)
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": raw,
                    })
                continue

            # 无工具调用 -> 收尾
            final_text = msg.content or ""
            break
        else:
            log.warning("briefing.max_iterations", topic=topic)
            final_text = final_text or "（达到最大迭代次数，未能完成简报，请重试或缩小主题范围。）"

    abstained = any(k in final_text for k in ("待人工核实", "人工复核", "暂无数据"))
    result = assemble(
        topic=topic,
        body_markdown=final_text,
        citations=citations,
        model=settings.agent_model,
        tool_calls=tool_calls,
        used_mock=used_mock,
        abstained=abstained,
    )
    log.info("briefing.done", topic=topic, tool_calls=tool_calls,
             used_mock=used_mock, abstained=abstained, citations=len(result.citations))
    return result
