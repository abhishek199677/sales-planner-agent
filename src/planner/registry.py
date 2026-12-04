"""Registers the governed surface: tables, masks, row filters, grants and statements.

Read this file to see the entire permission model in one place.
"""

from __future__ import annotations

from planner.catalog import (
    Catalog,
    ColumnMask,
    RowFilter,
    Statement,
    TableRef,
    TableSpec,
)

GOLD = "gold"
PRODUCT = TableRef("sales", GOLD, "product_master")
INVENTORY = TableRef("sales", GOLD, "inventory_position")
WAREHOUSE = TableRef("sales", GOLD, "warehouse_master")

READ_ROLES = ("sales_agent", "warehouse_ops", "finance", "admin")
FINANCE_VISIBLE = frozenset({"finance", "admin"})

FIND_AVAILABLE_WAREHOUSE_SQL = """
SELECT p.product_id,
       p.warehouse_id,
       w.warehouse_name,
       w.city,
       w.region,
       p.available_qty,
       p.freshness_ts,
       CASE WHEN p.available_qty >= {p:required_qty} THEN 1 ELSE 0 END AS can_supply,
       CASE WHEN p.freshness_ts >= {p:fresh_before} THEN 1 ELSE 0 END AS is_fresh,
       ROUND(haversine_km(w.lat, w.lon, {p:origin_lat}, {p:origin_lon}), 2) AS distance_km
FROM gold_inventory_position p
JOIN gold_warehouse_master w ON w.warehouse_id = p.warehouse_id
WHERE p.product_id = {p:product_id}
  AND p.region IN ({row_filter:regions})
  AND w.region IN ({row_filter:regions})
ORDER BY can_supply DESC, is_fresh DESC, distance_km ASC
LIMIT {p:row_limit}
"""

GET_PRODUCT_SQL = """
SELECT product_id,
       product_name,
       category,
       cost_price,
       supplier_id,
       freshness_ts
FROM gold_product_master
WHERE product_id = {p:product_id}
"""

LIST_WAREHOUSES_SQL = """
SELECT w.warehouse_id,
       w.warehouse_name,
       w.city,
       w.region,
       w.freshness_ts
FROM gold_warehouse_master w
WHERE w.region IN ({row_filter:regions})
ORDER BY w.city ASC
"""


def build_catalog(conn) -> Catalog:
    catalog = Catalog(conn)

    catalog.register_table(
        TableSpec(
            ref=INVENTORY,
            columns=(
                "product_id",
                "warehouse_id",
                "region",
                "available_qty",
                "on_hand_qty",
                "reserved_qty",
                "blocked_qty",
                "committed_qty",
                "freshness_ts",
            ),
            row_filters=(RowFilter(column="region", claim="regions"),),
        )
    )
    catalog.register_table(
        TableSpec(
            ref=WAREHOUSE,
            columns=(
                "warehouse_id",
                "warehouse_name",
                "city",
                "region",
                "lat",
                "lon",
                "freshness_ts",
            ),
            row_filters=(RowFilter(column="region", claim="regions"),),
        )
    )
    catalog.register_table(
        TableSpec(
            ref=PRODUCT,
            columns=(
                "product_id",
                "product_name",
                "category",
                "cost_price",
                "supplier_id",
                "freshness_ts",
            ),
            masks={
                "cost_price": ColumnMask("cost_price", visible_to=FINANCE_VISIBLE),
                "supplier_id": ColumnMask("supplier_id", visible_to=FINANCE_VISIBLE),
            },
        )
    )

    for role in READ_ROLES:
        catalog.grant(role, PRODUCT, {"SELECT"})
        catalog.grant(role, INVENTORY, {"SELECT"})
        catalog.grant(role, WAREHOUSE, {"SELECT"})
    catalog.grant("engineer", PRODUCT, {"SELECT"})

    catalog.register_statement(
        Statement(
            name="find_available_warehouse",
            sql=FIND_AVAILABLE_WAREHOUSE_SQL,
            tables=(INVENTORY, WAREHOUSE),
        )
    )
    catalog.register_statement(
        Statement(name="get_product", sql=GET_PRODUCT_SQL, tables=(PRODUCT,))
    )
    catalog.register_statement(
        Statement(name="list_warehouses", sql=LIST_WAREHOUSES_SQL, tables=(WAREHOUSE,))
    )
    return catalog
