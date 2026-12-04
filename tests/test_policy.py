"""Exit test for M3: effect classification and the deterministic policy engine."""

from __future__ import annotations

import pytest

from planner.policy import (
    Boundary,
    Effect,
    Operation,
    PolicyDenied,
    classify_effect,
)


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ("find_available_warehouse", Effect.READ),
        ("get_product", Effect.READ),
        ("list_warehouses", Effect.READ),
        ("cancel_order", Effect.DESTRUCTIVE),
        ("delete_account", Effect.DESTRUCTIVE),
        ("purge_documents", Effect.DESTRUCTIVE),
        ("update_contact", Effect.WRITE),
        ("create_opportunity", Effect.WRITE),
        ("redact_field", Effect.WRITE),
    ],
)
def test_effect_is_classified_from_business_action_not_http_verb(action, expected):
    assert classify_effect(action) is expected


def test_post_that_cancels_is_destructive_while_post_that_creates_is_not():
    cancel = Operation(
        name="order.cancel", action="cancel_order", resource="sap.order", http_method="POST"
    )
    create = Operation(
        name="order.create", action="create_order", resource="sap.order", http_method="POST"
    )
    assert cancel.effect is Effect.DESTRUCTIVE
    assert create.effect is Effect.WRITE


def test_agent_boundary_is_read_only(policy, directory):
    admin = directory.lookup("admin.global")
    for action in ("update_contact", "create_opportunity"):
        decision = policy.authorize(
            admin,
            Operation(name=f"crm.{action}", action=action, resource="salesforce.account"),
            Boundary.AGENT,
        )
        assert decision.allowed is False
        assert decision.rule_id == "R1"


def test_destructive_is_denied_at_the_agent_boundary_even_for_an_admin(policy, directory):
    admin = directory.lookup("admin.global")
    decision = policy.authorize(
        admin,
        Operation(
            name="crm.delete_account", action="delete_account", resource="salesforce.account"
        ),
        Boundary.AGENT,
    )
    assert decision.allowed is False
    assert decision.rule_id == "R3"


def test_admin_may_perform_destructive_work_outside_the_ai_interface(policy, directory):
    admin = directory.lookup("admin.global")
    decision = policy.authorize(
        admin,
        Operation(
            name="crm.delete_account", action="delete_account", resource="salesforce.account"
        ),
        Boundary.SERVICE,
    )
    assert decision.allowed is True


def test_role_is_required(policy, directory):
    engineer = directory.lookup("engineer.platform")
    decision = policy.authorize(
        engineer,
        Operation(
            name="inventory.find",
            action="find_available_warehouse",
            resource="sales.gold.inventory_position",
            required_role="sales_agent",
            scope_claim="regions",
        ),
        Boundary.AGENT,
    )
    assert decision.allowed is False
    assert decision.rule_id == "R2"


def test_empty_scope_is_a_denial_not_a_wildcard(policy, directory):
    international = directory.lookup("sales.international")
    decision = policy.authorize(
        international,
        Operation(
            name="inventory.find",
            action="find_available_warehouse",
            resource="sales.gold.inventory_position",
            required_role="sales_agent",
            scope_claim="regions",
        ),
        Boundary.AGENT,
    )
    assert decision.allowed is False
    assert decision.rule_id == "R4"


def test_non_editor_cannot_write(policy, directory):
    sales = directory.lookup("sales.andhra")
    decision = policy.authorize(
        sales,
        Operation(
            name="inventory.adjust",
            action="adjust_stock",
            resource="sales.gold.inventory_position",
            required_role="sales_agent",
        ),
        Boundary.SERVICE,
    )
    assert decision.allowed is False
    assert decision.rule_id == "R5"


def test_require_raises_and_carries_the_decision(policy, directory):
    engineer = directory.lookup("engineer.platform")
    with pytest.raises(PolicyDenied) as exc:
        policy.require(
            engineer,
            Operation(
                name="inventory.find",
                action="find_available_warehouse",
                resource="x",
                required_role="sales_agent",
            ),
            Boundary.AGENT,
        )
    assert exc.value.decision.rule_id == "R2"


def test_audit_records_both_allowed_and_rejected_operations(policy, directory, audit):
    admin = directory.lookup("admin.global")
    engineer = directory.lookup("engineer.platform")
    audit.record(
        policy.authorize(admin, Operation(name="a", action="find_x", resource="r"), Boundary.AGENT)
    )
    audit.record(
        policy.authorize(
            engineer, Operation(name="b", action="delete_x", resource="r"), Boundary.AGENT
        )
    )
    assert len(audit.allowed()) == 1
    assert len(audit.rejected()) == 1
