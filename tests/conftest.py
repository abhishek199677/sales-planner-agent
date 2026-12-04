from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from planner.api import Container, create_app
from planner.db import build_database
from planner.identity import default_directory
from planner.llm import FakeLLM
from planner.policy import AuditLog, PolicyEngine
from planner.registry import build_catalog
from planner.tools import ToolExecutor


@pytest.fixture
def conn():
    connection = build_database()
    yield connection
    connection.close()


@pytest.fixture
def catalog(conn):
    return build_catalog(conn)


@pytest.fixture
def directory():
    return default_directory()


@pytest.fixture
def policy():
    return PolicyEngine()


@pytest.fixture
def audit():
    return AuditLog()


@pytest.fixture
def executor(catalog, policy, audit):
    return ToolExecutor(catalog, policy, audit)


@pytest.fixture
def container():
    return Container(llm=FakeLLM())


@pytest.fixture
def client(container):
    app = create_app(container)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def authed(client):
    def _headers(user_id: str) -> dict[str, str]:
        token = client.post("/token", json={"user_id": user_id}).json()["token"]
        return {"Authorization": f"Bearer {token}"}

    return _headers
