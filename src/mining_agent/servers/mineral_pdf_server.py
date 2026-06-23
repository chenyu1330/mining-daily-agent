"""mineral-pdf-mcp —— NI 43-101 储量抽取 MCP server。

工具：
- extract_resources(pdf_url)   从 NI 43-101 PDF 抽取 Indicated / Inferred 储量

真实数据：httpx 下载 PDF -> pdfplumber 解析文本 -> 正则抽取储量行。
mock fallback：URL 不可达 / 解析不出表格 / USE_MOCK=true 时，按矿种返回
内置仿真储量数据，并把 confidence 调低，提示 Agent 进入 abstain / 人工复核。
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import httpx

from mining_agent.core.commodities import normalize_commodity
from mining_agent.core.config import get_settings
from mining_agent.core.logging import get_logger
from mining_agent.core.schemas import (
    Citation,
    ResourceCategory,
    ResourceEstimate,
    ResourceExtraction,
    SourceType,
)

log = get_logger("server.pdf")

# 按矿种的内置仿真储量（量级贴近真实 NI 43-101 披露）
_MOCK_RESOURCES: dict[str, dict] = {
    "lithium": {
        "project": "Pilbara — Pilgangoora (示例)",
        "estimates": [
            {"category": "Indicated", "tonnage_mt": 214.4, "grade": 1.20,
             "grade_unit": "% Li2O", "contained_metal": 2573.0, "metal_unit": "kt Li2O"},
            {"category": "Inferred", "tonnage_mt": 95.3, "grade": 1.10,
             "grade_unit": "% Li2O", "contained_metal": 1048.0, "metal_unit": "kt Li2O"},
        ],
    },
    "gold": {
        "project": "Newmont — Flagship (示例)",
        "estimates": [
            {"category": "Indicated", "tonnage_mt": 320.0, "grade": 0.85,
             "grade_unit": "g/t Au", "contained_metal": 8740.0, "metal_unit": "koz Au"},
            {"category": "Inferred", "tonnage_mt": 110.0, "grade": 0.62,
             "grade_unit": "g/t Au", "contained_metal": 2190.0, "metal_unit": "koz Au"},
        ],
    },
    "copper": {
        "project": "Generic Copper Porphyry (示例)",
        "estimates": [
            {"category": "Indicated", "tonnage_mt": 540.0, "grade": 0.48,
             "grade_unit": "% Cu", "contained_metal": 2592.0, "metal_unit": "kt Cu"},
            {"category": "Inferred", "tonnage_mt": 210.0, "grade": 0.39,
             "grade_unit": "% Cu", "contained_metal": 819.0, "metal_unit": "kt Cu"},
        ],
    },
}

# 抽取行的正则：捕获 类别 + 矿石量(Mt) + 品位
_ROW_RE = re.compile(
    r"(Indicated|Inferred)[^\d]{0,40}?([\d,]+(?:\.\d+)?)\s*(?:Mt|million\s*tonnes)?"
    r"[^\d]{0,40}?([\d]+(?:\.\d+)?)\s*(g/t|%)",
    re.IGNORECASE,
)


def _mock_extract(pdf_url: str) -> ResourceExtraction:
    canon = normalize_commodity(pdf_url)
    data = _MOCK_RESOURCES.get(canon, _MOCK_RESOURCES["lithium"])
    estimates = [
        ResourceEstimate(
            category=ResourceCategory(e["category"]),
            tonnage_mt=e["tonnage_mt"], grade=e["grade"], grade_unit=e["grade_unit"],
            contained_metal=e["contained_metal"], metal_unit=e["metal_unit"],
        )
        for e in data["estimates"]
    ]
    log.info("pdf.mock", commodity=canon, project=data["project"])
    return ResourceExtraction(
        pdf_url=pdf_url, project=data["project"], commodity=canon,
        source_type=SourceType.MOCK, confidence=0.35, estimates=estimates,
        sources=[Citation(title=f"{data['project']} 储量（仿真兜底）",
                          url=pdf_url, source_type=SourceType.MOCK)],
    )


def extract_resources_impl(pdf_url: str) -> ResourceExtraction:
    settings = get_settings()
    is_http = pdf_url.lower().startswith("http")
    local_path = Path(pdf_url)
    is_local = local_path.is_file()

    # 既非 http 也非本地存在文件，或强制 mock -> 走兜底
    if settings.use_mock or not (is_http or is_local):
        return _mock_extract(pdf_url)

    try:
        import pdfplumber

        if is_http:
            resp = httpx.get(pdf_url, timeout=settings.http_timeout, follow_redirects=True,
                             headers={"User-Agent": "mining-daily-agent/0.1"})
            resp.raise_for_status()
            content = resp.content
        else:
            content = local_path.read_bytes()

        text_parts: list[str] = []
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages[:40]:  # 限页数，避免超大 PDF 拖垮
                text_parts.append(page.extract_text() or "")
        full = "\n".join(text_parts)

        estimates: list[ResourceEstimate] = []
        for m in _ROW_RE.finditer(full):
            category, tonnage, grade, unit = m.groups()
            estimates.append(ResourceEstimate(
                category=ResourceCategory(category.capitalize()),
                tonnage_mt=float(tonnage.replace(",", "")),
                grade=float(grade),
                grade_unit=("g/t" if unit.lower() == "g/t" else "%"),
            ))
        if not estimates:
            raise ValueError("未在 PDF 中识别到 Indicated/Inferred 储量表")

        commodity = normalize_commodity(full[:2000] + " " + pdf_url)
        log.info("pdf.real_ok", url=pdf_url, rows=len(estimates))
        return ResourceExtraction(
            pdf_url=pdf_url, project="(从 PDF 抽取)", commodity=commodity,
            source_type=SourceType.REAL,
            confidence=0.8 if len(estimates) >= 2 else 0.55,
            estimates=estimates,
            sources=[Citation(title="NI 43-101 PDF", url=pdf_url)],
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("pdf.real_failed", url=pdf_url, error=str(exc))
        return _mock_extract(pdf_url)


def build_server():  # pragma: no cover
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("mineral-pdf-mcp")

    @mcp.tool()
    def extract_resources(pdf_url: str) -> dict:
        """从 NI 43-101 矿权报告 PDF 抽取 Indicated / Inferred 储量。

        返回含矿石量(Mt)、品位、金属量，以及抽取置信度 confidence
        （低于 0.5 建议人工复核）。
        """
        return extract_resources_impl(pdf_url).model_dump(mode="json")

    return mcp


def main() -> None:  # pragma: no cover
    build_server().run()


if __name__ == "__main__":  # pragma: no cover
    main()
