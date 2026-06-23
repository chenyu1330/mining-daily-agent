# 矿权日报 Agent（MCP Mining Daily Agent）

> 基于 **MCP（Model Context Protocol）** 协议的多工具矿业情报 Agent：输入一句话主题，
> Agent 用**真实 DeepSeek** 做任务规划，跨 **3 个 MCP server** 调用 5 个工具，自动产出一份含
> **新闻摘要 + 储量数据 + 价格走势 + 风险提示 + 引用溯源** 的 Markdown 简报。

面试题 #2 的实现。强调工程规范：可运行、可测试、可扩展，全链路日志、容错降级、Pydantic schema、类型注解、引用溯源与 abstain。

---

## ✨ 亮点一览

- **真 MCP 协议**：3 个独立 MCP server（stdio 传输），用官方 `mcp` SDK 实现；附 `mcp-config.json`，可直接接入 Claude Desktop / Cursor 验证。
- **真 Agent 编排**：手写 ReAct 风格 agentic loop，真实 DeepSeek（`deepseek-chat`，OpenAI 兼容 function calling）负责规划与多工具调用，全程结构化日志。
- **真实数据 + mock 兜底**：新闻 RSS、PDF 储量解析、价格行情优先真实采集；任一源不可达时**按源自动降级**到内置仿真数据，Demo 必然跑通。
- **引用溯源 + abstain**：每个工具返回都带 `source_type` 与 `sources`；Agent 对 mock / 低置信数据主动标注「待人工核实」，简报末尾自动汇总引用来源。
- **工程化**：Pydantic v2 全 schema、类型注解、structlog 日志、异常容错、单元测试（20 例）+ 工具级评估（recall 100%）、FastAPI 接口、Docker 一键启动。

---

## 🏗️ 架构

```
                      用户主题: "给我生成一份关于 Pilbara 锂矿的今日简报"
                                        │
                                        ▼
                 ┌──────────────────────────────────────────────┐
                 │   Agent 编排器 (orchestrator.py)               │
                 │   真实 DeepSeek (deepseek-chat)                 │
                 │   ReAct loop: 规划 → 调用工具 → 收敛 → 出简报    │
                 └───────────────┬──────────────────────────────┘
                                 │ OpenAI 兼容 function calling (tool_calls)
                                 ▼
                 ┌──────────────────────────────────────────────┐
                 │   MCPToolHub (mcp_client.py) —— 工具总线        │
                 │   以子进程拉起 3 个 MCP server (stdio/JSON-RPC) │
                 └───────┬───────────────┬──────────────┬────────┘
                         │               │              │
              ┌──────────▼───┐  ┌────────▼───────┐  ┌───▼──────────────┐
              │ mining-news  │  │ mineral-pdf    │  │ lme-price        │
              │ -mcp         │  │ -mcp           │  │ -mcp             │
              │ search       │  │ extract_       │  │ get_price        │
              │ fetch_article│  │   resources    │  │ get_trend        │
              └──────┬───────┘  └───────┬────────┘  └────────┬─────────┘
                     │ RSS+爬取         │ pdfplumber          │ 行情(仿真兜底)
                     ▼                  ▼                     ▼
              真实源 → 失败则 mock   真实源 → 失败则 mock   合成器 (确定性)
                                 │
                                 ▼
                 ┌──────────────────────────────────────────────┐
                 │  report.py: 聚合引用 + 数据声明 + 脚注           │
                 │  → BriefingResult(markdown, citations, ...)     │
                 └──────────────────────────────────────────────┘
                         │                          │
                   CLI (python -m mining_agent)   FastAPI (/briefing)
```

---

## 📂 目录结构

```
mining-daily-agent/
├── README.md / RUN.md / requirements.txt / .env.example
├── pyproject.toml              # 打包 + console scripts + pytest 配置
├── Dockerfile / docker-compose.yml
├── mcp-config.json             # 接入 Claude Desktop / Cursor
├── Makefile                    # make test / eval / demo / api / docker
├── src/mining_agent/
│   ├── core/                   # 配置 / 日志 / Pydantic schema / 矿种归一
│   │   ├── config.py  logging.py  schemas.py  commodities.py
│   ├── servers/                # ★ 3 个 MCP server
│   │   ├── mining_news_server.py     # search, fetch_article
│   │   ├── mineral_pdf_server.py     # extract_resources (NI 43-101)
│   │   └── lme_price_server.py       # get_price, get_trend
│   ├── agent/                  # ★ Agent client
│   │   ├── mcp_client.py       # 连接/发现/调用 MCP 工具
│   │   ├── orchestrator.py     # ReAct loop + 真实 DeepSeek
│   │   ├── prompts.py          # 系统提示词（含 abstain 规则）
│   │   └── report.py           # 引用聚合 + 简报组装
│   ├── serve/api.py            # FastAPI: /briefing, /briefing.md, /health
│   ├── cli.py / __main__.py    # python -m mining_agent "<主题>"
├── eval/                       # 工具级评估（离线、确定性）
│   ├── ground_truth.json  run_eval.py
├── tests/                      # 20 个单元测试
└── examples/sample_briefing_pilbara.md   # 示例输出
```

---

## 🔧 工具清单（MCP tools）

| MCP server | 工具 | 说明 |
|---|---|---|
| `mining-news-mcp` | `search(query, days)` | 近 N 天矿业新闻（mining.com RSS） |
| | `fetch_article(url)` | 抓取单篇正文 |
| `mineral-pdf-mcp` | `extract_resources(pdf_url)` | NI 43-101 PDF 抽取 Indicated/Inferred 储量（pdfplumber） |
| `lme-price-mcp` | `get_price(commodity, date)` | 指定日期收盘价 |
| | `get_trend(commodity, days)` | 近 N 日走势 + 涨跌幅 |

---

## 📊 真实数据 vs mock fallback

| 数据源 | 真实采集 | mock 兜底触发条件 |
|---|---|---|
| 新闻 | ✅ mining.com RSS + HTTP 正文抽取（中文 topic 自动补英文检索词） | 网络失败 / RSS 空 / 关键词无命中 / `USE_MOCK=true` |
| 储量 | ✅ pdfplumber 真解析：支持真实 PDF 链接或本地文件；仓库内置可解析的示例 NI 43-101（`examples/sample_ni43101_pilgangoora.pdf`） | 非 http/非本地文件 / 解析不出表 / `USE_MOCK=true` |
| 价格 | ✅ 铜/金/铁矿走 **Yahoo Finance** 公开行情（HG=F / GC=F / TIO=F，免费无 key）；亦可配 `PRICE_API_URL` | 锂/锌/镍无免费现货源、Yahoo 抓取失败 → 确定性仿真生成器 |
| LLM 推理 | ✅ **始终真实** DeepSeek（`deepseek-chat`） | 无降级——按要求必须真实 LLM |

> 设计原则：**真实优先、失败降级、来源透明**。所有 mock 数据都带 `[mock]` 标记，并在简报中显式声明，Agent 会主动建议人工复核。

---

## 🚀 快速开始

详见 [RUN.md](RUN.md)。最短路径：

```bash
export DEEPSEEK_API_KEY=sk-...
pip install -e ".[dev]"
python -m mining_agent "给我生成一份关于 Pilbara 锂矿的今日简报"
```

离线演示：`USE_MOCK=true python -m mining_agent "..."`（仍走真实 LLM）。

---

## ✅ 测试与评估

```bash
pytest                                  # 20 个单元测试（离线）
USE_MOCK=true python eval/run_eval.py   # 工具级评估：矿种归一/价格确定性/储量完整性/新闻召回
```

均已在 Python 3.11 容器中验证通过（20/20 测试、12/12 评估）。

---

## 🧱 工程实践

- **类型与契约**：全模块类型注解 + Pydantic v2 schema，工具 I/O 有明确契约。
- **日志**：structlog 结构化日志，统一写 stderr（避免污染 MCP stdout 协议流），支持 console/json。
- **容错**：每个真实采集都包在 try/except 中并降级；工具调用异常也会回传给模型而非中断。
- **可扩展**：新增一个数据源 = 新增一个 MCP server 模块 + 在 `SERVER_MODULES` 注册，Agent 自动发现其工具。
- **可复现**：价格/储量 mock 为确定性生成，评估结果稳定。
