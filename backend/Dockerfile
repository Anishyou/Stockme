FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY alembic.ini ./
COPY migrations ./migrations
COPY stockme ./stockme

RUN useradd --system --no-create-home stockme
USER stockme

EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --start-period=20s --retries=10 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2)"]

# "exec" lets uvicorn receive the stop signal and shut down cleanly. It does not wait
# long for open requests, since a collection takes minutes and Docker kills after ten seconds.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn stockme.main:app --host 0.0.0.0 --port 8000 --timeout-graceful-shutdown 2"]
