"""FastAPI service exposing the agent, the approved tool surface and the MCP endpoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import BaseModel, Field

from planner.agent import Agent
from planner.catalog import AccessDenied, CatalogError
from planner.db import build_database
from planner.identity import TokenError, default_directory
from planner.llm import default_llm
from planner.mcp_server import MCPServer
from planner.policy import AuditLog, PolicyDenied, PolicyEngine
from planner.registry import build_catalog
from planner.tools import (
    InvalidArguments,
    OriginNotFound,
    ToolExecutor,
    UnknownTool,
)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)


class TokenRequest(BaseModel):
    user_id: str


class Container:
    def __init__(self, llm: Any = None):
        self.conn = build_database()
        self.directory = default_directory()
        self.policy = PolicyEngine()
        self.audit = AuditLog()
        self.catalog = build_catalog(self.conn)
        self.executor = ToolExecutor(self.catalog, self.policy, self.audit)
        self.mcp = MCPServer(self.executor)
        self.agent = Agent(llm or default_llm(), self.executor, self.audit)


def create_app(container: Container | None = None) -> FastAPI:
    state = container or Container()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield

    app = FastAPI(
        title="Sales Planner Agent",
        version="0.1.0",
        description="Read-only inventory agent with a deterministic, audited backend.",
        lifespan=lifespan,
    )
    app.state.container = state

    def current_identity(authorization: str | None = Header(default=None)):
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
        try:
            return state.directory.verify(authorization.split(" ", 1)[1].strip())
        except TokenError as exc:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/token")
    def issue_token(body: TokenRequest) -> dict[str, str]:
        try:
            return {"token": state.directory.issue(body.user_id)}
        except TokenError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc

    @app.post("/agent/ask")
    def ask(body: AskRequest, identity=Depends(current_identity)) -> dict[str, Any]:
        try:
            return state.agent.ask(identity, body.question).as_dict()
        except PolicyDenied as exc:
            raise _policy_error(exc) from exc

    @app.post("/tools/{name}")
    def call_tool(
        name: str, arguments: dict[str, Any], identity=Depends(current_identity)
    ) -> dict[str, Any]:
        try:
            result = state.executor.execute(name, identity, arguments)
        except UnknownTool as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
        except InvalidArguments as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
        except OriginNotFound as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
        except PolicyDenied as exc:
            raise _policy_error(exc) from exc
        except (AccessDenied, CatalogError) as exc:
            raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
        return {"tool": result.tool, "allowed": True, "data": result.data}

    @app.post("/mcp")
    def mcp(request: dict[str, Any], identity=Depends(current_identity)) -> dict[str, Any]:
        return state.mcp.dispatch(request, identity)

    @app.get("/audit")
    def audit(identity=Depends(current_identity)) -> dict[str, Any]:
        entries = state.audit.entries
        if not identity.has_role("admin"):
            entries = [entry for entry in entries if entry["principal"] == identity.user_id]
        return {
            "count": len(entries),
            "allowed": sum(1 for entry in entries if entry["allowed"]),
            "rejected": sum(1 for entry in entries if not entry["allowed"]),
            "entries": entries,
        }

    @app.get("/catalog/surface")
    def surface(identity=Depends(current_identity)) -> dict[str, Any]:
        return {
            "tables": state.catalog.describe(),
            "grants": state.catalog.roles_with_grants(),
            "roles": sorted(identity.roles),
            "regions": sorted(identity.regions),
            "visible_columns": {
                spec.ref.fqn: state.catalog.visible_columns(identity.roles, spec.ref)
                for spec in state.catalog._tables.values()
            },
        }

    return app


def _policy_error(exc: PolicyDenied) -> HTTPException:
    return HTTPException(
        status.HTTP_403_FORBIDDEN,
        detail={
            "error": exc.decision.reason,
            "rule_id": exc.decision.rule_id,
            "operation": exc.decision.operation,
            "effect": str(exc.decision.effect),
        },
    )


app = create_app()
