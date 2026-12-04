"""Exit test for M1: the medallion layers and the available-to-promise definition."""

from __future__ import annotations


def atp(conn, product_id: str, warehouse_id: str) -> float:
    row = conn.execute(
        "SELECT available_qty FROM gold_inventory_position "
        "WHERE product_id = ? AND warehouse_id = ?",
        (product_id, warehouse_id),
    ).fetchone()
    return row["available_qty"] if row else 0.0


def test_available_to_promise_subtracts_every_commitment(conn):
    assert atp(conn, "PROD-X", "WH-VZG") == 30.0
    assert atp(conn, "PROD-X", "WH-RAJ") == 75.0


def test_duplicate_bronze_rows_are_aggregated_not_double_counted(conn):
    raw = conn.execute(
        "SELECT SUM(on_hand_qty) FROM bronze_sap_stock "
        "WHERE warehouse_id = 'WH-VZG' AND product_id = 'PROD-X'"
    ).fetchone()[0]
    position = conn.execute(
        "SELECT on_hand_qty FROM gold_inventory_position "
        "WHERE warehouse_id = 'WH-VZG' AND product_id = 'PROD-X'"
    ).fetchone()
    assert raw == 100.0
    assert position["on_hand_qty"] == 100.0


def test_cancelled_reservations_and_shipped_orders_are_excluded(conn):
    cancelled = conn.execute(
        "SELECT SUM(reserved_qty) FROM silver_reservation "
        "WHERE warehouse_id = 'WH-VZG' AND product_id = 'PROD-X'"
    ).fetchone()[0]
    shipped = conn.execute(
        "SELECT SUM(committed_qty) FROM silver_open_order "
        "WHERE warehouse_id = 'WH-RAJ' AND product_id = 'PROD-X'"
    ).fetchone()[0]
    assert cancelled == 40.0
    assert shipped == 40.0
    assert atp(conn, "PROD-X", "WH-VZG") == 100 - 20 - 40 - 10
    assert atp(conn, "PROD-X", "WH-RAJ") == 200 - 25 - 60 - 40


def test_inactive_warehouse_never_reaches_gold(conn):
    rows = conn.execute(
        "SELECT warehouse_id FROM gold_warehouse_master WHERE warehouse_id = 'WH-OLD'"
    ).fetchall()
    assert rows == []


def test_product_ids_are_trimmed_and_deduplicated(conn):
    rows = conn.execute("SELECT product_id FROM silver_product").fetchall()
    ids = [row["product_id"] for row in rows]
    assert len(ids) == len(set(ids))
    assert " PROD-X " not in ids
    assert "PROD-X" in ids


def test_freshness_is_the_least_fresh_input(conn):
    stale = conn.execute(
        "SELECT freshness_ts FROM gold_inventory_position "
        "WHERE warehouse_id = 'WH-TPT' AND product_id = 'PROD-X'"
    ).fetchone()
    fresh = conn.execute(
        "SELECT freshness_ts FROM gold_inventory_position "
        "WHERE warehouse_id = 'WH-RAJ' AND product_id = 'PROD-X'"
    ).fetchone()
    assert stale["freshness_ts"] == "2026-11-20T08:00:00Z"
    assert fresh["freshness_ts"] <= "2026-12-03T08:00:00Z"
    assert stale["freshness_ts"] < fresh["freshness_ts"]


def test_never_returns_negative_availability():
    from planner.data import medallion
    from planner.db import open_db

    connection = open_db()
    medallion.create_bronze(connection)
    medallion.load_bronze(connection)
    medallion.build_silver(connection)
    connection.execute(
        "INSERT INTO silver_reservation VALUES ('WH-VZG','PROD-Y',900.0,'2026-12-03T07:00:00Z')"
    )
    medallion.build_gold(connection)
    connection.commit()

    row = connection.execute(
        "SELECT available_qty, on_hand_qty, reserved_qty FROM gold_inventory_position "
        "WHERE warehouse_id = 'WH-VZG' AND product_id = 'PROD-Y'"
    ).fetchone()
    assert row["on_hand_qty"] - row["reserved_qty"] == -400.0
    assert row["available_qty"] == 0.0
    connection.close()
