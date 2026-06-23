"""结构化日志（structlog）。

- 所有日志写到 **stderr**，避免污染 MCP server 的 stdout（stdio 传输用 stdout 传 JSON-RPC）。
- 支持 console（人读）与 json（机读）两种格式。
"""
from __future__ import annotations

import logging
import sys

import structlog

from .config import get_settings

_configured = False


def configure_logging() -> None:
    """初始化 structlog，幂等。"""
    global _configured
    if _configured:
        return

    settings = get_settings()
    level = getattr(logging, settings.log_level.upper(), logging.INFO)

    # 关键：日志输出到 stderr，MCP server 的 stdout 只能跑协议数据
    logging.basicConfig(format="%(message)s", stream=sys.stderr, level=level)

    shared = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]
    renderer = (
        structlog.processors.JSONRenderer()
        if settings.log_format == "json"
        else structlog.dev.ConsoleRenderer(colors=True)
    )

    structlog.configure(
        processors=[*shared, renderer],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )
    _configured = True


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """获取带名字的 logger。"""
    configure_logging()
    return structlog.get_logger(name)
