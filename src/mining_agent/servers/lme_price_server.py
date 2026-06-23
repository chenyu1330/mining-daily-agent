"""lme-price-mcp —— 价格行情 MCP server。

工具：
- get_price(commodity, date)        指定日期收盘价
- get_trend(commodity, days)        近 N 日价格走势 + 涨跌幅

数据策略（真实优先、失败降级、来源透明）：
1. 真实源：对铜/金/铁矿，直连 **Yahoo Finance** 公开行情接口（免费、无需 key），
   通过期货合约取每日收盘价（铜 HG=F、金 GC=F、铁矿 TIO=F）。
2. 兜底：锂/锌/镍等无稳定免费现货源（LME/SHFE 有登录墙+频控），
   以及 Yahoo 抓取失败时，回落到**确定性仿真生成器**，并标注 source_type=mock。
可选：配置 PRICE_API_URL（返回 {"price": <float>}）时优先用该自建真实接口。
"""
from __future__ import annotations

import hashlib
import os
from datetime import date, datetime, timedelta, timezone

import httpx

from mining_agent.core.commodities import (
    BASE_PRICES,
    PRICE_UNITS,
    normalize_commodity,
)
from mining_agent.core.config import get_settings
from mining_agent.core.logging import get_logger
from mining_agent.core.schemas import (
    Citation,
    PricePoint,
    PriceQuote,
    PriceTrend,
    SourceType,
)

log = get_logger("server.price")

# 矿种 -> (Yahoo 合约符号, 价格换算系数 -> 归一到我方单位, 我方单位)
#   gold:  GC=F  USD/oz   -> oz        (×1)
#   copper:HG=F  USD/lb   -> USD/t     (×2204.62)
#   iron:  TIO=F USD/t    -> USD/dmt   (×1)
YAHOO_SYMBOLS: dict[str, tuple[str, float]] = {
    "gold": ("GC=F", 1.0),
    "copper": ("HG=F", 2204.62),
    "iron_ore": ("TIO=F", 1.0),
}


def _yahoo_series(commodity: str, days: int) -> dict[date, float] | None:
    """从 Yahoo Finance 取每日收盘价序列；不支持/失败返回 None -> 走兜底。"""
    if commodity not in YAHOO_SYMBOLS:
        return None
    symbol, factor = YAHOO_SYMBOLS[commodity]
    rng = "5d" if days <= 5 else "1mo" if days <= 30 else "3mo" if days <= 90 else "6mo"
    settings = get_settings()
    try:
        resp = httpx.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
            params={"range": rng, "interval": "1d"},
            timeout=settings.http_timeout,
            headers={"User-Agent": "Mozilla/5.0 mining-daily-agent/0.1"},
        )
        resp.raise_for_status()
        result = resp.json()["chart"]["result"][0]
        timestamps = result["timestamp"]
        closes = result["indicators"]["quote"][0]["close"]
        series: dict[date, float] = {}
        for ts, close in zip(timestamps, closes):
            if close is None:
                continue
            d = datetime.fromtimestamp(ts, tz=timezone.utc).date()
            series[d] = round(close * factor, 2)
        if series:
            log.info("price.yahoo_ok", commodity=commodity, symbol=symbol, points=len(series))
            return series
        return None
    except Exception as exc:  # noqa: BLE001 - 任何失败都降级
        log.warning("price.yahoo_failed", commodity=commodity, error=str(exc))
        return None


def _yahoo_citation(commodity: str) -> Citation:
    symbol, _ = YAHOO_SYMBOLS[commodity]
    return Citation(title=f"Yahoo Finance 行情 ({symbol})",
                    url=f"https://finance.yahoo.com/quote/{symbol}")


# --- 确定性仿真兜底 --------------------------------------------------------- #
def _seeded_factor(commodity: str, day: date) -> float:
    """由 (矿种, 日期) 派生 0.9~1.1 的确定性波动因子，保证可复现。"""
    seed = f"{commodity}:{day.isoformat()}".encode()
    h = int(hashlib.sha256(seed).hexdigest(), 16)
    return 0.90 + (h % 2000) / 10000.0  # [0.90, 1.10)


def _synthetic_price(commodity: str, day: date) -> float:
    return round(BASE_PRICES[commodity] * _seeded_factor(commodity, day), 2)


def _try_custom_api(commodity: str, day: date) -> float | None:
    """可选：自建真实价格接口 PRICE_API_URL。"""
    url = os.getenv("PRICE_API_URL")
    if not url:
        return None
    try:
        resp = httpx.get(url, params={"commodity": commodity, "date": day.isoformat()}, timeout=8.0)
        resp.raise_for_status()
        return float(resp.json()["price"])
    except Exception as exc:  # noqa: BLE001
        log.warning("price.custom_failed", commodity=commodity, error=str(exc))
        return None


# --------------------------------------------------------------------------- #
# 核心实现（可被测试直接调用）
# --------------------------------------------------------------------------- #
def get_price_impl(commodity: str, on_date: str | None = None) -> PriceQuote:
    settings = get_settings()
    canon = normalize_commodity(commodity)
    day = date.fromisoformat(on_date) if on_date else date.today()
    unit = PRICE_UNITS[canon]

    # 1) Yahoo 真实行情
    if not settings.use_mock:
        series = _yahoo_series(canon, 30)
        if series:
            price = series.get(day) or series[max(series)]  # 请求日无数据用最新收盘
            return PriceQuote(commodity=canon, date=day, price=price, unit=unit,
                              source_type=SourceType.REAL, sources=[_yahoo_citation(canon)])
        # 2) 自建接口
        custom = _try_custom_api(canon, day)
        if custom is not None:
            return PriceQuote(commodity=canon, date=day, price=custom, unit=unit,
                              source_type=SourceType.REAL,
                              sources=[Citation(title=f"{canon} 自建价格接口", url=os.getenv("PRICE_API_URL"))])

    # 3) 确定性仿真兜底
    price = _synthetic_price(canon, day)
    log.info("price.mock", commodity=canon, price=price)
    return PriceQuote(commodity=canon, date=day, price=price, unit=unit,
                      source_type=SourceType.MOCK,
                      sources=[Citation(title=f"{canon} 价格（仿真兜底）", source_type=SourceType.MOCK)])


def get_trend_impl(commodity: str, days: int = 7) -> PriceTrend:
    settings = get_settings()
    canon = normalize_commodity(commodity)
    days = max(2, min(days, 90))
    unit = PRICE_UNITS[canon]

    # 1) Yahoo 真实序列
    if not settings.use_mock:
        series = _yahoo_series(canon, days)
        if series:
            ordered = sorted(series.items())[-days:]
            points = [PricePoint(date=d, price=p) for d, p in ordered]
            first, last = points[0].price, points[-1].price
            change = round((last - first) / first * 100, 2) if first else 0.0
            log.info("price.yahoo_trend", commodity=canon, days=len(points), change_pct=change)
            return PriceTrend(commodity=canon, days=len(points), unit=unit, change_pct=change,
                              points=points, source_type=SourceType.REAL,
                              sources=[_yahoo_citation(canon)])

    # 2) 确定性仿真兜底
    today = date.today()
    points = [PricePoint(date=today - timedelta(days=i), price=_synthetic_price(canon, today - timedelta(days=i)))
              for i in range(days - 1, -1, -1)]
    first, last = points[0].price, points[-1].price
    change = round((last - first) / first * 100, 2) if first else 0.0
    log.info("price.trend", commodity=canon, days=days, change_pct=change, source_type="mock")
    return PriceTrend(commodity=canon, days=days, unit=unit, change_pct=change,
                      points=points, source_type=SourceType.MOCK,
                      sources=[Citation(title=f"{canon} 近 {days} 日走势（仿真兜底）",
                                        source_type=SourceType.MOCK)])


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
        铜/金/铁矿走 Yahoo 真实行情，其余走确定性仿真兜底。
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
