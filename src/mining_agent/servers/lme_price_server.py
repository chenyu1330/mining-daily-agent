"""lme-price-mcp —— 价格行情 MCP server。

工具：
- get_price(commodity, date)        指定日期收盘价
- get_trend(commodity, days)        近 N 日价格走势 + 涨跌幅

真实 LME/SHFE 行情接口存在登录墙与频控，难以稳定免费获取。
本 server 默认使用 **确定性仿真生成器**（基于矿种基准价 + 日期种子的随机游走），
并明确标注 source_type=mock，保证 Demo 必然可跑通且数据可复现。
如配置了 PRICE_API_URL（返回 {"price": <float>}），则优先尝试真实抓取。
"""
from __future__ import annotations

import hashlib
import os
from datetime import date, datetime, timedelta

import httpx

from mining_agent.core.commodities import (
    BASE_PRICES,
    PRICE_UNITS,
    normalize_commodity,
)
from mining_agent.core.logging import get_logger
from mining_agent.core.schemas import (
    Citation,
    PricePoint,
    PriceQuote,
    PriceTrend,
    SourceType,
)

log = get_logger("server.price")


def _seeded_factor(commodity: str, day: date) -> float:
    """由 (矿种, 日期) 派生 0.9~1.1 的确定性波动因子，保证可复现。"""
    seed = f"{commodity}:{day.isoformat()}".encode()
    h = int(hashlib.sha256(seed).hexdigest(), 16)
    return 0.90 + (h % 2000) / 10000.0  # [0.90, 1.10)


def _synthetic_price(commodity: str, day: date) -> float:
    base = BASE_PRICES[commodity]
    return round(base * _seeded_factor(commodity, day), 2)


def _try_real_price(commodity: str, day: date) -> float | None:
    """可选真实抓取。返回 None 表示不可用 -> 走 mock。"""
    url = os.getenv("PRICE_API_URL")
    if not url:
        return None
    try:
        resp = httpx.get(url, params={"commodity": commodity, "date": day.isoformat()}, timeout=8.0)
        resp.raise_for_status()
        price = float(resp.json()["price"])
        log.info("price.real_ok", commodity=commodity, price=price)
        return price
    except Exception as exc:  # noqa: BLE001 - 任何失败都降级 mock
        log.warning("price.real_failed", commodity=commodity, error=str(exc))
        return None


# --------------------------------------------------------------------------- #
# 核心实现（可被测试直接调用）
# --------------------------------------------------------------------------- #
def get_price_impl(commodity: str, on_date: str | None = None) -> PriceQuote:
    canon = normalize_commodity(commodity)
    day = date.fromisoformat(on_date) if on_date else date.today()

    real = _try_real_price(canon, day)
    if real is not None:
        return PriceQuote(
            commodity=canon, date=day, price=real, unit=PRICE_UNITS[canon],
            source_type=SourceType.REAL,
            sources=[Citation(title=f"{canon} 实时价格接口", url=os.getenv("PRICE_API_URL"))],
        )

    price = _synthetic_price(canon, day)
    log.info("price.mock", commodity=canon, price=price)
    return PriceQuote(
        commodity=canon, date=day, price=price, unit=PRICE_UNITS[canon],
        source_type=SourceType.MOCK,
        sources=[Citation(title=f"{canon} 价格（仿真兜底）", source_type=SourceType.MOCK)],
    )


def get_trend_impl(commodity: str, days: int = 7) -> PriceTrend:
    canon = normalize_commodity(commodity)
    days = max(2, min(days, 90))
    today = date.today()

    points: list[PricePoint] = []
    used_mock = False
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        real = _try_real_price(canon, d)
        if real is not None:
            points.append(PricePoint(date=d, price=real))
        else:
            used_mock = True
            points.append(PricePoint(date=d, price=_synthetic_price(canon, d)))

    first, last = points[0].price, points[-1].price
    change = round((last - first) / first * 100, 2) if first else 0.0
    stype = SourceType.MOCK if used_mock else SourceType.REAL
    log.info("price.trend", commodity=canon, days=days, change_pct=change, source_type=stype.value)
    return PriceTrend(
        commodity=canon, days=days, unit=PRICE_UNITS[canon], change_pct=change,
        points=points, source_type=stype,
        sources=[Citation(
            title=f"{canon} 近 {days} 日走势" + ("（仿真兜底）" if used_mock else ""),
            source_type=stype,
        )],
    )


# --------------------------------------------------------------------------- #
# MCP 注册
# --------------------------------------------------------------------------- #
def build_server():  # pragma: no cover - 依赖 mcp 运行时
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("lme-price-mcp")

    @mcp.tool()
    def get_price(commodity: str, date: str | None = None) -> dict:
        """获取某矿种在指定日期（默认今天，YYYY-MM-DD）的收盘价。

        commodity 支持英文/中文/项目名（如 copper / 锂 / Pilbara），自动归一矿种。
        """
        return get_price_impl(commodity, date).model_dump(mode="json")

    @mcp.tool()
    def get_trend(commodity: str, days: int = 7) -> dict:
        """获取某矿种近 N 日（2~90）的价格走势与区间涨跌幅。"""
        return get_trend_impl(commodity, days).model_dump(mode="json")

    return mcp


def main() -> None:  # pragma: no cover
    build_server().run()


if __name__ == "__main__":  # pragma: no cover
    main()
