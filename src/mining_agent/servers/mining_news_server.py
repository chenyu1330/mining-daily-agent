"""mining-news-mcp —— 矿业新闻聚合 MCP server。

工具：
- search(query, days)        近 N 天内匹配关键词的新闻列表
- fetch_article(url)         抓取单篇文章正文

真实数据：mining.com RSS（feedparser）+ 正文 HTTP 抓取。
mock fallback：网络不可用 / RSS 为空 / USE_MOCK=true 时，返回内置仿真新闻，
保证 Demo 必然可跑通。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import httpx

from mining_agent.core.commodities import normalize_commodity
from mining_agent.core.config import get_settings
from mining_agent.core.logging import get_logger
from mining_agent.core.schemas import (
    ArticleContent,
    Citation,
    NewsArticle,
    NewsSearchResult,
    SourceType,
)

log = get_logger("server.news")

# 矿种 -> 英文检索词，用于把中文 topic 补成英文去匹配英文 RSS，减少降级
_EN_TERMS: dict[str, str] = {
    "lithium": "lithium",
    "copper": "copper",
    "gold": "gold",
    "iron_ore": "iron ore",
    "nickel": "nickel",
    "zinc": "zinc",
}


def _search_tokens(query: str) -> list[str]:
    """把 query 拆成匹配 token，并自动补上对应矿种的英文检索词。"""
    tokens = [t for t in re.split(r"\W+", query.lower()) if len(t) > 2]
    en = _EN_TERMS.get(normalize_commodity(query), "")
    tokens.extend(en.split())
    return tokens

# 内置仿真新闻（覆盖锂/铜/铁矿/金，带真实风格的标题与时间）
_MOCK_NEWS: list[dict] = [
    {
        "title": "Pilbara Minerals lifts spodumene output guidance amid firm lithium demand",
        "url": "https://example.com/news/pilbara-spodumene-guidance",
        "summary": "Pilbara Minerals raised its FY production guidance for spodumene concentrate, "
        "citing resilient demand from Chinese converters despite recent price softness.",
        "tags": ["lithium", "pilbara", "锂"],
    },
    {
        "title": "Australia tightens critical minerals export review for lithium projects",
        "url": "https://example.com/news/australia-critical-minerals-policy",
        "summary": "Australia's DISR signalled stricter foreign-investment screening on "
        "lithium and rare-earth assets under its Critical Minerals Strategy.",
        "tags": ["lithium", "policy", "锂", "政策", "澳洲"],
    },
    {
        "title": "Copper prices steady as LME inventories draw down",
        "url": "https://example.com/news/copper-lme-inventory",
        "summary": "Copper held near multi-week highs as visible LME stocks declined, "
        "tightening the spot market.",
        "tags": ["copper", "铜"],
    },
    {
        "title": "Iron ore retreats on softer China steel margins",
        "url": "https://example.com/news/iron-ore-china-steel",
        "summary": "Iron ore futures eased as Chinese mills trimmed output on weak "
        "construction-sector steel demand.",
        "tags": ["iron", "iron_ore", "铁矿", "铁矿石"],
    },
    {
        "title": "Newmont reports higher indicated gold resources at flagship asset",
        "url": "https://example.com/news/newmont-gold-resources",
        "summary": "Newmont's updated NI 43-101 lifted indicated resources, supported by "
        "infill drilling at its flagship operation.",
        "tags": ["gold", "金", "newmont", "ni 43-101"],
    },
]


def _mock_search(query: str, days: int) -> NewsSearchResult:
    q = query.lower()
    now = datetime.now(timezone.utc)
    matched = []
    for i, item in enumerate(_MOCK_NEWS):
        if any(t in q for t in item["tags"]) or q in item["title"].lower():
            published = (now - timedelta(days=i)).isoformat()
            matched.append(
                NewsArticle(
                    title=item["title"], url=item["url"],
                    published=published, summary=item["summary"],
                )
            )
    if not matched:  # 关键词太宽 -> 给前 3 条，保证 Demo 不空
        matched = [
            NewsArticle(title=it["title"], url=it["url"],
                        published=(now - timedelta(days=i)).isoformat(),
                        summary=it["summary"])
            for i, it in enumerate(_MOCK_NEWS[:3])
        ]
    sources = [Citation(title="矿业新闻（仿真兜底）", source_type=SourceType.MOCK)]
    sources += [Citation(title=a.title, url=a.url, source_type=SourceType.MOCK)
                for a in matched if a.url]
    return NewsSearchResult(
        query=query, days=days, source_type=SourceType.MOCK, articles=matched,
        sources=sources,
    )


def search_impl(query: str, days: int = 7) -> NewsSearchResult:
    settings = get_settings()
    if settings.use_mock:
        log.info("news.forced_mock", query=query)
        return _mock_search(query, days)

    try:
        import feedparser  # 局部 import，离线时仍可用 mock

        resp = httpx.get(settings.mining_news_rss, timeout=settings.http_timeout,
                         headers={"User-Agent": "mining-daily-agent/0.1"})
        resp.raise_for_status()
        feed = feedparser.parse(resp.content)
        if not feed.entries:
            raise ValueError("RSS 无条目")

        tokens = _search_tokens(query)  # 含中文 topic 自动补的英文检索词
        articles: list[NewsArticle] = []
        for entry in feed.entries:
            title = getattr(entry, "title", "")
            summary = re.sub(r"<[^>]+>", "", getattr(entry, "summary", ""))[:400]
            blob = f"{title} {summary}".lower()
            if tokens and not any(tok in blob for tok in tokens):
                continue
            published = getattr(entry, "published", None)
            articles.append(NewsArticle(
                title=title, url=getattr(entry, "link", None),
                published=published, summary=summary,
            ))
        if not articles:  # 真实源拿到但没命中关键词 -> mock 兜底，避免空简报
            log.info("news.real_empty_match", query=query)
            return _mock_search(query, days)

        articles = articles[:10]
        log.info("news.real_ok", query=query, count=len(articles))
        # 把真实文章链接纳入引用源，直接满足"引用源链接"要求
        sources = [Citation(title="mining.com RSS", url=settings.mining_news_rss)]
        sources += [Citation(title=a.title, url=a.url) for a in articles if a.url]
        return NewsSearchResult(
            query=query, days=days, source_type=SourceType.REAL,
            articles=articles, sources=sources,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("news.real_failed", query=query, error=str(exc))
        return _mock_search(query, days)


def fetch_article_impl(url: str) -> ArticleContent:
    settings = get_settings()
    if settings.use_mock or url.startswith("https://example.com"):
        item = next((i for i in _MOCK_NEWS if i["url"] == url), None)
        text = (item["summary"] if item else "（无正文，示例文章）")
        return ArticleContent(
            url=url, title=(item["title"] if item else ""), text=text,
            source_type=SourceType.MOCK,
            sources=[Citation(title="文章正文（仿真兜底）", url=url, source_type=SourceType.MOCK)],
        )
    try:
        resp = httpx.get(url, timeout=settings.http_timeout, follow_redirects=True,
                         headers={"User-Agent": "mining-daily-agent/0.1"})
        resp.raise_for_status()
        html = resp.text
        title_m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
        title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else ""
        # 极简正文抽取：去脚本/标签后取前 2000 字
        body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
        body = re.sub(r"<[^>]+>", " ", body)
        body = re.sub(r"\s+", " ", body).strip()[:2000]
        log.info("article.real_ok", url=url, length=len(body))
        return ArticleContent(
            url=url, title=title, text=body, source_type=SourceType.REAL,
            sources=[Citation(title=title or url, url=url)],
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("article.real_failed", url=url, error=str(exc))
        return ArticleContent(
            url=url, title="", text="（正文抓取失败，已降级）",
            source_type=SourceType.MOCK,
            sources=[Citation(title="正文抓取失败", url=url, source_type=SourceType.MOCK)],
        )


def build_server():  # pragma: no cover
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("mining-news-mcp")

    @mcp.tool()
    def search(query: str, days: int = 7) -> dict:
        """搜索近 N 天矿业新闻。query 支持中英文关键词或矿种/项目名。"""
        return search_impl(query, days).model_dump(mode="json")

    @mcp.tool()
    def fetch_article(url: str) -> dict:
        """抓取单篇文章正文。"""
        return fetch_article_impl(url).model_dump(mode="json")

    return mcp


def main() -> None:  # pragma: no cover
    build_server().run()


if __name__ == "__main__":  # pragma: no cover
    main()
