# Build only the locked CLI and its runtime packages.
FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.11.11 /uv /usr/local/bin/uv
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends build-essential ca-certificates
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY bootstrap/ bootstrap/
COPY config/ config/
COPY core/ core/
COPY infrastructure/ infrastructure/
COPY integrations/ integrations/
COPY surfaces/ surfaces/
COPY tools/ tools/
RUN uv sync --locked --no-dev --extra postgresql --no-editable --no-python-downloads

FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends bash ca-certificates curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 opensre \
    && useradd --uid 1000 --gid 1000 --create-home --shell /usr/sbin/nologin opensre \
    && install -d -m 0700 -o opensre -g opensre /workspace /workspace/scratch /home/opensre/.opensre-custom
COPY --from=builder /app/.venv /app/.venv
COPY LICENSE ./
COPY deployment/smoke.py deployment/smoke.py
ENV HOME=/home/opensre PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
USER opensre
RUN --network=none opensre investigate --help && python -m deployment.smoke
WORKDIR /workspace
ENTRYPOINT ["opensre"]
CMD ["--help"]
