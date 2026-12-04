"""Deterministic backend policy: every decision is made here, never by the model."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from planner.identity import Identity


class Effect(StrEnum):
    READ = "read"
    WRITE = "write"
    DESTRUCTIVE = "destructive"


class Boundary(StrEnum):
    AGENT = "agent"
    SERVICE = "service"


_DESTRUCTIVE_VERBS = frozenset(
    {
        "delete",
        "purge",
        "destroy",
        "drop",
        "remove",
        "cancel",
        "void",
        "archive",
        "deactivate",
        "write_off",
        "writeoff",
        "erase",
        "terminate",
        "revoke",
    }
)
_WRITE_VERBS = frozenset(
    {
        "create",
        "update",
        "patch",
        "put",
        "post",
        "insert",
        "upsert",
        "merge",
        "approve",
        "reserve",
        "allocate",
        "ship",
        "transfer",
        "adjust",
        "set",
        "assign",
        "grant",
        "revoke_access",
    }
)
_READ_VERBS = frozenset(
    {"get", "list", "find", "search", "query", "read", "describe", "lookup", "fetch", "check"}
)


def classify_effect(action: str) -> Effect:
    """Classify by business effect, not by HTTP verb.

    A POST that cancels an order destroys data. A PATCH that redacts a field destroys
    data. The HTTP method alone is not a safe signal, so the action name is what decides.
    """
    normalised = action.strip().lower().replace("-", "_").replace(" ", "_")
    for verb in _DESTRUCTIVE_VERBS:
        if (
            normalised == verb
            or normalised.startswith(f"{verb}_")
            or normalised.endswith(f"_{verb}")
        ):
            return Effect.DESTRUCTIVE
    if normalised in _WRITE_VERBS or any(normalised.startswith(f"{v}_") for v in _WRITE_VERBS):
        return Effect.WRITE
    if normalised in _READ_VERBS or any(normalised.startswith(f"{v}_") for v in _READ_VERBS):
        return Effect.READ
    return Effect.WRITE


@dataclass(frozen=True)
class Operation:
    name: str
    action: str
    resource: str
    required_role: str | None = None
    scope_claim: str | None = None
    http_method: str = "POST"

    @property
    def effect(self) -> Effect:
        return classify_effect(self.action)


@dataclass(frozen=True)
class Decision:
    allowed: bool
    rule_id: str
    reason: str
    operation: str
    principal: str
    effect: Effect
    boundary: Boundary

    def as_dict(self) -> dict[str, object]:
        return {
            "allowed": self.allowed,
            "rule_id": self.rule_id,
            "reason": self.reason,
            "operation": self.operation,
            "principal": self.principal,
            "effect": str(self.effect),
            "boundary": str(self.boundary),
        }


class PolicyDenied(Exception):
    def __init__(self, decision: Decision):
        super().__init__(f"{decision.rule_id}: {decision.reason}")
        self.decision = decision


class PolicyEngine:
    """Rule order matters: the agent boundary is checked before anything else."""

    def authorize(self, identity: Identity, operation: Operation, boundary: Boundary) -> Decision:
        decision = self._evaluate(identity, operation, boundary)
        return decision

    def require(self, identity: Identity, operation: Operation, boundary: Boundary) -> Decision:
        decision = self.authorize(identity, operation, boundary)
        if not decision.allowed:
            raise PolicyDenied(decision)
        return decision

    def _evaluate(self, identity: Identity, operation: Operation, boundary: Boundary) -> Decision:
        effect = operation.effect
        principal = identity.user_id

        if boundary is Boundary.AGENT and effect is Effect.DESTRUCTIVE:
            return Decision(
                allowed=False,
                rule_id="R3",
                reason=(
                    "destructive capability is never granted through an AI interface, "
                    "regardless of the principal's privileges"
                ),
                operation=operation.name,
                principal=principal,
                effect=effect,
                boundary=boundary,
            )

        if boundary is Boundary.AGENT and effect is not Effect.READ:
            return Decision(
                allowed=False,
                rule_id="R1",
                reason=(
                    f"the agent boundary is read-only; {operation.action!r} has effect "
                    f"{effect.value!r} and must be invoked outside the AI interface"
                ),
                operation=operation.name,
                principal=principal,
                effect=effect,
                boundary=boundary,
            )

        if operation.required_role and not identity.has_role(operation.required_role):
            return Decision(
                allowed=False,
                rule_id="R2",
                reason=f"principal lacks required role {operation.required_role!r}",
                operation=operation.name,
                principal=principal,
                effect=effect,
                boundary=boundary,
            )

        if operation.scope_claim:
            scope = getattr(identity, operation.scope_claim, None)
            if not scope:
                return Decision(
                    allowed=False,
                    rule_id="R4",
                    reason=(
                        f"identity carries no {operation.scope_claim} scope; "
                        "an empty scope grants no rows rather than all rows"
                    ),
                    operation=operation.name,
                    principal=principal,
                    effect=effect,
                    boundary=boundary,
                )

        if effect is Effect.WRITE and not identity.can_edit:
            return Decision(
                allowed=False,
                rule_id="R5",
                reason="identity is not permitted to mutate enterprise data",
                operation=operation.name,
                principal=principal,
                effect=effect,
                boundary=boundary,
            )

        return Decision(
            allowed=True,
            rule_id="R0",
            reason="all policy checks passed",
            operation=operation.name,
            principal=principal,
            effect=effect,
            boundary=boundary,
        )


class AuditLog:
    def __init__(self) -> None:
        self._entries: list[dict[str, object]] = []

    def record(self, decision: Decision, detail: str = "") -> dict[str, object]:
        entry = decision.as_dict()
        entry["detail"] = detail
        entry["sequence"] = len(self._entries)
        self._entries.append(entry)
        return entry

    @property
    def entries(self) -> list[dict[str, object]]:
        return list(self._entries)

    def allowed(self) -> list[dict[str, object]]:
        return [e for e in self._entries if e["allowed"]]

    def rejected(self) -> list[dict[str, object]]:
        return [e for e in self._entries if not e["allowed"]]

    def clear(self) -> None:
        self._entries.clear()
