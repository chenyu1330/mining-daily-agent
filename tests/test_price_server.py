"""价格 server 测试：确定性、schema、走势涨跌幅。

统一在 force_mock 下跑，保证离线、确定性；真实 Yahoo 行情路径在 Docker 中手工验证。
"""
from __future__ import annotations

from datetime import date

from mining_agent.core.schemas import PriceQuote, PriceTrend, SourceType
from mining_agent.servers.lme_price_server import get_price_impl, get_trend_impl


def test_get_price_returns_valid_quote(force_mock):
    q = get_price_impl("copper", "2026-06-01")
    assert isinstance(q, PriceQuote)
    assert q.commodity == "copper"
    assert q.date == date(2026, 6, 1)
    assert q.price > 0
    assert q.unit == "t"


def test_get_price_is_deterministic(force_mock):
    a = get_price_impl("lithium", "2026-06-01")
    b = get_price_impl("锂", "2026-06-01")  # 中文别名归一为 lithium
    assert a.price == b.price  # 同矿种同日期 -> 价格可复现


def test_natural_language_commodity_normalized(force_mock):
    q = get_price_impl("Pilbara 锂矿项目")
    assert q.commodity == "lithium"


def test_get_trend_length_and_change(force_mock):
    t = get_trend_impl("nickel", days=7)
    assert isinstance(t, PriceTrend)
    assert len(t.points) == 7
    first, last = t.points[0].price, t.points[-1].price
    assert abs(t.change_pct - round((last - first) / first * 100, 2)) < 1e-6


def test_get_trend_clamps_days(force_mock):
    assert len(get_trend_impl("gold", days=1).points) == 2  # 下限 2
    assert len(get_trend_impl("gold", days=999).points) == 90  # 上限 90


def test_force_mock_source_is_mock(force_mock):
    q = get_price_impl("copper")
    assert q.source_type == SourceType.MOCK
    assert q.sources and q.sources[0].source_type == SourceType.MOCK
