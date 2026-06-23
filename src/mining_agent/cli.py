"""命令行入口：python -m mining_agent "给我生成一份关于 Pilbara 锂矿的今日简报"
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from mining_agent.agent.orchestrator import MissingAPIKeyError, run_briefing
from mining_agent.core.logging import get_logger

log = get_logger("cli")

DEFAULT_TOPIC = "给我生成一份关于 Pilbara 锂矿的今日简报"


def _parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="mining_agent",
        description="MCP 矿权日报 Agent —— 生成含新闻/储量/价格/风险/引用的 Markdown 简报",
    )
    p.add_argument("topic", nargs="?", default=DEFAULT_TOPIC, help="简报主题（自然语言）")
    p.add_argument("-o", "--output", type=Path, help="将简报写入该文件（默认仅打印到 stdout）")
    return p.parse_args(argv)


async def _amain(argv: list[str]) -> int:
    args = _parse_args(argv)
    try:
        result = await run_briefing(args.topic)
    except MissingAPIKeyError as exc:
        print(f"\n❌ {exc}\n", file=sys.stderr)
        return 2

    # 简报正文打印到 stdout（便于重定向）
    print(result.markdown)
    if args.output:
        args.output.write_text(result.markdown, encoding="utf-8")
        log.info("cli.saved", path=str(args.output))
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(_amain(argv if argv is not None else sys.argv[1:]))


if __name__ == "__main__":
    raise SystemExit(main())
