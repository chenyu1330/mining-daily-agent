"""PDF 储量抽取 server 测试：mock fallback、置信度、矿种归一。"""
from __future__ import annotations

from mining_agent.core.schemas import ResourceCategory, ResourceExtraction, SourceType
from mining_agent.servers.mineral_pdf_server import extract_resources_impl


def test_extract_non_http_falls_back_to_mock():
    res = extract_resources_impl("pilbara-ni43101.pdf")
    assert isinstance(res, ResourceExtraction)
    assert res.source_type == SourceType.MOCK
    assert res.commodity == "lithium"
    # mock 数据置信度低 -> 触发人工复核提示
    assert res.confidence < 0.5


def test_extract_has_indicated_and_inferred():
    res = extract_resources_impl("newmont-gold-ni43101.pdf")
    cats = {e.category for e in res.estimates}
    assert ResourceCategory.INDICATED in cats
    assert ResourceCategory.INFERRED in cats
    assert res.commodity == "gold"


def test_local_sample_pdf_is_really_parsed():
    """内置示例 NI 43-101 走真实 pdfplumber 解析（非 mock）。"""
    res = extract_resources_impl("examples/sample_ni43101_pilgangoora.pdf")
    assert res.source_type == SourceType.REAL
    assert res.commodity == "lithium"
    assert res.confidence >= 0.5
    cats = {e.category for e in res.estimates}
    assert ResourceCategory.INDICATED in cats and ResourceCategory.INFERRED in cats


def test_estimates_have_positive_tonnage_and_grade():
    res = extract_resources_impl("copper-ni43101.pdf")
    assert res.estimates
    for e in res.estimates:
        assert e.tonnage_mt > 0
        assert e.grade > 0
        assert e.grade_unit
