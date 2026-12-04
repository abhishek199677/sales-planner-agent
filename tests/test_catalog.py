"""Exit test for M4: the catalog enforces grants, masks and row filters."""

from __future__ import annotations

import pytest

from planner.catalog import AccessDenied, MissingRowFilter, Statement, TableRef
from planner.config import fresh_before


def test_principal_without_grant_is_denied_before_any_row_is_read(catalog, directory):
    engineer = directory.lookup("engineer.platform")
    with pytest.raises(AccessDenied) as exc:
        catalog.execute(
            "find_available_warehouse",
            engineer,
            {
                "product_id": "PROD-X",
                "required_qty": 1,
                "origin_lat": 1.0,
                "origin_lon": 1.0,
                "fresh_before": fresh_before(),
                "row_limit": 5,
            },
        )
    assert "sales.gold.inventory_position" in str(exc.value)


def test_commercial_columns_are_masked_for_sales_but_not_for_finance(catalog, directory):
    sales = directory.lookup("sales.andhra")
    finance = directory.lookup("finance.ap")

    sales_row = catalog.execute("get_product", sales, {"product_id": "PROD-X"})[0]
    finance_row = catalog.execute("get_product", finance, {"product_id": "PROD-X"})[0]

    assert sales_row["cost_price"] == "***REDACTED***"
    assert sales_row["supplier_id"] == "***REDACTED***"
    assert finance_row["cost_price"] == 845.0
    assert finance_row["supplier_id"] == "SUP-01"


def test_masking_is_not_optional_in_the_select_list(catalog, directory):
    sales = directory.lookup("sales.andhra")
    visible = catalog.visible_columns(sales.roles, TableRef("sales", "gold", "product_master"))
    assert "cost_price" not in visible
    assert "product_name" in visible


def test_row_filter_expands_from_identity_claims(catalog, directory):
    south = directory.lookup("sales.south")
    rows = catalog.execute("list_warehouses", south, {})
    regions = {row["region"] for row in rows}
    assert regions == {"AP-AND", "TS-TEL", "TN-TAM"}
    assert len(rows) == 5


def test_empty_scope_returns_no_rows_rather_than_all_rows(catalog, directory):
    international = directory.lookup("sales.international")
    assert international.regions == frozenset()
    rows = catalog.execute("list_warehouses", international, {})
    assert rows == []


def test_statement_on_a_protected_table_must_declare_its_row_filter(catalog):
    with pytest.raises(MissingRowFilter):
        catalog.register_statement(
            Statement(
                name="bypass_region_filter",
                sql="SELECT * FROM gold_inventory_position WHERE product_id = {p:product_id}",
                tables=(TableRef("sales", "gold", "inventory_position"),),
            )
        )


def test_user_supplied_values_never_become_sql_text(catalog, directory):
    sales = directory.lookup("sales.andhra")
    rows = catalog.execute(
        "get_product", sales, {"product_id": "PROD-X'; DROP TABLE gold_product_master;--"}
    )
    assert rows == []
    still_there = catalog.conn.execute("SELECT COUNT(*) FROM gold_product_master").fetchone()[0]
    assert still_there > 0
