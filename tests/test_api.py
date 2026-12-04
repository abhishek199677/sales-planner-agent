"""Exit test for M3/M4: the HTTP surface, authentication and the MCP endpoint."""

from __future__ import annotations

QUESTION = "I am in Vizag and a customer wants 50 units of product X. Where can I get them?"


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_requests_without_a_token_are_rejected(client):
    response = client.post("/agent/ask", json={"question": QUESTION})
    assert response.status_code == 401


def test_a_forged_token_is_rejected(client):
    response = client.post(
        "/agent/ask",
        json={"question": QUESTION},
        headers={"Authorization": "Bearer abc.def"},
    )
    assert response.status_code == 401


def test_unknown_user_cannot_get_a_token(client):
    response = client.post("/token", json={"user_id": "nobody"})
    assert response.status_code == 404


def test_agent_answers_the_interview_question(client, authed):
    response = client.post(
        "/agent/ask", json={"question": QUESTION}, headers=authed("sales.andhra")
    )
    assert response.status_code == 200
    body = response.json()
    assert body["answer_source"] == "llm"
    assert body["guard"]["status"] == "ok"
    assert "Rajahmundry" in body["answer"]
    assert body["tool_results"][0]["result"]["warehouse"]["available_qty"] == 75.0


def test_direct_tool_call_is_allowed_and_audited(client, authed):
    headers = authed("sales.andhra")
    response = client.post(
        "/tools/find_available_warehouse",
        json={"product_id": "PROD-X", "origin_city": "Vizag", "required_qty": 50},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["data"]["warehouse"]["city"] == "Rajahmundry"

    audit = client.get("/audit", headers=headers).json()
    assert audit["allowed"] == 1
    assert audit["entries"][0]["boundary"] == "agent"


def test_engineer_is_denied_and_the_denial_is_visible_in_their_audit(client, authed):
    headers = authed("engineer.platform")
    response = client.post(
        "/tools/find_available_warehouse",
        json={"product_id": "PROD-X", "origin_city": "Vizag", "required_qty": 50},
        headers=headers,
    )
    assert response.status_code == 403
    assert response.json()["detail"]["rule_id"] == "R2"

    audit = client.get("/audit", headers=headers).json()
    assert audit["rejected"] == 1
    assert all(entry["principal"] == "engineer.platform" for entry in audit["entries"])


def test_invalid_arguments_return_422(client, authed):
    response = client.post(
        "/tools/find_available_warehouse",
        json={"product_id": "PROD-X", "origin_city": "Vizag", "required_qty": -4},
        headers=authed("sales.andhra"),
    )
    assert response.status_code == 422


def test_unknown_tool_returns_404(client, authed):
    response = client.post("/tools/no_such_tool", json={}, headers=authed("sales.andhra"))
    assert response.status_code == 404


def test_mcp_lists_only_read_only_tools(client, authed):
    headers = authed("sales.andhra")
    response = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers=headers,
    )
    tools = response.json()["result"]["tools"]
    assert {tool["name"] for tool in tools} == {
        "find_available_warehouse",
        "get_product",
        "list_warehouses",
    }
    assert all(tool["annotations"]["readOnlyHint"] is True for tool in tools)
    assert all(tool["annotations"]["destructiveHint"] is False for tool in tools)


def test_mcp_call_tool_executes_under_the_callers_identity(client, authed):
    response = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "find_available_warehouse",
                "arguments": {"product_id": "PROD-X", "origin_city": "Vizag", "required_qty": 50},
            },
        },
        headers=authed("sales.andhra"),
    )
    result = response.json()["result"]
    assert result["isError"] is False
    assert "Rajahmundry" in result["content"][0]["text"]


def test_mcp_surfaces_a_policy_denial_as_a_jsonrpc_error(client, authed):
    response = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "find_available_warehouse",
                "arguments": {"product_id": "PROD-X", "origin_city": "Vizag", "required_qty": 50},
            },
        },
        headers=authed("engineer.platform"),
    )
    error = response.json()["error"]
    assert error["code"] == -32001
    assert error["data"]["rule_id"] == "R2"


def test_mcp_rejects_unknown_methods(client, authed):
    response = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 9, "method": "resources/list"},
        headers=authed("sales.andhra"),
    )
    assert response.json()["error"]["code"] == -32601


def test_catalog_surface_shows_masks_and_row_filters(client, authed):
    body = client.get("/catalog/surface", headers=authed("sales.andhra")).json()
    assert body["roles"] == ["sales_agent"]
    assert body["regions"] == ["AP-AND"]
    assert "sales.gold.inventory_position" in body["visible_columns"]
    product = next(t for t in body["tables"] if t["table"] == "sales.gold.product_master")
    assert product["masked_columns"][0]["column"] == "cost_price"
    assert product["masked_columns"][0]["visible_to"] == ["admin", "finance"]
    assert "cost_price" not in body["visible_columns"]["sales.gold.product_master"]
