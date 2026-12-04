"""A minimal Unity Catalog simulator.

Permission enforcement happens *below* the agent rather than inside a prompt. This layer
guarantees three things the interview called for:

1. Access is checked against the caller's roles before a single row is read.
2. Column masks are applied on the way out, so a principal without finance rights never
   receives ``cost_price`` even if the SQL asked for it.
3. Row filters are expanded from identity claims as bound parameters, never as text, so a
   caller cannot widen their own scope by crafting input. A statement that touches a
   protected table is rejected at registration time unless it declares the filter.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from planner.identity import Identity

PRIVILEGES = frozenset({"SELECT", "INSERT", "UPDATE", "DELETE"})


class CatalogError(Exception):
    pass


class AccessDenied(CatalogError):
    def __init__(self, principal: str, table: str, privilege: str, reason: str):
        super().__init__(f"{principal} denied {privilege} on {table}: {reason}")
        self.principal = principal
        self.table = table
        self.privilege = privilege
        self.reason = reason


class StatementNotFound(CatalogError):
    pass


class UnknownTable(CatalogError):
    pass


class MissingRowFilter(CatalogError):
    pass


@dataclass(frozen=True, order=True)
class TableRef:
    catalog: str
    schema: str
    name: str

    @property
    def fqn(self) -> str:
        return f"{self.catalog}.{self.schema}.{self.name}"

    def __str__(self) -> str:
        return self.fqn


@dataclass(frozen=True)
class ColumnMask:
    column: str
    policy: str = "redact"
    placeholder: str = "***REDACTED***"
    visible_to: frozenset[str] | None = None


@dataclass(frozen=True)
class RowFilter:
    column: str
    claim: str


@dataclass
class TableSpec:
    ref: TableRef
    columns: tuple[str, ...]
    masks: dict[str, ColumnMask] = field(default_factory=dict)
    row_filters: tuple[RowFilter, ...] = ()


@dataclass(frozen=True)
class Statement:
    """Predefined parameterised SQL.

    ``{p:name}`` binds a caller-supplied value. ``{row_filter:claim}`` binds values from
    the caller's identity claims. Both become ``?`` placeholders; neither is ever text.
    """

    name: str
    sql: str
    tables: tuple[TableRef, ...]
    privilege: str = "SELECT"


_PLACEHOLDER = re.compile(r"\{(?:p:(?P<param>\w+)|row_filter:(?P<claim>\w+))\}")


class Catalog:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self._tables: dict[str, TableSpec] = {}
        self._grants: dict[tuple[str, str], set[str]] = {}
        self._statements: dict[str, Statement] = {}

    def register_table(self, spec: TableSpec) -> None:
        self._tables[spec.ref.fqn] = spec

    def grant(self, role: str, table: TableRef, privileges: Iterable[str]) -> None:
        privileges = set(privileges)
        unknown = privileges - PRIVILEGES
        if unknown:
            raise CatalogError(f"unknown privileges: {sorted(unknown)}")
        self._grants.setdefault((role, table.fqn), set()).update(privileges)

    def register_statement(self, statement: Statement) -> None:
        declared: set[str] = set()
        for ref in statement.tables:
            if ref.fqn not in self._tables:
                raise UnknownTable(f"{statement.name} references unregistered {ref}")
            for row_filter in self._tables[ref.fqn].row_filters:
                declared.add(row_filter.claim)
        used = {m.group("claim") for m in _PLACEHOLDER.finditer(statement.sql) if m.group("claim")}
        missing = declared - used
        if missing:
            raise MissingRowFilter(
                f"{statement.name} touches a table protected by row filter(s) "
                f"{sorted(missing)} but does not declare them"
            )
        self._statements[statement.name] = statement

    def statement(self, name: str) -> Statement:
        try:
            return self._statements[name]
        except KeyError as exc:
            raise StatementNotFound(name) from exc

    def has_privilege(self, role: str, table: TableRef, privilege: str) -> bool:
        return privilege in self._grants.get((role, table.fqn), set())

    def authorize(self, roles: Iterable[str], table: TableRef, privilege: str) -> None:
        roles = list(roles)
        if table.fqn not in self._tables:
            raise UnknownTable(table.fqn)
        if privilege not in PRIVILEGES:
            raise CatalogError(f"unknown privilege {privilege}")
        if not any(self.has_privilege(role, table, privilege) for role in roles):
            raise AccessDenied(
                ",".join(roles) or "<anonymous>",
                table.fqn,
                privilege,
                "no granted role holds this privilege",
            )

    def roles_with_grants(self) -> list[str]:
        return sorted({role for role, _ in self._grants})

    def describe(self) -> list[dict[str, object]]:
        return [
            {
                "table": spec.ref.fqn,
                "columns": list(spec.columns),
                "masked_columns": [
                    {
                        "column": mask.column,
                        "policy": mask.policy,
                        "visible_to": sorted(mask.visible_to) if mask.visible_to else None,
                    }
                    for mask in spec.masks.values()
                ],
                "row_filters": [
                    {"column": rf.column, "claim": rf.claim} for rf in spec.row_filters
                ],
            }
            for spec in self._tables.values()
        ]

    def visible_columns(self, roles: Iterable[str], table: TableRef) -> list[str]:
        roles = set(roles)
        spec = self._tables[table.fqn]
        visible = []
        for column in spec.columns:
            mask = spec.masks.get(column)
            if mask is None or mask.visible_to is not None and roles & set(mask.visible_to):
                visible.append(column)
        return visible

    def execute(
        self,
        statement_name: str,
        identity: Identity,
        params: dict[str, object],
    ) -> list[dict[str, object]]:
        statement = self.statement(statement_name)
        for ref in statement.tables:
            self.authorize(identity.roles, ref, statement.privilege)

        sql, values = self._render(statement, params, identity.claims)
        rows = [dict(row) for row in self.conn.execute(sql, values).fetchall()]
        return [self._apply_masks(statement, identity, row) for row in rows]

    def _render(
        self,
        statement: Statement,
        params: dict[str, object],
        claims: dict[str, tuple[object, ...]],
    ) -> tuple[str, list[object]]:
        values: list[object] = []

        def replace(match: re.Match[str]) -> str:
            if match.group("param"):
                key = match.group("param")
                if key not in params:
                    raise CatalogError(f"missing parameter {key!r} for {statement.name}")
                values.append(params[key])
                return "?"
            scope = claims.get(match.group("claim"), ())
            if not scope:
                values.append(None)
                return "?"
            values.extend(scope)
            return ",".join("?" for _ in scope)

        return _PLACEHOLDER.sub(replace, statement.sql), values

    def _apply_masks(
        self, statement: Statement, identity: Identity, row: dict[str, object]
    ) -> dict[str, object]:
        masked = dict(row)
        roles = set(identity.roles)
        for ref in statement.tables:
            spec = self._tables.get(ref.fqn)
            if spec is None:
                continue
            for column, mask in spec.masks.items():
                if column not in masked:
                    continue
                if mask.visible_to is not None and roles & set(mask.visible_to):
                    continue
                if mask.policy == "drop":
                    masked.pop(column, None)
                else:
                    masked[column] = mask.placeholder
        return masked
