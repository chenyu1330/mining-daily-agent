FROM python:3.11-slim

# pdfplumber 依赖一些系统库（图像/字体），保险起见装上
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libjpeg-dev zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir -e .

ENV PYTHONUNBUFFERED=1 \
    LOG_FORMAT=json

EXPOSE 8000

CMD ["uvicorn", "mining_agent.serve.api:app", "--host", "0.0.0.0", "--port", "8000"]
