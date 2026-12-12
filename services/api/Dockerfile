# Build context: the repo root (docker-compose.yml and scripts/deploy.py), so the playbook rules
# can be baked in. The root .dockerignore allows only the files copied here.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /srv

COPY services/api/pyproject.toml services/api/uv.lock ./
RUN uv sync --frozen --no-dev --no-group data --no-install-project

COPY services/api/app ./app
COPY services/api/alembic.ini ./
COPY services/api/migrations ./migrations
RUN uv sync --frozen --no-dev --no-group data

RUN useradd --create-home --uid 1000 redline \
    && mkdir -p /srv/storage /srv/auth \
    && chown redline:redline /srv/storage /srv/auth \
    && chmod 700 /srv/auth
COPY data/playbook/rules.json /srv/playbook/rules.json
ENV PLAYBOOK_RULES_PATH=/srv/playbook/rules.json
USER redline

EXPOSE 8000
# Apply migrations, then serve. The worker runs this image with another command and starts after the API.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
