"""工具级评估脚本 —— 离线、确定性，验证 MCP 工具输出契约。

运行：USE_MOCK=true python eval/run_eval.py

评估维度：
1. 矿种归一准确率（commodity normalization accuracy）
2. 价格确定性（同输入两次调用结果一致 -> 可复现）
3. 储量抽取完整性（Indicated + Inferred 均被识别）
4. 新闻召回（query 至少返回 N 条）

退出码非 0 表示有用例失败，便于接入 CI。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# 让脚本无需安装即可运行
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.environ.setdefault("USE_MOCK", "true")  # 评估走 mock，保证可复现

from mining_agent.core.commodities import normalize_commodity  # noqa: E402
from mining_agent.servers.lme_price_server import (  # noqa: E402
    get_price_impl,
    get_trend_impl,
)
from mining_agent.servers.mineral_pdf_server import extract_resources_impl  # noqa: E402
from mining_agent.servers.mining_news_server import search_impl  # noqa: E402

GT = json.loads((Path(__file__).parent / "ground_truth.json").read_text("utf-8"))


def _check(name: str, passed: bool, detail: str = "") -> bool:
    mark = "✅" if passed else "❌"
    print(f"  {mark} {name}" + (f"  ({detail})" if detail else ""))
    return passed


def main() -> int:
    results: list[bool] = []

    print("\n[1] 矿种归一准确率")
    for case in GT["commodity_normalization"]:
        got = normalize_commodity(case["input"])
        results.append(_check(f"{case['input']!r} -> {case['expected']}",
                              got == case["expected"], f"got={got}"))

    print("\n[2] 价格确定性（可复现）")
    for case in GT["price_determinism"]:
        a = get_price_impl(case["commodity"], case["date"]).price
        b = get_price_impl(case["commodity"], case["date"]).price
        results.append(_check(f"{case['commodity']}@{case['date']}",
                              a == b, f"{a}=={b}"))

    print("\n[3] 储量抽取完整性")
    for case in GT["reserves_extraction"]:
        res = extract_resources_impl(case["pdf"])
        cats = {e.category.value for e in res.estimates}
        ok = res.commodity == case["commodity"] and len(cats) >= case["min_categories"]
        results.append(_check(f"{case['pdf']}", ok,
                              f"commodity={res.commodity}, cats={sorted(cats)}"))

    print("\n[4] 新闻召回")
    for case in GT["news_queries"]:
        res = search_impl(case["query"], case["days"])
        ok = len(res.articles) >= case["min_articles"]
        results.append(_check(f"query={case['query']!r}", ok,
                              f"articles={len(res.articles)}"))

    total, passed = len(results), sum(results)
    print(f"\n=== 评估结果：{passed}/{total} 通过 "
          f"(recall={passed / total:.0%}) ===\n")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
