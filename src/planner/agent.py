"""Tool-calling agent.

The model chooses which approved tool to call and how to phrase the answer. Every
authority check, every quantity and every permission decision stays in the backend.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from planner.catalog import AccessDenied, CatalogError
from planner.identity import Identity
from planner.llm import LLM, SYSTEM_PROMPT, ToolCall, tool_catalog
from planner.policy import AuditLog, PolicyDenied
from planner.tools import InvalidArguments, OriginNotFound, ToolExecutor, UnknownTool

_ISO_TIMESTAMP = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}Z)?\b")
_CLOCK_TIME = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
_QUANTITY = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")


@dataclass
class GuardReport:
    status: str
    violations: list[dict[str, Any]] = field(default_factory=list)
    extracted: list[float] = field(default_factory=list)
    authoritative: list[float] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "violations": self.violations,
            "extracted": self.extracted,
            "authoritative": self.authoritative,
        }


def _authoritative_numbers(payload: dict[str, Any]) -> list[float]:
    numbers: list[float] = []

    def collect(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in {
                    "available_qty",
                    "requested_qty",
                    "distance_km",
                    "required_qty",
                    "cost_price",
                }:
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        numbers.append(float(value))
                else:
                    collect(value)
        elif isinstance(node, list):
            for item in node:
                collect(item)

    collect(payload)
    return numbers


def _extract_quantities(text: str) -> list[float]:
    scrubbed = _ISO_TIMESTAMP.sub(" ", text)
    scrubbed = _CLOCK_TIME.sub(" ", scrubbed)
    values = []
    for match in _QUANTITY.finditer(scrubbed):
        raw = match.group(0).replace(",", "")
        try:
            values.append(float(raw))
        except ValueError:
            continue
    return values


def _matches(candidate: float, authoritative: list[float]) -> bool:
    for value in authoritative:
        if candidate == value:
            return True
        tolerance = max(0.5, abs(value) * 0.01)
        if abs(candidate - value) <= tolerance:
            return True
    return False


class NumericGuard:
    """Verifies that every figure in generated text is traceable to the tool result."""

    def check(
        self, text: str, payload: dict[str, Any] | list[dict[str, Any]] | None
    ) -> GuardReport:
        extracted = _extract_quantities(text)
        if not payload:
            if not extracted:
                return GuardReport(status="ok")
            return GuardReport(status="ungrounded", extracted=extracted)

        evidence = payload if isinstance(payload, list) else [payload]
        authoritative: list[float] = []
        for item in evidence:
            if "error" not in item:
                authoritative.extend(_authoritative_numbers(item))
        violations = [
            {"value": value, "nearest": self._nearest(value, authoritative)}
            for value in extracted
            if not _matches(value, authoritative)
        ]
        if violations:
            return GuardReport(
                status="mismatch",
                violations=violations,
                extracted=extracted,
                authoritative=authoritative,
            )
        return GuardReport(status="ok", extracted=extracted, authoritative=authoritative)

    @staticmethod
    def _nearest(value: float, authoritative: list[float]) -> float | None:
        if not authoritative:
            return None
        return min(authoritative, key=lambda other: abs(other - value))


def render_tool_error(payload: dict[str, Any]) -> str:
    rule = payload.get("rule_id")
    if rule:
        head = f"The backend policy refused this request ({rule})."
    else:
        head = "The backend could not complete this request."
    return f"{head} {payload.get('error', 'no detail available')}"


def render_from_payload(payload: dict[str, Any]) -> str:
    status = payload.get("status")
    qty = int(payload["requested_qty"])
    product = payload["product_id"]
    origin = payload["origin"]["city"]

    if status == "found":
        warehouse = payload["warehouse"]
        return (
            f"{warehouse['city']} can supply {qty} units of {product}. "
            f"{warehouse['warehouse_name']} has {warehouse['available_qty']} units available "
            f"at {warehouse['distance_km']} km from {origin}, confirmed against data "
            f"current as of {warehouse['freshness_ts']}."
        )
    if status == "found_unconfirmed":
        candidate = payload["unconfirmed_candidates"][0]
        return (
            f"The only warehouse with {qty} units of {product} is {candidate['city']} at "
            f"{candidate['distance_km']} km, holding {candidate['available_qty']} units, but "
            f"the figure dates from {candidate['freshness_ts']} and is therefore unconfirmed."
        )
    if status == "insufficient_stock":
        nearest = payload["insufficient_candidates"][0]
        return (
            f"No warehouse in your authorised region holds {qty} units of {product}. "
            f"The nearest, {nearest['city']}, has {nearest['available_qty']} units."
        )
    return f"No warehouse in your authorised region stocks {product}."


@dataclass
class AgentAnswer:
    question: str
    answer: str
    answer_source: str
    grounded: bool
    guard: dict[str, Any]
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    tool_results: list[dict[str, Any]] = field(default_factory=list)
    policy: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "answer": self.answer,
            "answer_source": self.answer_source,
            "grounded": self.grounded,
            "guard": self.guard,
            "tool_calls": self.tool_calls,
            "tool_results": self.tool_results,
            "policy": self.policy,
            "usage": self.usage,
        }


class Agent:
    def __init__(self, llm: LLM, executor: ToolExecutor, audit: AuditLog, max_steps: int = 4):
        self.llm = llm
        self.executor = executor
        self.audit = audit
        self.max_steps = max_steps
        self.guard = NumericGuard()

    def ask(self, identity: Identity, question: str) -> AgentAnswer:
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ]
        tool_calls: list[dict[str, Any]] = []
        tool_results: list[dict[str, Any]] = []
        usage = {"prompt_tokens": 0, "completion_tokens": 0}
        evidence: list[dict[str, Any]] = []
        last_payload: dict[str, Any] | None = None
        final_text = ""
        tools = tool_catalog()

        for _ in range(self.max_steps):
            response = self.llm.complete(messages, tools=tools)
            usage["prompt_tokens"] += response.usage["prompt_tokens"]
            usage["completion_tokens"] += response.usage["completion_tokens"]

            if not response.tool_calls:
                final_text = response.text
                break

            messages.append(
                {
                    "role": "assistant",
                    "content": response.text or "",
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": json.dumps(call.arguments),
                            },
                        }
                        for call in response.tool_calls
                    ],
                }
            )
            for call in response.tool_calls:
                tool_calls.append({"id": call.id, "name": call.name, "arguments": call.arguments})
                content, result_payload = self._run_tool(identity, call)
                if result_payload is not None:
                    last_payload = result_payload
                    if "error" not in result_payload:
                        evidence.append(result_payload)
                tool_results.append(
                    {
                        "name": call.name,
                        "denied": bool(result_payload and "error" in result_payload),
                        "result": result_payload,
                    }
                )
                messages.append(
                    {"role": "tool", "tool_call_id": call.id, "name": call.name, "content": content}
                )

        if last_payload and "error" in last_payload:
            report = GuardReport(status="ok")
            answer, source = render_tool_error(last_payload), "backend_template"
        else:
            report = self.guard.check(final_text, evidence or None)
            if report.status == "ok":
                answer, source = final_text, "llm"
            elif report.status == "mismatch":
                answer, source = render_from_payload(evidence[-1]), "backend_template"
            else:
                answer, source = (
                    "I could not verify that figure against a governed data source, so I "
                    "am not going to quote it.",
                    "backend_template",
                )

        return AgentAnswer(
            question=question,
            answer=answer,
            answer_source=source,
            grounded=bool(evidence),
            guard=report.as_dict(),
            tool_calls=tool_calls,
            tool_results=tool_results,
            policy=[
                entry for entry in self.audit.entries if entry["principal"] == identity.user_id
            ],
            usage=usage,
        )

    def _run_tool(self, identity: Identity, call: ToolCall) -> tuple[str, dict[str, Any] | None]:
        try:
            result = self.executor.execute(call.name, identity, call.arguments)
            return json.dumps(result.data), result.data
        except PolicyDenied as exc:
            payload = {
                "error": exc.decision.reason,
                "rule_id": exc.decision.rule_id,
                "denied": True,
            }
            return json.dumps(payload), payload
        except (UnknownTool, InvalidArguments, OriginNotFound, AccessDenied, CatalogError) as exc:
            payload = {"error": str(exc), "denied": False}
            return json.dumps(payload), payload
