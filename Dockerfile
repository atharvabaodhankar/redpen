FROM python:3.13-slim

RUN pip install --no-cache-dir "uv>=0.11,<0.12"
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev

# Cloud Run sets PORT.
CMD ["sh", "-c", "exec /app/.venv/bin/uvicorn redpen.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
