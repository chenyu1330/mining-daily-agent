# RUN —— 5 分钟跑起来

> 目标：面试官在 5 分钟内看到 Agent 产出一份完整的「矿权日报」。
> Agent 的规划与摘要走**真实 DeepSeek**，因此需要一个 `DEEPSEEK_API_KEY`。
> 数据源（新闻/储量/价格）默认真实采集，不稳定时自动降级到 mock，**离线也能跑通**。

---

## 0. 前置：一个 DeepSeek API Key

```bash
export DEEPSEEK_API_KEY=sk-xxxxxxxx     # 必填
```
没有 Key？到 https://platform.deepseek.com/ 申请。Key 只用于 Agent 的 LLM 推理。

---

## 方式 A：本地命令行（最快，推荐演示）

```bash
# 1) 建虚拟环境并安装（需 Python 3.11+）
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 2) 跑测试（离线、~1 秒）
pytest                      # 20 个用例全绿

# 3) 跑工具级评估（离线、确定性）
USE_MOCK=true python eval/run_eval.py     # 12/12 通过

# 4) 生成一份简报（真实 LLM + 真实数据，失败自动降级 mock）
python -m mining_agent "给我生成一份关于 Pilbara 锂矿的今日简报"

#    离线演示版（强制 mock 数据源，仍走真实 LLM，100% 跑通）
USE_MOCK=true python -m mining_agent "给我生成一份关于 Pilbara 锂矿的今日简报"

#    写入文件
python -m mining_agent "Newmont 金矿今日简报" -o briefing.md
```

> 没有 Python 3.11？直接用下面的 Docker。

---

## 方式 B：Docker（零本地依赖）

```bash
export DEEPSEEK_API_KEY=sk-xxxxxxxx
docker compose up --build          # 起 FastAPI 服务，监听 :8000
```

另开一个终端：

```bash
# 健康检查
curl -s localhost:8000/health

# 生成简报（直接拿 Markdown）
curl -s -X POST localhost:8000/briefing.md \
     -H 'Content-Type: application/json' \
     -d '{"topic":"给我生成一份关于 Pilbara 锂矿的今日简报"}'

# 结构化 JSON（含 markdown / citations / used_mock 等字段）
curl -s -X POST localhost:8000/briefing \
     -H 'Content-Type: application/json' \
     -d '{"topic":"copper 今日行情简报"}' | python -m json.tool
```

交互式 API 文档：浏览器打开 http://localhost:8000/docs

---

## 方式 C：接入 Claude Desktop / Cursor（验证 MCP 真实性）

```bash
pip install -e .          # 注册 3 个 MCP server 的 console scripts
```

把 `mcp-config.json` 里的 `mcpServers` 合并进：
- Claude Desktop：`~/Library/Application Support/Claude/claude_desktop_config.json`
- Cursor：设置中的 MCP 配置

重启后，即可在对话里直接调用 `search` / `extract_resources` / `get_price` 等工具。
（若提示找不到命令，把 `command` 换成 `which mining-news-mcp` 输出的绝对路径。）

---

## 常见问题

| 现象 | 原因 / 解决 |
|------|------------|
| `❌ 未检测到 DEEPSEEK_API_KEY` | 设置 `export DEEPSEEK_API_KEY=...` 或 `cp .env.example .env` 后填入 |
| 新闻/价格显示 `[mock]` | 真实源不可达或被 `USE_MOCK=true` 强制；属预期降级行为，不影响演示 |
| `python: command not found` for MCP | 用 `pip install -e .` 注册 console scripts，或在配置里用绝对路径 |
| 想全程离线演示 | 加 `USE_MOCK=true`（仍需 LLM Key） |
