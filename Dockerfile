FROM python:3.13-slim

# Node (from PyPI, no apt needed) and ESLint for linting JavaScript in reviewed repos.
RUN pip install --no-cache-dir "nodejs-wheel>=22,<23" \
    && npm install -g --prefix /usr/local eslint@9 && npm cache clean --force
RUN pip install --no-cache-dir "uv>=0.11,<0.12"
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev

RUN useradd --uid 10001 --create-home app
USER app

# One image, two services: REDPEN_APP=redpen.sandbox.server:app runs the proof sandbox.
ENV REDPEN_APP=redpen.main:app
# Cloud Run sets PORT.
CMD ["sh", "-c", "exec uvicorn \"$REDPEN_APP\" --host 0.0.0.0 --port ${PORT:-8080}"]
