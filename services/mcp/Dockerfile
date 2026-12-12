FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    MCP_HOST=0.0.0.0

WORKDIR /srv

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY redline_mcp ./redline_mcp

RUN useradd --create-home --uid 1000 redline
USER redline

EXPOSE 8001
CMD ["python", "-m", "redline_mcp.server"]
