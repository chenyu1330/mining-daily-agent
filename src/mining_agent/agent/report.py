"""简报后处理：从工具返回中聚合引用来源，并追加溯源小节与数据声明。"""
from __future__ import annotations

import json
from datetime import datetime

from mining_agent.core.schemas import BriefingResult, Citation, SourceType


def strip_preamble(markdown: str) -> str:
    """裁掉模型在正文前的开场白，让简报从第一个 Markdown 标题(#)开始。

    例：去掉 "所有数据已收集完毕，现为你生成简报。" 这类前缀；
    若全文无标题则原样返回。
    """
    lines = markdown.splitlines()
    for i, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            return "\n".join(lines[i:]).strip()
    return markdown.strip()


def parse_tool_payload(raw: str) -> dict:
    """把工具返回的 JSON 文本解析为 dict；失败返回空 dict。"""
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def collect_citations(payload: dict) -> list[Citation]:
    """从单个工具返回里抽取 sources。"""
    out: list[Citation] = []
    for src in payload.get("sources", []) or []:
        if not isinstance(src, dict):
            continue
        out.append(Citation(
            title=src.get("title", "未命名来源"),
            url=src.get("url"),
            source_type=SourceType(src.get("source_type", "real")),
        ))
    return out


def is_mock_payload(payload: dict) -> bool:
    """该工具返回是否使用了 mock 数据。"""
    return payload.get("source_type") == SourceType.MOCK.value


def render_citations_section(citations: list[Citation]) -> str:
    """渲染"引用来源"小节，按出现顺序去重。"""
    if not citations:
        return ""
    seen: set[str] = set()
    lines = ["## 🔗 引用来源", ""]
    idx = 1
    for c in citations:
        # 有 URL 时按 URL 去重（同一文章的不同标题会被合并），否则按标题
        key = c.url or c.title
        if key in seen:
            continue
        seen.add(key)
        tag = " `[mock]`" if c.source_type == SourceType.MOCK else ""
        link = f"[{c.title}]({c.url})" if c.url else c.title
        lines.append(f"{idx}. {link}{tag}")
        idx += 1
    return "\n".join(lines)


def render_footer(result: BriefingResult) -> str:
    """数据声明 + 元信息脚注。"""
    data_note = (
        "⚠️ 本简报部分数据来自 **mock fallback**（仿真兜底），仅供演示，请以标注 `[mock]` 的来源为准并人工复核。"
        if result.used_mock
        else "✅ 本简报数据来自真实采集。"
    )
    return (
        f"---\n\n_{data_note}_\n\n"
        f"_由 {result.model} 通过 MCP 工具编排自动生成 · "
        f"工具调用 {result.tool_calls} 次 · "
        f"{result.generated_at.strftime('%Y-%m-%d %H:%M:%S')}_"
    )


def assemble(
    topic: str,
    body_markdown: str,
    citations: list[Citation],
    *,
    model: str,
    tool_calls: int,
    used_mock: bool,
    abstained: bool,
) -> BriefingResult:
    """把 Agent 正文 + 引用 + 脚注组装为最终简报。"""
    result = BriefingResult(
        topic=topic,
        generated_at=datetime.now(),
        model=model,
        markdown="",  # 占位，下方填充
        tool_calls=tool_calls,
        used_mock=used_mock,
        abstained=abstained,
        citations=citations,
    )
    parts = [strip_preamble(body_markdown)]
    cites = render_citations_section(citations)
    if cites:
        parts.append(cites)
    parts.append(render_footer(result))
    result.markdown = "\n\n".join(parts) + "\n"
    return result
