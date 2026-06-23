"""FastAPI 服务 —— 暴露 /briefing 接口，便于集成与演示。

启动：uvicorn mining_agent.serve.api:app --reload
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse

from mining_agent.agent.orchestrator import MissingAPIKeyError, run_briefing
from mining_agent.core.config import get_settings
from mining_agent.core.logging import get_logger
from mining_agent.core.schemas import BriefingRequest, BriefingResult

log = get_logger("api")

app = FastAPI(
    title="矿权日报 Agent",
    description="基于 MCP 协议的多工具矿业情报简报系统（新闻 + 储量 + 价格 + 风险 + 引用）。",
    version="0.1.0",
)


@app.get("/health", tags=["meta"])
def health() -> dict:
    """健康检查。含 LLM 是否就绪 / 是否强制 mock。"""
    s = get_settings()
    return {
        "status": "ok",
        "model": s.agent_model,
        "llm_ready": bool(s.deepseek_api_key),
        "force_mock": s.use_mock,
    }


@app.post("/briefing", response_model=BriefingResult, tags=["briefing"])
async def create_briefing(req: BriefingRequest) -> BriefingResult:
    """生成一份矿权日报，返回结构化结果（含 markdown 字段）。"""
    try:
        return await run_briefing(req.topic)
    except MissingAPIKeyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        log.error("api.briefing_failed", error=str(exc))
        raise HTTPException(status_code=500, detail=f"生成失败: {exc}") from exc


@app.post("/briefing.md", response_class=PlainTextResponse, tags=["briefing"])
async def create_briefing_markdown(req: BriefingRequest) -> str:
    """同上，但直接返回 Markdown 纯文本（便于浏览器/curl 查看）。"""
    result = await create_briefing(req)
    return result.markdown
