"""测试夹具：强制 mock 数据源，保证测试离线可跑、可复现。"""
from __future__ import annotations

import pytest

from mining_agent.core.config import get_settings


@pytest.fixture
def force_mock(monkeypatch):
    """把数据源切到 mock fallback（不影响是否需要 LLM）。"""
    monkeypatch.setenv("USE_MOCK", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
