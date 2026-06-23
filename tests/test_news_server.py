"""新闻 server 测试：mock fallback、关键词匹配、正文抓取。"""
from __future__ import annotations

from mining_agent.core.schemas import NewsSearchResult, SourceType
from mining_agent.servers.mining_news_server import fetch_article_impl, search_impl


def test_search_mock_returns_articles(force_mock):
    res = search_impl("lithium", days=7)
    assert isinstance(res, NewsSearchResult)
    assert res.source_type == SourceType.MOCK
    assert len(res.articles) >= 1
    assert all(a.title for a in res.articles)


def test_search_matches_chinese_keyword(force_mock):
    res = search_impl("锂", days=14)
    assert any("lithium" in a.url.lower() or "pilbara" in a.url.lower()
               for a in res.articles)


def test_search_broad_query_still_non_empty(force_mock):
    # 关键词命中不到时也要兜底返回，避免空简报
    res = search_impl("zzz-no-such-term", days=7)
    assert len(res.articles) >= 1


def test_fetch_article_example_is_mock(force_mock):
    art = fetch_article_impl("https://example.com/news/pilbara-spodumene-guidance")
    assert art.source_type == SourceType.MOCK
    assert art.text
