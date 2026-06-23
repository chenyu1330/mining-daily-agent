.PHONY: install test eval run api docker demo clean

install:        ## 安装依赖（含可编辑安装，注册 console scripts）
	pip install -e ".[dev]"

test:           ## 运行单元测试（离线）
	pytest

eval:           ## 运行工具级评估（离线、确定性）
	USE_MOCK=true python eval/run_eval.py

run:            ## 生成一份简报（需 DEEPSEEK_API_KEY）。用法: make run TOPIC="..."
	python -m mining_agent "$(or $(TOPIC),给我生成一份关于 Pilbara 锂矿的今日简报)"

demo:           ## 离线演示：强制 mock 数据源 + 真实 LLM
	USE_MOCK=true python -m mining_agent "给我生成一份关于 Pilbara 锂矿的今日简报"

api:            ## 启动 FastAPI 服务
	uvicorn mining_agent.serve.api:app --reload --port 8000

docker:         ## 用 docker-compose 起 API 服务
	docker compose up --build

clean:
	rm -rf .pytest_cache **/__pycache__ src/*.egg-info build dist
