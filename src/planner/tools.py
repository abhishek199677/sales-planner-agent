"""Approved tool surface: schema validation, policy check, then governed execution."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from planner.catalog import Catalog
from planner.config import DEFAULT_ROW_LIMIT, MAX_REQUIRED_QTY, fresh_before
from planner.identity import Identity
from planner.policy import AuditLog, Boundary, Decision, Operation, PolicyDenied, PolicyEngine

PRODUCT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

GEOCODES: dict[str, tuple[float, float]] = {
    "vizag": (17.6868, 83.2185),
    "visakhapatnam": (17.6868, 83.2185),
    "rajahmundry": (17.0005, 81.7780),
    "tirupati": (13.6288, 79.4192),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "nellore": (14.6819, 79.9864),
}


class UnknownTool(Exception):
    def __init__(self, name: str):
        super().__init__(f"unknown tool: {name}")
        self.name = name


class InvalidArguments(Exception):
    pass


class OriginNotFound(Exception):
    pass


@dataclass(frozen=True)
class Parameter:
    name: str
    kind: str
    description: str = ""
    required: bool = True
    pattern: str | None = None
    minimum: float | None = None
    maximum: float | None = None
    enum: tuple[str, ...] | None = None


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: tuple[Parameter, ...]
    operation: Operation
    statement: str

    def input_schema(self) -> dict[str, Any]:
        properties: dict[str, Any] = {}
        required: list[str] = []
        for parameter in self.parameters:
            json_type = {"string": "string", "integer": "integer", "number": "number"}[
                parameter.kind
            ]
            spec: dict[str, Any] = {"type": json_type, "description": parameter.description}
            if parameter.pattern:
                spec["pattern"] = parameter.pattern
            if parameter.minimum is not None:
                spec["minimum"] = parameter.minimum
            if parameter.maximum is not None:
                spec["maximum"] = parameter.maximum
            if parameter.enum:
                spec["enum"] = list(parameter.enum)
            properties[parameter.name] = spec
            if parameter.required:
                required.append(parameter.name)
        return {"type": "object", "properties": properties, "required": required}


TOOLS: dict[str, ToolSpec] = {
    "find_available_warehouse": ToolSpec(
        name="find_available_warehouse",
        description=(
            "Locate the nearest warehouse that can supply a requested quantity of a "
            "product for a given origin city. Read-only. Returns quantity, distance and "
            "freshness as computed by the governed backend."
        ),
        parameters=(
            Parameter(
                "product_id",
                "string",
                "Product identifier.",
                pattern=PRODUCT_ID_PATTERN.pattern,
            ),
            Parameter("origin_city", "string", "City the stock must be reachable from."),
            Parameter(
                "required_qty",
                "integer",
                "Units required.",
                minimum=1,
                maximum=MAX_REQUIRED_QTY,
            ),
            Parameter(
                "row_limit",
                "integer",
                "Maximum candidate warehouses to return.",
                required=False,
                minimum=1,
                maximum=50,
            ),
        ),
        operation=Operation(
            name="inventory.find_available_warehouse",
            action="find_available_warehouse",
            resource="sales.gold.inventory_position",
            required_role="sales_agent",
            scope_claim="regions",
        ),
        statement="find_available_warehouse",
    ),
    "get_product": ToolSpec(
        name="get_product",
        description=(
            "Fetch a product master record. Commercial fields are masked unless the "
            "caller is Finance."
        ),
        parameters=(
            Parameter(
                "product_id",
                "string",
                "Product identifier.",
                pattern=PRODUCT_ID_PATTERN.pattern,
            ),
        ),
        operation=Operation(
            name="product.get",
            action="get_product",
            resource="sales.gold.product_master",
        ),
        statement="get_product",
    ),
    "list_warehouses": ToolSpec(
        name="list_warehouses",
        description="List warehouses inside the caller's authorised regions.",
        parameters=(),
        operation=Operation(
            name="warehouse.list",
            action="list_warehouses",
            resource="sales.gold.warehouse_master",
            scope_claim="regions",
        ),
        statement="list_warehouses",
    ),
}


@dataclass(frozen=True)
class ToolResult:
    tool: str
    ok: bool
    data: dict[str, Any]
    decision: Decision


def validate_arguments(spec: ToolSpec, arguments: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        raise InvalidArguments("arguments must be an object")
    known = {parameter.name for parameter in spec.parameters}
    unknown = set(arguments) - known
    if unknown:
        raise InvalidArguments(f"unexpected argument(s): {sorted(unknown)}")

    cleaned: dict[str, Any] = {}
    for parameter in spec.parameters:
        if parameter.name not in arguments:
            if parameter.required:
                raise InvalidArguments(f"missing required argument {parameter.name!r}")
            continue
        value = arguments[parameter.name]
        if parameter.kind in {"integer", "number"}:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise InvalidArguments(f"{parameter.name} must be a number")
            if parameter.kind == "integer" and float(value) != int(value):
                raise InvalidArguments(f"{parameter.name} must be a whole number")
            value = int(value) if parameter.kind == "integer" else float(value)
            if parameter.minimum is not None and value < parameter.minimum:
                raise InvalidArguments(f"{parameter.name} must be >= {parameter.minimum}")
            if parameter.maximum is not None and value > parameter.maximum:
                raise InvalidArguments(f"{parameter.name} must be <= {parameter.maximum}")
        else:
            if not isinstance(value, str):
                raise InvalidArguments(f"{parameter.name} must be a string")
            value = value.strip()
            if not value:
                raise InvalidArguments(f"{parameter.name} must not be empty")
            if parameter.pattern and not re.fullmatch(parameter.pattern, value):
                raise InvalidArguments(f"{parameter.name} has an unacceptable format")
            if parameter.enum and value not in parameter.enum:
                raise InvalidArguments(f"{parameter.name} must be one of {parameter.enum}")
        cleaned[parameter.name] = value
    return cleaned


class ToolExecutor:
    def __init__(self, catalog: Catalog, policy: PolicyEngine, audit: AuditLog):
        self.catalog = catalog
        self.policy = policy
        self.audit = audit

    def spec(self, name: str) -> ToolSpec:
        try:
            return TOOLS[name]
        except KeyError as exc:
            raise UnknownTool(name) from exc

    def execute(self, name: str, identity: Identity, arguments: dict[str, Any]) -> ToolResult:
        spec = self.spec(name)
        cleaned = validate_arguments(spec, arguments)

        decision = self.policy.authorize(identity, spec.operation, Boundary.AGENT)
        self.audit.record(decision, detail=f"tool={name} args={sorted(cleaned)}")
        if not decision.allowed:
            raise PolicyDenied(decision)

        if name == "find_available_warehouse":
            data = self._find_available_warehouse(identity, cleaned)
        elif name == "get_product":
            data = self._get_product(identity, cleaned)
        else:
            data = self._list_warehouses(identity, cleaned)

        return ToolResult(tool=name, ok=True, data=data, decision=decision)

    def _find_available_warehouse(self, identity: Identity, args: dict[str, Any]) -> dict[str, Any]:
        origin_city = args["origin_city"].lower()
        if origin_city not in GEOCODES:
            raise OriginNotFound(
                f"no geocode for {args['origin_city']!r}; known cities: {sorted(GEOCODES)}"
            )
        origin_lat, origin_lon = GEOCODES[origin_city]
        origin_label = args["origin_city"].strip().title()
        required_qty = args["required_qty"]
        row_limit = args.get("row_limit", DEFAULT_ROW_LIMIT)

        rows = self.catalog.execute(
            "find_available_warehouse",
            identity,
            {
                "product_id": args["product_id"],
                "required_qty": required_qty,
                "origin_lat": origin_lat,
                "origin_lon": origin_lon,
                "fresh_before": fresh_before(),
                "row_limit": row_limit,
            },
        )

        fulfilling = [r for r in rows if r["can_supply"] and r["is_fresh"]]
        unconfirmed = [r for r in rows if r["can_supply"] and not r["is_fresh"]]
        insufficient = [r for r in rows if not r["can_supply"]]

        selected = fulfilling[0] if fulfilling else None
        if selected is not None:
            status = "found"
        elif unconfirmed:
            status = "found_unconfirmed"
        elif insufficient:
            status = "insufficient_stock"
        else:
            status = "out_of_scope"

        return {
            "product_id": args["product_id"],
            "requested_qty": required_qty,
            "origin": {"city": origin_label, "lat": origin_lat, "lon": origin_lon},
            "status": status,
            "warehouse": self._render(selected, required_qty) if selected else None,
            "unconfirmed_candidates": [self._render(r, required_qty) for r in unconfirmed],
            "insufficient_candidates": [self._render(r, required_qty) for r in insufficient],
            "freshness_cutoff": fresh_before(),
            "confirmed": selected is not None,
            "candidates_examined": len(rows),
        }

    def _get_product(self, identity: Identity, args: dict[str, Any]) -> dict[str, Any]:
        rows = self.catalog.execute("get_product", identity, {"product_id": args["product_id"]})
        return {"product": rows[0] if rows else None, "found": bool(rows)}

    def _list_warehouses(self, identity: Identity, args: dict[str, Any]) -> dict[str, Any]:
        rows = self.catalog.execute("list_warehouses", identity, {})
        return {"warehouses": rows, "count": len(rows)}

    def _render(self, row: dict[str, Any], required_qty: int) -> dict[str, Any]:
        return {
            "warehouse_id": row["warehouse_id"],
            "warehouse_name": row["warehouse_name"],
            "city": row["city"],
            "region": row["region"],
            "available_qty": row["available_qty"],
            "distance_km": row["distance_km"],
            "freshness_ts": row["freshness_ts"],
            "is_fresh": bool(row["is_fresh"]),
            "can_supply": bool(row["can_supply"]),
            "meets_required_qty": row["available_qty"] >= required_qty,
        }
