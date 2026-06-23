FROM python:3.11-slim

# pdfplumber / Pillow / pdfminer.six 均提供 manylinux wheel，无需系统编译依赖。
WORKDIR /app

COPY requirements.txt pyproject.toml ./
COPY src ./src
COPY examples ./examples
RUN pip install --no-cache-dir -e .

ENV PYTHONUNBUFFERED=1 \
    LOG_FORMAT=json

EXPOSE 8000

CMD ["uvicorn", "mining_agent.serve.api:app", "--host", "0.0.0.0", "--port", "8000"]
