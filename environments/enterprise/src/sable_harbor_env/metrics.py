"""Opt-in Prometheus /metrics exposition and structured JSON logging helpers.

Pure stdlib implementation requiring no external ``prometheus_client`` package.
Tracks episode throughput, step latency histograms, replay-verification failures,
wrong-role attempts, and invalid tool-call rates.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import UTC, datetime
from typing import Any

DEFAULT_LATENCY_BUCKETS: tuple[float, ...] = (
    0.0005,
    0.001,
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
)

PROMETHEUS_CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


class MetricsRegistry:
    """Thread-safe Prometheus-compatible metrics collector."""

    def __init__(self, *, buckets: tuple[float, ...] = DEFAULT_LATENCY_BUCKETS):
        self._lock = threading.Lock()
        self._buckets = tuple(sorted(float(b) for b in buckets))
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._episodes_created: dict[str, int] = {}
            self._steps: dict[str, int] = {}
            self._replay_failures: dict[str, int] = {}
            self._wrong_role_attempts: dict[str, int] = {}
            self._tool_calls: dict[str, int] = {}
            self._invalid_tool_calls: dict[str, int] = {}
            self._latency_counts: dict[str, int] = {}
            self._latency_sums: dict[str, float] = {}
            self._latency_buckets: dict[str, list[int]] = {}

    def record_episode_created(self, domain: str = "default") -> None:
        with self._lock:
            self._episodes_created[domain] = self._episodes_created.get(domain, 0) + 1

    def record_step(self, domain: str = "default", *, latency_seconds: float = 0.0) -> None:
        lat = max(0.0, float(latency_seconds))
        with self._lock:
            self._steps[domain] = self._steps.get(domain, 0) + 1
            self._latency_counts[domain] = self._latency_counts.get(domain, 0) + 1
            self._latency_sums[domain] = self._latency_sums.get(domain, 0.0) + lat
            hist = self._latency_buckets.setdefault(domain, [0] * len(self._buckets))
            for idx, bound in enumerate(self._buckets):
                if lat <= bound:
                    hist[idx] += 1

    def record_replay_failure(self, domain: str = "default") -> None:
        with self._lock:
            self._replay_failures[domain] = self._replay_failures.get(domain, 0) + 1

    def record_wrong_role_attempt(self, domain: str = "default") -> None:
        with self._lock:
            self._wrong_role_attempts[domain] = self._wrong_role_attempts.get(domain, 0) + 1

    def record_tool_call(self, domain: str = "default", *, valid: bool = True) -> None:
        with self._lock:
            self._tool_calls[domain] = self._tool_calls.get(domain, 0) + 1
            if not valid:
                self._invalid_tool_calls[domain] = self._invalid_tool_calls.get(domain, 0) + 1

    def invalid_tool_call_rate(self, domain: str | None = None) -> float:
        with self._lock:
            if domain is not None:
                total = self._tool_calls.get(domain, 0)
                invalid = self._invalid_tool_calls.get(domain, 0)
            else:
                total = sum(self._tool_calls.values())
                invalid = sum(self._invalid_tool_calls.values())
            return (invalid / total) if total > 0 else 0.0

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            total_calls = sum(self._tool_calls.values())
            total_invalid = sum(self._invalid_tool_calls.values())
            return {
                "episodes_created": dict(self._episodes_created),
                "steps": dict(self._steps),
                "replay_failures": dict(self._replay_failures),
                "wrong_role_attempts": dict(self._wrong_role_attempts),
                "tool_calls": dict(self._tool_calls),
                "invalid_tool_calls": dict(self._invalid_tool_calls),
                "invalid_tool_call_rate": (total_invalid / total_calls) if total_calls > 0 else 0.0,
                "step_latency_count": dict(self._latency_counts),
                "step_latency_sum_seconds": {
                    k: round(v, 8) for k, v in self._latency_sums.items()
                },
            }

    def render_prometheus(self) -> str:
        """Render all metrics in Prometheus text exposition format 0.0.4."""
        lines: list[str] = []

        def emit_counter(name: str, help_text: str, data: dict[str, int]) -> None:
            lines.append(f"# HELP {name} {help_text}")
            lines.append(f"# TYPE {name} counter")
            for domain, val in sorted(data.items()):
                lines.append(f'{name}{{domain="{_escape_label(domain)}"}} {val}')

        with self._lock:
            emit_counter(
                "sable_episodes_created_total",
                "Total episodes created.",
                self._episodes_created,
            )
            emit_counter(
                "sable_steps_total",
                "Total environment steps executed.",
                self._steps,
            )
            emit_counter(
                "sable_replay_failures_total",
                "Total replay verification failures.",
                self._replay_failures,
            )
            emit_counter(
                "sable_wrong_role_attempts_total",
                "Total unauthorized or wrong-role action attempts.",
                self._wrong_role_attempts,
            )
            emit_counter(
                "sable_tool_calls_total",
                "Total tool calls processed.",
                self._tool_calls,
            )
            emit_counter(
                "sable_invalid_tool_calls_total",
                "Total invalid tool calls rejected.",
                self._invalid_tool_calls,
            )

            lines.append(
                "# HELP sable_invalid_tool_call_rate "
                "Ratio of invalid tool calls to total tool calls."
            )
            lines.append("# TYPE sable_invalid_tool_call_rate gauge")
            for domain in sorted(self._tool_calls):
                total = self._tool_calls[domain]
                rate = (self._invalid_tool_calls.get(domain, 0) / total) if total > 0 else 0.0
                lines.append(
                    f'sable_invalid_tool_call_rate{{domain="{_escape_label(domain)}"}} {rate:.8f}'
                )

            lines.append(
                "# HELP sable_step_latency_seconds Step execution latency in seconds."
            )
            lines.append("# TYPE sable_step_latency_seconds histogram")
            for domain in sorted(self._latency_counts):
                d_label = _escape_label(domain)
                hist = self._latency_buckets[domain]
                for bound, count in zip(self._buckets, hist, strict=True):
                    lines.append(
                        f'sable_step_latency_seconds_bucket{{domain="{d_label}",'
                        f'le="{bound}"}} {count}'
                    )
                total_count = self._latency_counts[domain]
                lines.append(
                    f'sable_step_latency_seconds_bucket{{domain="{d_label}",'
                    f'le="+Inf"}} {total_count}'
                )
                lines.append(
                    f'sable_step_latency_seconds_sum{{domain="{d_label}"}} '
                    f"{self._latency_sums[domain]:.8f}"
                )
                lines.append(
                    f'sable_step_latency_seconds_count{{domain="{d_label}"}} {total_count}'
                )

        return "\n".join(lines) + "\n"


def install_metrics_endpoint(
    app: Any,
    registry: MetricsRegistry,
    *,
    path: str = "/metrics",
    dependencies: list[Any] | None = None,
) -> None:
    """Mount a Prometheus ``/metrics`` endpoint on a FastAPI app."""
    from fastapi.responses import PlainTextResponse

    @app.get(path, dependencies=dependencies or [])
    def prometheus_metrics():
        return PlainTextResponse(
            registry.render_prometheus(),
            media_type=PROMETHEUS_CONTENT_TYPE,
        )


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line canonical JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra_fields = getattr(record, "sable_fields", None)
        if isinstance(extra_fields, dict):
            payload.update(extra_fields)
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, sort_keys=True)


def configure_json_logging(
    *,
    level: int = logging.INFO,
    logger_name: str = "sable_harbor_env",
    stream: Any = None,
) -> logging.Logger:
    """Configure and return a logger emitting single-line structured JSON."""
    logger = logging.getLogger(logger_name)
    logger.setLevel(level)
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonLogFormatter())
    logger.handlers = [handler]
    logger.propagate = False
    return logger


def log_event(
    logger: logging.Logger,
    event: str,
    *,
    level: int = logging.INFO,
    **fields: Any,
) -> None:
    """Emit a structured JSON log event."""
    logger.log(level, event, extra={"sable_fields": {"event": event, **fields}})
