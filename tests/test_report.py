"""简报后处理测试：引用聚合、mock 检测、组装。"""
from __future__ import annotations

from mining_agent.agent.report import (
    assemble,
    collect_citations,
    is_mock_payload,
    parse_tool_payload,
    render_citations_section,
)
from mining_agent.core.schemas import SourceType


def test_parse_tool_payload_handles_garbage():
    assert parse_tool_payload("not json") == {}
    assert parse_tool_payload('{"a": 1}') == {"a": 1}


def test_collect_citations_and_mock_flag():
    payload = {
        "source_type": "mock",
        "sources": [
            {"title": "RSS", "url": "http://x", "source_type": "real"},
            {"title": "兜底", "source_type": "mock"},
        ],
    }
    cites = collect_citations(payload)
    assert len(cites) == 2
    assert is_mock_payload(payload) is True


def test_render_citations_dedup():
    payload = {"sources": [{"title": "A", "url": "u"}, {"title": "A", "url": "u"}]}
    section = render_citations_section(collect_citations(payload))
    # 去重后只剩一条
    assert section.count("[A](u)") == 1


def test_assemble_marks_mock_footer():
    result = assemble(
        topic="Pilbara 锂矿", body_markdown="## 概要\n内容",
        citations=collect_citations({"sources": [{"title": "S", "source_type": "mock"}]}),
        model="deepseek-chat", tool_calls=3, used_mock=True, abstained=False,
    )
    assert "## 概要" in result.markdown
    assert "mock fallback" in result.markdown
    assert "引用来源" in result.markdown
    assert result.tool_calls == 3
