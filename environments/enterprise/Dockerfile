# syntax=docker/dockerfile:1.7
# SABLE HARBOR enterprise RLVR environment runtime (hardened, non-root, read-only rootfs compatible).
# Note: In CI/release pipelines, pin base images by immutable registry digest (@sha256:...).

FROM python:3.12.9-slim-bookworm AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY pyproject.toml README.md LICENSE ./
COPY src ./src

RUN pip install --upgrade "pip>=25.0,<26" \
    && pip install ".[gym,server,marl]"

FROM python:3.12.9-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    SABLE_STATE_DIR=/var/lib/sable-harbor \
    SABLE_HOST=0.0.0.0 \
    SABLE_PORT=8790 \
    SABLE_MAX_EPISODES=5000

RUN groupadd --gid 10001 --system sable \
    && useradd --uid 10001 --gid 10001 --system --no-create-home --shell /usr/sbin/nologin sable \
    && mkdir -p /var/lib/sable-harbor /tmp \
    && chown 10001:10001 /var/lib/sable-harbor \
    && chmod 0700 /var/lib/sable-harbor

COPY --from=builder /opt/venv /opt/venv

USER 10001:10001
WORKDIR /app

EXPOSE 8790

VOLUME ["/var/lib/sable-harbor"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; p = os.environ.get('SABLE_PORT', '8790'); urllib.request.urlopen(f'http://127.0.0.1:{p}/health', timeout=3).read()"]

# Reads manager token from SABLE_MANAGER_TOKEN_FILE (preferred Docker/K8s secret mount)
# or SABLE_MANAGER_TOKEN environment variable. Never ships a default credential.
CMD ["python", "-c", "import os, pathlib, sys, uvicorn; from sable_harbor_env.server import create_app; tf = os.environ.get('SABLE_MANAGER_TOKEN_FILE'); tok = pathlib.Path(tf).read_text(encoding='utf-8').strip() if tf else os.environ.get('SABLE_MANAGER_TOKEN', '').strip(); sys.exit('SABLE_MANAGER_TOKEN or SABLE_MANAGER_TOKEN_FILE must be set (>=32 chars)') if len(tok) < 32 else None; app = create_app(pathlib.Path(os.environ.get('SABLE_STATE_DIR', '/var/lib/sable-harbor')), tok, max_episodes=int(os.environ.get('SABLE_MAX_EPISODES', '5000'))); uvicorn.run(app, host=os.environ.get('SABLE_HOST', '0.0.0.0'), port=int(os.environ.get('SABLE_PORT', '8790')), proxy_headers=True)"]
