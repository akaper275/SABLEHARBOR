"""MCP (Model Context Protocol) bridge over ``EnterpriseToolEnv``.

Provides a stdlib-framed JSON-RPC session handler (``MCPToolSession``), a stdio
MCP server CLI (``sable-mcp``), and an optional Streamable HTTP transport
(``sable-mcp serve --port ... --token-file ...``) with isolated multi-session
TTL management and replay export.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import secrets
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .tool_env import SUPPORTED_DOMAINS, TOOL_ENV_VERSION, EnterpriseToolEnv


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _load_token(token_file: Path) -> str:
    token = Path(token_file).read_text(encoding="utf-8").strip()
    if len(token) < 16:
        raise ValueError("token file must contain at least 16 characters")
    return token


def _validate_value_type(value: Any, schema: dict[str, Any], field: str) -> str | None:
    expected = schema.get("type")
    if expected == "string" and not isinstance(value, str):
        return f"Argument '{field}' must be a string"
    if expected == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
        return f"Argument '{field}' must be an integer"
    if expected == "number" and (isinstance(value, bool) or not isinstance(value, (int, float))):
        return f"Argument '{field}' must be a number"
    if expected == "boolean" and not isinstance(value, bool):
        return f"Argument '{field}' must be a boolean"
    if expected == "object" and not isinstance(value, dict):
        return f"Argument '{field}' must be an object"
    if expected == "array" and not isinstance(value, list):
        return f"Argument '{field}' must be an array"
    if "enum" in schema and value not in schema["enum"]:
        return f"Argument '{field}' must be one of {schema['enum']}"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            return f"Argument '{field}' must be >= {schema['minimum']}"
        if "maximum" in schema and value > schema["maximum"]:
            return f"Argument '{field}' must be <= {schema['maximum']}"
    return None


def _validate_tool_arguments(schema: dict[str, Any], arguments: dict[str, Any]) -> str | None:
    required = schema.get("required") or []
    properties = schema.get("properties") or {}
    for req in required:
        if req not in arguments:
            return f"Missing required argument '{req}'"
    if schema.get("additionalProperties") is False:
        unknown = sorted(set(arguments) - set(properties))
        if unknown:
            return f"Unexpected argument(s): {', '.join(unknown)}"
    for key, val in arguments.items():
        if key in properties:
            err = _validate_value_type(val, properties[key], key)
            if err is not None:
                return err
    return None


class MCPToolSession:
    """Protocol-level MCP tool dispatcher using stdlib JSON-RPC framing."""

    def __init__(self, env: EnterpriseToolEnv):
        self.env = env

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": t["function"]["name"],
                "description": t["function"]["description"],
                "inputSchema": t["function"]["parameters"],
            }
            for t in self.env.tool_schemas()
        ]

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        result = self.env.call_tool(name, arguments or {})
        out = result.get("output") or {}
        content: list[dict[str, Any]] = [
            {"type": "text", "text": json.dumps(result, sort_keys=True)}
        ]
        # Emit native MCP image content block when multimodal tools return base64 PNGs
        img_b64 = out.get("image_base64")
        if isinstance(img_b64, str) and img_b64:
            content.append(
                {
                    "type": "image",
                    "data": img_b64,
                    "mimeType": str(out.get("mime_type", "image/png")),
                }
            )
        return {
            "content": content,
            "isError": not bool(out.get("ok", True)),
            "structuredContent": result,
        }

    def handle_jsonrpc_raw(self, raw_text: str) -> dict[str, Any] | None:
        """Parse raw JSON text, returning JSON-RPC -32700 on parse errors."""
        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc.msg}"},
            }
        return self.handle_jsonrpc(payload)

    def handle_jsonrpc(self, request: Any) -> dict[str, Any] | None:
        if not isinstance(request, dict):
            return {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid Request: expected JSON object"},
            }
        if "id" not in request:
            return None
        req_id = request.get("id")
        method = request.get("method")
        if not isinstance(method, str) or not method:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32600, "message": "Invalid Request: missing method"},
            }
        params = request.get("params")
        if params is None:
            params = {}
        elif not isinstance(params, dict):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Invalid params: expected JSON object"},
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": "sable-harbor-mcp", "version": TOOL_ENV_VERSION},
                    "capabilities": {"tools": {}},
                },
            }
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": self.list_tools()}}
        if method == "tools/call":
            tool_name = params.get("name")
            if not isinstance(tool_name, str) or not tool_name:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {
                        "code": -32602,
                        "message": "Invalid params: 'name' must be a non-empty string",
                    },
                }
            arguments = params.get("arguments")
            if arguments is None:
                arguments = {}
            elif not isinstance(arguments, dict):
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {
                        "code": -32602,
                        "message": "Invalid params: 'arguments' must be a JSON object",
                    },
                }
            schema_map = {
                t["function"]["name"]: t["function"]["parameters"] for t in self.env.tool_schemas()
            }
            if tool_name in schema_map:
                err = _validate_tool_arguments(schema_map[tool_name], arguments)
                if err is not None:
                    return {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32602, "message": f"Invalid params: {err}"},
                    }
            res = self.call_tool(tool_name, arguments)
            return {"jsonrpc": "2.0", "id": req_id, "result": res}
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }


@dataclass
class _SessionEntry:
    session: MCPToolSession
    created_at: float
    last_access: float
    lock: threading.Lock


class MCPSessionRegistry:
    """Thread-safe isolated multi-session registry with TTL expiration."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 3600.0,
        max_sessions: int = 64,
        default_env_config: dict[str, Any] | None = None,
    ):
        self.ttl_seconds = float(ttl_seconds)
        self.max_sessions = int(max_sessions)
        self.default_env_config = dict(default_env_config or {})
        self._lock = threading.Lock()
        self._sessions: dict[str, _SessionEntry] = {}

    def _purge_expired_locked(self, now: float) -> int:
        expired = [
            sid
            for sid, entry in self._sessions.items()
            if (now - entry.last_access) > self.ttl_seconds
        ]
        for sid in expired:
            del self._sessions[sid]
        return len(expired)

    def purge_expired(self, *, now: float | None = None) -> int:
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            return self._purge_expired_locked(ts)

    def create(self, **overrides: Any) -> tuple[str, MCPToolSession]:
        cfg = {**self.default_env_config, **overrides}
        domain = cfg.pop("domain", "tpa_examination")
        env = EnterpriseToolEnv(domain=domain, **cfg)
        session = MCPToolSession(env)
        sid = secrets.token_urlsafe(24)
        now = time.monotonic()
        with self._lock:
            self._purge_expired_locked(now)
            if len(self._sessions) >= self.max_sessions:
                raise RuntimeError("max active MCP sessions reached")
            self._sessions[sid] = _SessionEntry(
                session=session,
                created_at=now,
                last_access=now,
                lock=threading.Lock(),
            )
        return sid, session

    def get_entry(self, session_id: str) -> _SessionEntry | None:
        now = time.monotonic()
        with self._lock:
            self._purge_expired_locked(now)
            entry = self._sessions.get(session_id)
            if entry is not None:
                entry.last_access = now
            return entry

    def get(self, session_id: str) -> MCPToolSession | None:
        entry = self.get_entry(session_id)
        return entry.session if entry is not None else None

    def delete(self, session_id: str) -> bool:
        with self._lock:
            return self._sessions.pop(session_id, None) is not None

    def export_replay(self, session_id: str) -> dict[str, Any] | None:
        entry = self.get_entry(session_id)
        if entry is None:
            return None
        with entry.lock:
            entry.session.env.verify_underlying_replay()
            return entry.session.env.export()

    def count(self) -> int:
        now = time.monotonic()
        with self._lock:
            self._purge_expired_locked(now)
            return len(self._sessions)


def create_mcp_http_app(
    token: str,
    *,
    session_ttl: float = 3600.0,
    max_sessions: int = 64,
    default_env_config: dict[str, Any] | None = None,
):
    """Build an optional FastAPI Streamable HTTP MCP app with isolated sessions."""
    from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
    from fastapi.responses import JSONResponse

    if len(token) < 16:
        raise ValueError("MCP HTTP bearer token must contain at least 16 characters")
    expected_hash = _token_hash(token)
    registry = MCPSessionRegistry(
        ttl_seconds=session_ttl,
        max_sessions=max_sessions,
        default_env_config=default_env_config,
    )
    app = FastAPI(title="SABLE HARBOR MCP Streamable HTTP", version=TOOL_ENV_VERSION)
    app.state.mcp_registry = registry

    def require_auth(authorization: str | None = Header(default=None)) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "bearer credential required")
        presented = authorization[7:]
        if not hmac.compare_digest(_token_hash(presented), expected_hash):
            raise HTTPException(403, "invalid bearer credential")
        return presented

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "transport": "streamable-http",
            "version": TOOL_ENV_VERSION,
            "active_sessions": registry.count(),
        }

    async def mcp_post(request: Request):
        raw_bytes = await request.body()
        raw_text = raw_bytes.decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            return JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": f"Parse error: {exc.msg}"},
                },
                status_code=200,
            )

        sid = request.headers.get("mcp-session-id")
        entry = registry.get_entry(sid) if sid else None
        if sid and entry is None:
            raise HTTPException(404, "unknown or expired MCP session")
        if entry is None:
            try:
                sid, _ = registry.create()
            except RuntimeError as exc:
                raise HTTPException(429, str(exc)) from exc
            entry = registry.get_entry(sid)
            assert entry is not None

        with entry.lock:
            rpc_response = entry.session.handle_jsonrpc(parsed)
        assert sid is not None
        headers = {"Mcp-Session-Id": sid}
        if rpc_response is None:
            return Response(status_code=204, headers=headers)
        return JSONResponse(rpc_response, headers=headers)

    mcp_post.__annotations__ = {"request": Request}
    app.post("/mcp", dependencies=[Depends(require_auth)])(mcp_post)

    @app.delete("/mcp", dependencies=[Depends(require_auth)])
    def mcp_delete(mcp_session_id: str | None = Header(default=None)):
        if not mcp_session_id or not registry.delete(mcp_session_id):
            raise HTTPException(404, "unknown or expired MCP session")
        return {"deleted": True, "session_id": mcp_session_id}

    @app.get("/mcp/sessions/{session_id}/replay", dependencies=[Depends(require_auth)])
    def mcp_replay(session_id: str):
        exported = registry.export_replay(session_id)
        if exported is None:
            raise HTTPException(404, "unknown or expired MCP session")
        return exported

    return app


def _serve_http(args: argparse.Namespace) -> None:
    import uvicorn

    token = _load_token(Path(args.token_file))
    default_cfg: dict[str, Any] = {
        "domain": args.domain,
        "suite_name": args.suite,
        "variant": args.variant,
        "seed": args.seed,
        "periods": args.periods,
        "procedural": args.procedural,
    }
    if args.domain == "sociotechnical":
        if args.lens is not None:
            default_cfg["lens"] = args.lens
        if args.regime is not None:
            default_cfg["regime"] = args.regime
        default_cfg["observer_id"] = args.observer_id
        default_cfg["multimodal_artifacts"] = bool(args.multimodal_artifacts)
        default_cfg["adversarial_injections"] = bool(args.adversarial_injections)
    app = create_mcp_http_app(
        token,
        session_ttl=args.session_ttl,
        max_sessions=args.max_sessions,
        default_env_config=default_cfg,
    )
    uvicorn.run(app, host=args.host, port=args.port)


def main(argv: list[str] | None = None) -> None:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "serve":
        parser = argparse.ArgumentParser(description="SABLE HARBOR MCP Streamable HTTP server")
        parser.add_argument("--host", default="127.0.0.1")
        parser.add_argument("--port", type=int, default=8765)
        parser.add_argument("--token-file", required=True)
        parser.add_argument("--session-ttl", type=float, default=3600.0)
        parser.add_argument("--max-sessions", type=int, default=64)
        parser.add_argument("--domain", choices=SUPPORTED_DOMAINS, default="tpa_examination")
        parser.add_argument("--suite", default="processing_integrity")
        parser.add_argument("--variant", choices=("CLEAN", "MESSY"), default="MESSY")
        parser.add_argument("--seed", type=int, default=5000)
        parser.add_argument("--periods", type=int, default=3)
        parser.add_argument("--procedural", action="store_true")
        parser.add_argument("--lens", default=None)
        parser.add_argument("--regime", default=None)
        parser.add_argument("--observer-id", default="P015")
        parser.add_argument("--multimodal-artifacts", action="store_true")
        parser.add_argument("--adversarial-injections", action="store_true")
        _serve_http(parser.parse_args(raw_argv[1:]))
        return

    parser = argparse.ArgumentParser(description="SABLE HARBOR MCP stdio server")
    parser.add_argument("--domain", choices=SUPPORTED_DOMAINS, default="tpa_examination")
    parser.add_argument("--suite", default="processing_integrity")
    parser.add_argument("--variant", choices=("CLEAN", "MESSY"), default="MESSY")
    parser.add_argument("--seed", type=int, default=5000)
    parser.add_argument("--periods", type=int, default=3)
    parser.add_argument("--procedural", action="store_true")
    parser.add_argument("--lens", default=None)
    parser.add_argument("--regime", default=None)
    parser.add_argument("--observer-id", default="P015")
    parser.add_argument("--multimodal-artifacts", action="store_true")
    parser.add_argument("--adversarial-injections", action="store_true")
    args = parser.parse_args(raw_argv)

    env_kwargs: dict[str, Any] = {
        "suite_name": args.suite,
        "variant": args.variant,
        "seed": args.seed,
        "periods": args.periods,
        "procedural": args.procedural,
    }
    if args.domain == "sociotechnical":
        if args.lens is not None:
            env_kwargs["lens"] = args.lens
        if args.regime is not None:
            env_kwargs["regime"] = args.regime
        env_kwargs["observer_id"] = args.observer_id
        env_kwargs["multimodal_artifacts"] = bool(args.multimodal_artifacts)
        env_kwargs["adversarial_injections"] = bool(args.adversarial_injections)
    env = EnterpriseToolEnv(domain=args.domain, **env_kwargs)
    session = MCPToolSession(env)
    for line in sys.stdin:
        text = line.strip()
        if not text:
            continue
        response = session.handle_jsonrpc_raw(text)
        if response is None:
            continue
        sys.stdout.write(json.dumps(response, sort_keys=True) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
