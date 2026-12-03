FROM ghcr.io/astral-sh/uv:0.13.12@sha256:9a080616fc96583cc7014041433121eec66b0e00d255a25b4d9ba81397716fbb AS uv
FROM python:3.15.2-slim-bookworm@sha256:498829c717b1e59fc42f0e7865eafe4e04ca0f70a3769d4ae70ba218df54507c
COPY --from=uv /uv /usr/local/bin/uv
ENV RUFF_CACHE_DIR=/tmp/ruff-cache UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH" PYTHONPATH=/app/src
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project
COPY src ./src
COPY scripts ./scripts
COPY migrations ./migrations
COPY tests ./tests
RUN useradd --create-home app
USER app
CMD ["python", "scripts/environment_smoke.py", "--help"]
