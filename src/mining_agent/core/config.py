"""集中式配置：从环境变量 / .env 读取，全部带类型与默认值。"""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置。环境变量优先，其次 .env 文件。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- LLM（DeepSeek，OpenAI 兼容接口）---
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    agent_model: str = "deepseek-chat"  # deepseek-chat 支持 function calling
    agent_max_tokens: int = 4096
    agent_max_iterations: int = 8

    # --- 数据源 ---
    use_mock: bool = False
    http_timeout: float = 10.0
    mining_news_rss: str = "https://www.mining.com/feed/"

    # --- 日志 ---
    log_level: str = "INFO"
    log_format: str = "console"  # console | json


@lru_cache
def get_settings() -> Settings:
    """单例配置。"""
    return Settings()
