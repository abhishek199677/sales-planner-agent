"""LLM boundary. The model proposes; the backend decides."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from planner.tools import GEOCODES, TOOLS


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = "none"

    @property
    def usage(self) -> dict[str, int]:
        return {"prompt_tokens": self.prompt_tokens, "completion_tokens": self.completion_tokens}


class LLM(Protocol):
    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> LLMResponse: ...


SYSTEM_PROMPT = (
    "You are a read-only sales planning assistant. You must call "
    "find_available_warehouse before stating any quantity, distance or warehouse. "
    "Never compute arithmetic yourself. Never invent figures. Quote only values that "
    "appear in the tool result, exactly as they appear."
)


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class FakeLLM:
    """Deterministic offline model that plans tool use from the question's intent.

    ``corrupt=True`` deliberately alters a figure in the generated answer so the numeric
    guard can be shown to catch it. This is a test seam, not a production feature.
    """

    def __init__(self, corrupt: bool = False):
        self.corrupt = corrupt

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> LLMResponse:
        prompt = json.dumps(messages)
        question = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        results = _tool_results(messages)
        step = len(results) + 1

        if any("error" in payload for payload in results.values()):
            first_error = next(p for p in results.values() if "error" in p)
            text = f"I could not complete that request: {first_error['error']}"
            return LLMResponse(
                text=text,
                prompt_tokens=estimate_tokens(prompt),
                completion_tokens=estimate_tokens(text),
                model="fake-1",
            )

        if not results:
            wants_product, wants_stock = _intent(question)
            if wants_product:
                product_id = _extract_product(question)
                if product_id:
                    return self._propose(step, "get_product", {"product_id": product_id}, prompt)
            if wants_stock:
                request = parse_request(question)
                if request:
                    return self._propose(step, "find_available_warehouse", request, prompt)
            return LLMResponse(
                text=("I need a product, a quantity and an origin city before I can check stock."),
                prompt_tokens=estimate_tokens(prompt),
                completion_tokens=estimate_tokens(question),
                model="fake-1",
            )

        wants_product, wants_stock = _intent(question)
        if wants_product and "get_product" not in results:
            product_id = _extract_product(question)
            if product_id:
                return self._propose(step, "get_product", {"product_id": product_id}, prompt)
        if wants_stock and "find_available_warehouse" not in results:
            request = parse_request(question)
            if request:
                return self._propose(step, "find_available_warehouse", request, prompt)

        text = compose_answer(results, alter=self.corrupt)
        return LLMResponse(
            text=text,
            prompt_tokens=estimate_tokens(prompt),
            completion_tokens=estimate_tokens(text),
            model="fake-1",
        )

    @staticmethod
    def _propose(step: int, name: str, arguments: dict[str, Any], prompt: str) -> LLMResponse:
        return LLMResponse(
            tool_calls=[ToolCall(id=f"call_{step}", name=name, arguments=arguments)],
            prompt_tokens=estimate_tokens(prompt),
            completion_tokens=estimate_tokens(json.dumps(arguments)),
            model="fake-1",
        )


def _tool_results(messages: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for message in messages:
        if message.get("role") != "tool" or not message.get("name"):
            continue
        try:
            results[message["name"]] = json.loads(message["content"])
        except (ValueError, json.JSONDecodeError):
            continue
    return results


def _intent(question: str) -> tuple[bool, bool]:
    lowered = question.lower()
    wants_product = bool(re.search(r"\b(cost|price|category|description|master)\b", lowered))
    wants_stock = parse_request(question) is not None or bool(
        re.search(r"\b(stock|available|warehouse|supply|units?|qty|quantity|nearest)\b", lowered)
    )
    return wants_product, wants_stock


def _extract_product(question: str) -> str | None:
    match = re.search(r"product\s+([a-z0-9][a-z0-9._-]*)", question.lower())
    if not match:
        return None
    token = match.group(1).strip(".,;:!?").upper()
    return token if token.startswith("PROD") else f"PROD-{token}"


def parse_request(question: str) -> dict[str, Any] | None:
    lowered = question.lower()
    product = _extract_product(question)

    qty_match = re.search(r"(\d[\d,]*)\s*(?:units|unit|qty|pieces|nos|pcs)?", lowered)
    qty = int(qty_match.group(1).replace(",", "")) if qty_match else None

    origin = next((city for city in GEOCODES if re.search(rf"\b{city}\b", lowered)), None)

    if product is None or qty is None or origin is None:
        return None
    return {"product_id": product, "origin_city": origin, "required_qty": qty}


def compose_answer(results: dict[str, dict[str, Any]], alter: bool = False) -> str:
    parts: list[str] = []

    product = results.get("get_product")
    if product is not None:
        parts.append(_compose_product(product))

    inventory = results.get("find_available_warehouse")
    if inventory is not None and "error" not in inventory:
        parts.append(_compose_inventory(inventory, alter=alter))

    if not parts:
        return "I found no governed data to answer from."
    return " ".join(parts)


def _compose_product(payload: dict[str, Any]) -> str:
    if not payload.get("found"):
        return "That product is not in the master."
    record = payload["product"]
    line = f"{record['product_name']} ({record['product_id']}) is a {record['category']} item."
    cost = record.get("cost_price")
    if isinstance(cost, (int, float)):
        return f"{line} List price is {cost}."
    return f"{line} List price is not visible to your role."


def _compose_inventory(payload: dict[str, Any], alter: bool = False) -> str:
    status = payload.get("status")
    origin = payload["origin"]["city"]
    qty = int(payload["requested_qty"])
    product = payload["product_id"]

    if status == "found":
        warehouse = payload["warehouse"]
        available = warehouse["available_qty"]
        if alter:
            available = available + 7
        return (
            f"{warehouse['city']} can supply the {qty} units of {product} you need. "
            f"{warehouse['warehouse_name']} holds {available} units at "
            f"{warehouse['distance_km']} km from {origin}. "
            f"The figure is confirmed against data fresh to {warehouse['freshness_ts']}."
        )

    if status == "found_unconfirmed":
        candidate = payload["unconfirmed_candidates"][0]
        return (
            f"The nearest warehouse with enough stock is {candidate['city']} with "
            f"{candidate['available_qty']} units at {candidate['distance_km']} km, but the "
            f"data is stale (last seen {candidate['freshness_ts']}) so the quantity is "
            f"unconfirmed."
        )

    if status == "insufficient_stock":
        nearest = payload["insufficient_candidates"][0]
        return (
            f"No warehouse in your authorised region can supply {qty} units of {product}. "
            f"The closest, {nearest['city']}, holds only {nearest['available_qty']} units."
        )

    return (
        f"No warehouse in your authorised region stocks {product}, so I cannot offer an "
        f"option for {qty} units near {origin}."
    )


class OpenAIChatLLM:
    """Thin adapter over the OpenAI SDK. Only imported when a key is configured."""

    def __init__(self, model: str = "gpt-4o-mini", api_key: str | None = None):
        from openai import OpenAI

        self.client = OpenAI(api_key=api_key) if api_key else OpenAI()
        self.model = model

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {"model": self.model, "messages": messages}
        if tools:
            kwargs["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": spec["name"],
                        "description": spec["description"],
                        "parameters": spec["inputSchema"],
                    },
                }
                for spec in tools
            ]
        response = self.client.chat.completions.create(**kwargs)
        choice = response.choices[0]
        calls = [
            ToolCall(
                id=call.id or f"call_{index}",
                name=call.function.name,
                arguments=json.loads(call.function.arguments or "{}"),
            )
            for index, call in enumerate(choice.message.tool_calls or [])
        ]
        usage = response.usage
        return LLMResponse(
            text=choice.message.content or "",
            tool_calls=calls,
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
            model=response.model,
        )


def default_llm() -> LLM:
    import os

    if os.environ.get("OPENAI_API_KEY"):
        return OpenAIChatLLM()
    return FakeLLM()


def tool_catalog() -> list[dict[str, Any]]:
    return [
        {"name": spec.name, "description": spec.description, "inputSchema": spec.input_schema()}
        for spec in TOOLS.values()
    ]
