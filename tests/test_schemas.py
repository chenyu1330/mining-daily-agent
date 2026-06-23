"""数据模型测试：校验约束与序列化。"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from mining_agent.core.schemas import (
    BriefingRequest,
    ResourceEstimate,
    ResourceExtraction,
    SourceType,
)


def test_confidence_bounds():
    with pytest.raises(ValidationError):
        ResourceExtraction(
            pdf_url="x.pdf", project="p", commodity="lithium",
            source_type=SourceType.MOCK, confidence=1.5, estimates=[],
        )


def test_resource_estimate_json_roundtrip():
    e = ResourceEstimate(
        category="Indicated", tonnage_mt=100.0, grade=1.2, grade_unit="% Li2O",
    )
    dumped = e.model_dump(mode="json")
    assert dumped["category"] == "Indicated"
    assert dumped["tonnage_mt"] == 100.0


def test_briefing_request_min_length():
    with pytest.raises(ValidationError):
        BriefingRequest(topic="x")  # 少于 2 字
    ok = BriefingRequest(topic="Pilbara 锂矿")
    assert ok.save is False
