"""全链路 Pydantic 数据模型 —— MCP 工具的输入/输出契约 + 简报结构。

设计要点：
- 每个工具返回都带 `source_type`（real / mock）与 `sources`（引用溯源）。
- 这样 Agent 能据此做风险提示与 abstain（数据为 mock 或缺失时主动标注）。
"""
from __future__ import annotations

from datetime import date as _date
from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class SourceType(str, Enum):
    """数据来源类型。"""

    REAL = "real"  # 真实采集
    MOCK = "mock"  # 内置仿真兜底


class Citation(BaseModel):
    """引用溯源条目。"""

    title: str
    url: str | None = None
    source_type: SourceType = SourceType.REAL


# --------------------------------------------------------------------------- #
# 新闻
# --------------------------------------------------------------------------- #
class NewsArticle(BaseModel):
    title: str
    url: str | None = None
    published: str | None = None
    summary: str = ""


class NewsSearchResult(BaseModel):
    query: str
    days: int
    source_type: SourceType
    articles: list[NewsArticle] = Field(default_factory=list)
    sources: list[Citation] = Field(default_factory=list)


class ArticleContent(BaseModel):
    url: str
    title: str = ""
    text: str = ""
    source_type: SourceType
    sources: list[Citation] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# 储量（NI 43-101）
# --------------------------------------------------------------------------- #
class ResourceCategory(str, Enum):
    INDICATED = "Indicated"
    INFERRED = "Inferred"


class ResourceEstimate(BaseModel):
    category: ResourceCategory
    tonnage_mt: float = Field(..., description="矿石量，单位百万吨 (Mt)")
    grade: float = Field(..., description="品位")
    grade_unit: str = Field(..., description="品位单位，如 'g/t Au' 或 '% Li2O'")
    contained_metal: float | None = Field(None, description="金属量")
    metal_unit: str | None = Field(None, description="金属量单位，如 'koz' / 'kt'")


class ResourceExtraction(BaseModel):
    pdf_url: str
    project: str
    commodity: str
    source_type: SourceType
    confidence: float = Field(..., ge=0.0, le=1.0, description="抽取置信度，低则建议人工复核")
    estimates: list[ResourceEstimate] = Field(default_factory=list)
    sources: list[Citation] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# 价格行情
# --------------------------------------------------------------------------- #
class PriceQuote(BaseModel):
    commodity: str
    date: _date
    price: float
    currency: str = "USD"
    unit: str = "t"
    source_type: SourceType
    sources: list[Citation] = Field(default_factory=list)


class PricePoint(BaseModel):
    date: _date
    price: float


class PriceTrend(BaseModel):
    commodity: str
    days: int
    currency: str = "USD"
    unit: str = "t"
    source_type: SourceType
    change_pct: float = Field(..., description="区间涨跌幅 %")
    points: list[PricePoint] = Field(default_factory=list)
    sources: list[Citation] = Field(default_factory=list)


# --------------------------------------------------------------------------- #
# 简报
# --------------------------------------------------------------------------- #
class BriefingResult(BaseModel):
    """Agent 产出的最终简报。"""

    topic: str
    generated_at: datetime
    model: str
    markdown: str
    tool_calls: int = 0
    used_mock: bool = False
    abstained: bool = False
    citations: list[Citation] = Field(default_factory=list)


class BriefingRequest(BaseModel):
    """API 请求体。"""

    topic: str = Field(..., min_length=2, examples=["给我生成一份关于 Pilbara 锂矿的今日简报"])
    save: bool = False


ToolName = Literal["search", "fetch_article", "extract_resources", "get_price", "get_trend"]
