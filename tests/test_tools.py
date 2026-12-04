"""Exit test for M3: the tool surface reproduces the interview's worked example."""

from __future__ import annotations

import pytest

from planner.config import fresh_before
from planner.policy import PolicyDenied
from planner.tools import InvalidArguments, OriginNotFound

QUESTION_ARGS = {"product_id": "PROD-X", "origin_city": "Vizag", "required_qty": 50}


def test_interview_worked_example(executor, directory):
    result = executor.execute(
        "find_available_warehouse", directory.lookup("sales.andhra"), QUESTION_ARGS
    )
    data = result.data

    assert data["status"] == "found"
    assert data["warehouse"]["city"] == "Rajahmundry"
    assert data["warehouse"]["available_qty"] == 75.0
    assert data["warehouse"]["distance_km"] > 150

    assert data["insufficient_candidates"][0]["city"] == "Vizag"
    assert data["insufficient_candidates"][0]["available_qty"] == 30.0


def test_nearest_warehouse_is_chosen_when_it_can_supply(executor, directory):
    result = executor.execute(
        "find_available_warehouse",
        directory.lookup("sales.andhra"),
        {**QUESTION_ARGS, "required_qty": 20},
    )
    assert result.data["warehouse"]["city"] == "Vizag"
    assert result.data["warehouse"]["distance_km"] == 0.0


def test_out_of_region_warehouses_are_invisible(executor, directory):
    result = executor.execute(
        "find_available_warehouse", directory.lookup("sales.andhra"), QUESTION_ARGS
    )
    data = result.data
    cities = {data["warehouse"]["city"]}
    cities.update(c["city"] for c in data["unconfirmed_candidates"])
    cities.update(c["city"] for c in data["insufficient_candidates"])
    assert "Hyderabad" not in cities
    assert "Chennai" not in cities
    assert data["candidates_examined"] == 3


def test_stale_stock_is_returned_only_as_unconfirmed(executor, directory):
    result = executor.execute(
        "find_available_warehouse",
        directory.lookup("sales.andhra"),
        {**QUESTION_ARGS, "required_qty": 100},
    )
    data = result.data
    assert data["status"] == "found_unconfirmed"
    assert data["confirmed"] is False
    assert data["warehouse"] is None
    assert data["unconfirmed_candidates"][0]["city"] == "Tirupati"
    assert data["unconfirmed_candidates"][0]["is_fresh"] is False
    assert data["freshness_cutoff"] == fresh_before()


def test_out_of_scope_returns_no_candidates(executor, directory):
    result = executor.execute(
        "find_available_warehouse",
        directory.lookup("sales.andhra"),
        {**QUESTION_ARGS, "required_qty": 100000},
    )
    assert result.data["status"] == "insufficient_stock"
    assert result.data["warehouse"] is None
    assert len(result.data["insufficient_candidates"]) >= 1


def test_sql_injection_in_product_id_is_rejected(executor, directory):
    with pytest.raises(InvalidArguments):
        executor.execute(
            "find_available_warehouse",
            directory.lookup("sales.andhra"),
            {**QUESTION_ARGS, "product_id": "PROD-X' OR 1=1--"},
        )


def test_unknown_origin_is_a_clean_error(executor, directory):
    with pytest.raises(OriginNotFound):
        executor.execute(
            "find_available_warehouse",
            directory.lookup("sales.andhra"),
            {**QUESTION_ARGS, "origin_city": "Atlantis"},
        )


def test_missing_and_out_of_range_arguments_are_rejected(executor, directory):
    with pytest.raises(InvalidArguments):
        executor.execute(
            "find_available_warehouse", directory.lookup("sales.andhra"), {"product_id": "PROD-X"}
        )
    with pytest.raises(InvalidArguments):
        executor.execute(
            "find_available_warehouse",
            directory.lookup("sales.andhra"),
            {**QUESTION_ARGS, "required_qty": 0},
        )
    with pytest.raises(InvalidArguments):
        executor.execute(
            "find_available_warehouse",
            directory.lookup("sales.andhra"),
            {**QUESTION_ARGS, "required_qty": 50.5},
        )
    with pytest.raises(InvalidArguments):
        executor.execute(
            "find_available_warehouse",
            directory.lookup("sales.andhra"),
            {**QUESTION_ARGS, "unexpected": 1},
        )


def test_engineer_is_denied_and_the_rejection_is_audited(executor, directory, audit):
    with pytest.raises(PolicyDenied):
        executor.execute(
            "find_available_warehouse", directory.lookup("engineer.platform"), QUESTION_ARGS
        )
    rejected = audit.rejected()
    assert len(rejected) == 1
    assert rejected[0]["principal"] == "engineer.platform"
    assert rejected[0]["allowed"] is False


def test_successful_call_is_audited(executor, directory, audit):
    executor.execute("find_available_warehouse", directory.lookup("sales.andhra"), QUESTION_ARGS)
    assert len(audit.allowed()) == 1
    assert audit.allowed()[0]["effect"] == "read"


def test_warehouse_scope_is_honoured(executor, directory):
    ops = executor.execute("list_warehouses", directory.lookup("warehouse.ops"), {})
    assert {row["city"] for row in ops.data["warehouses"]} == {"Vizag", "Rajahmundry", "Tirupati"}
