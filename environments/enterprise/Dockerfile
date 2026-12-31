# syntax=docker/dockerfile:1.7
# SABLE HARBOR enterprise RLVR environment runtime (hardened, non-root, read-only rootfs compatible).
# Base image is pinned to an immutable registry digest (overridable via --build-arg PYTHON_BASE_IMAGE=...).

ARG PYTHON_BASE_IMAGE=python:3.12.9-slim-bookworm@sha256:48a11b7ba705fd53bf15248d1f94d36c39549903c5d59edcfa2f3f84126e7b44

FROM ${PYTHON_BASE_IMAGE} AS builder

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
    && pip install ".[gym,server,marl,postgres]"

FROM ${PYTHON_BASE_IMAGE} AS runtime

LABEL org.opencontainers.image.title="sable-harbor-env" \
      org.opencontainers.image.description="Deterministic enterprise RLVR & agent evaluation runtime" \
      org.opencontainers.image.source="https://github.com/akaper275/SABLEHARBOR" \
      org.opencontainers.image.licenses="Apache-2.0"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    SABLE_STATE_DIR=/var/lib/sable-harbor \
    SABLE_HOST=0.0.0.0 \
    SABLE_PORT=8790 \
    SABLE_MAX_EPISODES=5000 \
    SABLE_BACKEND=auto \
    SABLE_ENABLE_METRICS=true \
    SABLE_AUDIT_LOG=true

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
# or SABLE_MANAGER_TOKEN (>=32 chars), resolves PostgreSQL or SQLite persistence,
# and enables Prometheus /metrics + structured JSON audit logging by default.
CMD ["python", "-m", "sable_harbor_env.container_entry"]
