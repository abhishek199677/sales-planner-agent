"""MCP-shaped server.

Exposes only approved, read-only tools over a JSON-RPC surface compatible with the MCP
``tools/list`` and ``tools/call`` methods. The model never receives credentials, raw
table access, or an unrestricted SQL channel; swapping this class for the official
``mcp`` SDK changes the transport, not the permission model.
"""

from __future__ import annotations

import json
from typing import Any

from planner.catalog import AccessDenied, CatalogError
from planner.identity import Identity
from planner.policy import PolicyDenied
from planner.tools import (
    TOOLS,
    InvalidArguments,
    OriginNotFound,
    ToolExecutor,
    UnknownTool,
)

PROTOCOL_VERSION = "2025-06-18"


class MCPError(Exception):
    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.data = data


class MCPServer:
    def __init__(self, executor: ToolExecutor):
        self.executor = executor

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "inputSchema": spec.input_schema(),
                "annotations": {
                    "readOnlyHint": True,
                    "destructiveHint": False,
                    "idempotentHint": True,
                    "openWorldHint": False,
                },
            }
            for spec in TOOLS.values()
        ]

    def call_tool(self, name: str, arguments: dict[str, Any], identity: Identity) -> dict[str, Any]:
        try:
            result = self.executor.execute(name, identity, arguments)
        except UnknownTool as exc:
            raise MCPError(-32601, f"unknown tool: {exc}") from exc
        except InvalidArguments as exc:
            raise MCPError(-32602, str(exc)) from exc
        except OriginNotFound as exc:
            raise MCPError(-32602, str(exc)) from exc
        except PolicyDenied as exc:
            raise MCPError(-32001, exc.decision.reason, exc.decision.as_dict()) from exc
        except (AccessDenied, CatalogError) as exc:
            raise MCPError(-32002, str(exc)) from exc
        return {"content": [{"type": "text", "text": json.dumps(result.data)}], "isError": False}

    def dispatch(self, request: dict[str, Any], identity: Identity) -> dict[str, Any]:
        request_id = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}

        try:
            if method == "initialize":
                result = {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "sales-planner", "version": "0.1.0"},
                }
            elif method == "tools/list":
                result = {"tools": self.list_tools()}
            elif method == "tools/call":
                result = self.call_tool(
                    params.get("name", ""), params.get("arguments") or {}, identity
                )
            elif method == "ping":
                result = {}
            else:
                raise MCPError(-32601, f"method not found: {method}")
        except MCPError as exc:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": exc.code, "message": exc.message, "data": exc.data},
            }

        return {"jsonrpc": "2.0", "id": request_id, "result": result}
