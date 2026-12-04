"""Medallion pipeline: bronze (raw SAP extracts) -> silver (cleansed) -> gold (governed)."""

from __future__ import annotations

import sqlite3

BRONZE_DDL = """
CREATE TABLE bronze_sap_product (
    product_id   TEXT NOT NULL,
    product_name TEXT,
    category     TEXT,
    cost_price   REAL,
    supplier_id  TEXT,
    updated_at   TEXT NOT NULL
);

CREATE TABLE bronze_sap_warehouse (
    warehouse_id   TEXT NOT NULL,
    warehouse_name TEXT,
    city           TEXT,
    region         TEXT,
    lat            REAL,
    lon            REAL,
    is_active      TEXT,
    updated_at     TEXT NOT NULL
);

CREATE TABLE bronze_sap_stock (
    warehouse_id TEXT NOT NULL,
    product_id   TEXT NOT NULL,
    on_hand_qty  REAL,
    blocked_qty  REAL,
    updated_at   TEXT NOT NULL
);

CREATE TABLE bronze_sap_reservation (
    reservation_id TEXT NOT NULL,
    warehouse_id   TEXT NOT NULL,
    product_id     TEXT NOT NULL,
    reserved_qty   REAL,
    status         TEXT,
    updated_at     TEXT NOT NULL
);

CREATE TABLE bronze_sap_open_order (
    order_id     TEXT NOT NULL,
    warehouse_id TEXT NOT NULL,
    product_id   TEXT NOT NULL,
    qty          REAL,
    status       TEXT,
    promised_date TEXT,
    updated_at   TEXT NOT NULL
);
"""

BRONZE_ROWS = {
    "bronze_sap_product": [
        (" PROD-X ", "Product X", "Electronics", 820.0, "SUP-01", "2026-11-01T00:00:00Z"),
        ("PROD-X", "Product X", "Electronics", 845.0, "SUP-01", "2026-12-01T00:00:00Z"),
        ("PROD-Y", "Product Y", "Components", 210.0, "SUP-02", "2026-12-01T00:00:00Z"),
        ("PROD-Z", "Product Z", "Components", 64.5, "SUP-02", "2026-12-01T00:00:00Z"),
    ],
    "bronze_sap_warehouse": [
        ("WH-VZG", "Vizag DC", "Vizag", "AP-AND", 17.6868, 83.2185, "Y", "2026-12-01T00:00:00Z"),
        (
            "WH-RAJ",
            "Rajahmundry DC",
            "Rajahmundry",
            "AP-AND",
            17.0005,
            81.7780,
            "Y",
            "2026-12-01T00:00:00Z",
        ),
        (
            "WH-TPT",
            "Tirupati DC",
            "Tirupati",
            "AP-AND",
            13.6288,
            79.4192,
            "Y",
            "2026-12-01T00:00:00Z",
        ),
        (
            "WH-HYD",
            "Hyderabad DC",
            "Hyderabad",
            "TS-TEL",
            17.3850,
            78.4867,
            "Y",
            "2026-12-01T00:00:00Z",
        ),
        (
            "WH-CHE",
            "Chennai DC",
            "Chennai",
            "TN-TAM",
            13.0827,
            80.2707,
            "Y",
            "2026-12-01T00:00:00Z",
        ),
        (
            "WH-OLD",
            "Nellore Depot",
            "Nellore",
            "AP-AND",
            14.6819,
            79.9864,
            "N",
            "2026-06-01T00:00:00Z",
        ),
    ],
    "bronze_sap_stock": [
        ("WH-VZG", "PROD-X", 60.0, 10.0, "2026-12-03T08:00:00Z"),
        ("WH-VZG", "PROD-X", 40.0, 10.0, "2026-12-03T08:05:00Z"),
        ("WH-RAJ", "PROD-X", 200.0, 25.0, "2026-12-03T08:00:00Z"),
        ("WH-TPT", "PROD-X", 100.0, 0.0, "2026-11-20T08:00:00Z"),
        ("WH-HYD", "PROD-X", 500.0, 0.0, "2026-12-03T08:00:00Z"),
        ("WH-CHE", "PROD-X", 300.0, 0.0, "2026-12-03T08:00:00Z"),
        ("WH-VZG", "PROD-Y", 500.0, 0.0, "2026-12-03T08:00:00Z"),
        ("WH-RAJ", "PROD-Y", 80.0, 0.0, "2026-12-03T08:00:00Z"),
        ("WH-VZG", "PROD-Z", 1200.0, 0.0, "2026-12-03T08:00:00Z"),
    ],
    "bronze_sap_reservation": [
        ("RES-001", "WH-VZG", "PROD-X", 40.0, "OPEN", "2026-12-03T07:00:00Z"),
        ("RES-002", "WH-RAJ", "PROD-X", 60.0, "OPEN", "2026-12-03T07:00:00Z"),
        ("RES-003", "WH-VZG", "PROD-X", 10.0, "CANCELLED", "2026-12-02T07:00:00Z"),
        ("RES-004", "WH-TPT", "PROD-X", 0.0, "OPEN", "2026-12-03T07:00:00Z"),
    ],
    "bronze_sap_open_order": [
        ("SO-1001", "WH-VZG", "PROD-X", 10.0, "OPEN", "2026-12-10", "2026-12-03T06:00:00Z"),
        ("SO-1002", "WH-RAJ", "PROD-X", 40.0, "OPEN", "2026-12-12", "2026-12-03T06:00:00Z"),
        ("SO-1003", "WH-RAJ", "PROD-X", 25.0, "SHIPPED", "2026-12-05", "2026-12-01T06:00:00Z"),
        ("SO-1004", "WH-HYD", "PROD-X", 100.0, "OPEN", "2026-12-15", "2026-12-03T06:00:00Z"),
    ],
}


def create_bronze(conn: sqlite3.Connection) -> None:
    conn.executescript(BRONZE_DDL)


def load_bronze(conn: sqlite3.Connection) -> None:
    for table, rows in BRONZE_ROWS.items():
        columns = conn.execute(f"PRAGMA table_info({table})").fetchall()
        placeholders = ",".join("?" for _ in columns)
        conn.executemany(
            f"INSERT INTO {table} VALUES ({placeholders})",
            [tuple(row) for row in rows],
        )


def build_silver(conn: sqlite3.Connection) -> None:
    conn.executescript(SILVER_DDL)


def build_gold(conn: sqlite3.Connection) -> None:
    conn.executescript(GOLD_DDL)
    conn.execute(GOLD_INVENTORY_POSITION)
    conn.execute(GOLD_WAREHOUSE_MASTER)
    conn.execute(GOLD_PRODUCT_MASTER)


SILVER_DDL = """
CREATE TABLE silver_product AS
SELECT TRIM(product_id)                          AS product_id,
       product_name,
       category,
       cost_price,
       supplier_id,
       MAX(updated_at)                           AS updated_at
FROM bronze_sap_product
WHERE TRIM(product_id) <> ''
GROUP BY TRIM(product_id);

CREATE TABLE silver_warehouse AS
SELECT TRIM(warehouse_id)                        AS warehouse_id,
       warehouse_name,
       city,
       region,
       lat,
       lon,
       MAX(updated_at)                           AS updated_at
FROM bronze_sap_warehouse
WHERE UPPER(COALESCE(is_active, 'N')) = 'Y'
GROUP BY TRIM(warehouse_id);

CREATE TABLE silver_stock AS
SELECT TRIM(warehouse_id)                        AS warehouse_id,
       TRIM(product_id)                          AS product_id,
       SUM(COALESCE(on_hand_qty, 0))             AS on_hand_qty,
       SUM(COALESCE(blocked_qty, 0))             AS blocked_qty,
       MAX(updated_at)                           AS updated_at
FROM bronze_sap_stock
GROUP BY TRIM(warehouse_id), TRIM(product_id);

CREATE TABLE silver_reservation AS
SELECT TRIM(warehouse_id)                        AS warehouse_id,
       TRIM(product_id)                          AS product_id,
       SUM(COALESCE(reserved_qty, 0))            AS reserved_qty,
       MAX(updated_at)                           AS updated_at
FROM bronze_sap_reservation
WHERE UPPER(COALESCE(status, '')) = 'OPEN'
GROUP BY TRIM(warehouse_id), TRIM(product_id);

CREATE TABLE silver_open_order AS
SELECT TRIM(warehouse_id)                        AS warehouse_id,
       TRIM(product_id)                          AS product_id,
       SUM(COALESCE(qty, 0))                     AS committed_qty,
       MAX(updated_at)                           AS updated_at
FROM bronze_sap_open_order
WHERE UPPER(COALESCE(status, '')) = 'OPEN'
GROUP BY TRIM(warehouse_id), TRIM(product_id);
"""

GOLD_DDL = """
CREATE TABLE gold_inventory_position (
    product_id     TEXT NOT NULL,
    warehouse_id   TEXT NOT NULL,
    region         TEXT NOT NULL,
    available_qty  REAL NOT NULL,
    on_hand_qty    REAL NOT NULL,
    reserved_qty   REAL NOT NULL,
    blocked_qty    REAL NOT NULL,
    committed_qty  REAL NOT NULL,
    freshness_ts   TEXT NOT NULL,
    PRIMARY KEY (product_id, warehouse_id)
);

CREATE TABLE gold_warehouse_master (
    warehouse_id TEXT NOT NULL PRIMARY KEY,
    warehouse_name TEXT,
    city         TEXT NOT NULL,
    region       TEXT NOT NULL,
    lat          REAL NOT NULL,
    lon          REAL NOT NULL,
    freshness_ts TEXT NOT NULL
);

CREATE TABLE gold_product_master (
    product_id   TEXT NOT NULL PRIMARY KEY,
    product_name TEXT NOT NULL,
    category     TEXT,
    cost_price   REAL,
    supplier_id  TEXT,
    freshness_ts TEXT NOT NULL
);
"""

GOLD_INVENTORY_POSITION = """
INSERT INTO gold_inventory_position
SELECT s.product_id,
       s.warehouse_id,
       w.region,
       CASE
           WHEN s.on_hand_qty - s.blocked_qty
                - COALESCE(r.reserved_qty, 0)
                - COALESCE(o.committed_qty, 0) < 0
           THEN 0
           ELSE s.on_hand_qty - s.blocked_qty
                - COALESCE(r.reserved_qty, 0)
                - COALESCE(o.committed_qty, 0)
       END AS available_qty,
       s.on_hand_qty,
       COALESCE(r.reserved_qty, 0) AS reserved_qty,
       s.blocked_qty,
       COALESCE(o.committed_qty, 0) AS committed_qty,
       CASE
           WHEN r.updated_at IS NULL AND o.updated_at IS NULL THEN s.updated_at
           WHEN r.updated_at IS NULL THEN MIN(s.updated_at, o.updated_at)
           WHEN o.updated_at IS NULL THEN MIN(s.updated_at, r.updated_at)
           ELSE MIN(MIN(s.updated_at, r.updated_at), o.updated_at)
       END AS freshness_ts
FROM silver_stock s
JOIN silver_warehouse w ON w.warehouse_id = s.warehouse_id
LEFT JOIN silver_reservation r
       ON r.warehouse_id = s.warehouse_id AND r.product_id = s.product_id
LEFT JOIN silver_open_order o
       ON o.warehouse_id = s.warehouse_id AND o.product_id = s.product_id
WHERE s.product_id IN (SELECT product_id FROM silver_product);
"""

GOLD_WAREHOUSE_MASTER = """
INSERT INTO gold_warehouse_master
SELECT warehouse_id, warehouse_name, city, region, lat, lon, updated_at
FROM silver_warehouse;
"""

GOLD_PRODUCT_MASTER = """
INSERT INTO gold_product_master
SELECT product_id, product_name, category, cost_price, supplier_id, updated_at
FROM silver_product;
"""
