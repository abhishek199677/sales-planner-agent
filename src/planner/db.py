"""Connection handling for the simulated Databricks SQL warehouse."""

from __future__ import annotations

import math
import sqlite3


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_km = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * radius_km * math.asin(math.sqrt(a))


def open_db(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function("haversine_km", 4, haversine_km)
    return conn


def build_database(path: str = ":memory:") -> sqlite3.Connection:
    from planner.data import medallion

    conn = open_db(path)
    medallion.create_bronze(conn)
    medallion.load_bronze(conn)
    medallion.build_silver(conn)
    medallion.build_gold(conn)
    conn.commit()
    return conn
