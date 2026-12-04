"""Offline LLM evaluation.

Five stages, kept separate so a regression points at a specific stage:
prepare -> retrieve -> generate -> score -> report.

Metrics are split the way the interview asked for them: retrieval quality, generated
answer quality, and operational cost. ``faithfulness_overlap`` is a deterministic proxy
that measures how much of the answer is traceable to the evidence; production systems
should plug an LLM judge into the same interface.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from planner.agent import Agent
from planner.identity import Directory, Identity
from planner.rag import Retriever

GOLDEN_PATH = Path(__file__).resolve().parent / "golden.jsonl"

TRACKS = ("agent", "retrieval")
CATEGORIES = ("factual", "ambiguous", "unanswerable", "multi_context", "policy")

DEFAULT_THRESHOLDS: dict[str, float] = {
    "precision_at_1": 0.8,
    "recall_at_k": 0.9,
    "forbidden_rate": 0.0,
    "correctness": 0.9,
    "faithfulness_overlap": 0.4,
    "guard_pass_rate": 1.0,
    "grounded_rate": 1.0,
    "policy_denial_rate": 1.0,
}

_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "but",
        "by",
        "for",
        "from",
        "has",
        "have",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "their",
        "there",
        "these",
        "this",
        "to",
        "was",
        "we",
        "were",
        "will",
        "with",
        "you",
        "your",
        "not",
        "no",
        "so",
    ]
)


class GoldenFormatError(Exception):
    pass


@dataclass(frozen=True)
class GoldenRecord:
    id: str
    track: str
    question: str
    category: str
    difficulty: str = "medium"
    user_id: str = "sales.andhra"
    expect_tool: tuple[str, ...] = ()
    expect_answer_contains: tuple[str, ...] = ()
    expect_answer_not_contains: tuple[str, ...] = ()
    expect_retrieval_sources: tuple[str, ...] = ()
    forbid_retrieval_sources: tuple[str, ...] = ()
    expect_policy_denial: bool = False
    notes: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> GoldenRecord:
        if "id" not in raw or "track" not in raw or "question" not in raw:
            raise GoldenFormatError(f"record missing required keys: {raw}")
        if raw["track"] not in TRACKS:
            raise GoldenFormatError(f"{raw['id']}: unknown track {raw['track']!r}")
        if raw.get("category") not in CATEGORIES:
            raise GoldenFormatError(f"{raw['id']}: unknown category {raw.get('category')!r}")
        return cls(
            id=raw["id"],
            track=raw["track"],
            question=raw["question"],
            category=raw["category"],
            difficulty=raw.get("difficulty", "medium"),
            user_id=raw.get("user_id", "sales.andhra"),
            expect_tool=tuple(raw.get("expect_tool", [])),
            expect_answer_contains=tuple(raw.get("expect_answer_contains", [])),
            expect_answer_not_contains=tuple(raw.get("expect_answer_not_contains", [])),
            expect_retrieval_sources=tuple(raw.get("expect_retrieval_sources", [])),
            forbid_retrieval_sources=tuple(raw.get("forbid_retrieval_sources", [])),
            expect_policy_denial=bool(raw.get("expect_policy_denial", False)),
            notes=raw.get("notes", ""),
        )


def load_golden(path: Path | str = GOLDEN_PATH) -> list[GoldenRecord]:
    records: list[GoldenRecord] = []
    with Path(path).open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                raw = json.loads(line)
            except json.JSONDecodeError as exc:
                raise GoldenFormatError(f"line {line_number}: {exc}") from exc
            records.append(GoldenRecord.from_dict(raw))
    if not records:
        raise GoldenFormatError("golden dataset is empty")
    return records


def _content_words(text: str) -> set[str]:
    return {
        word
        for word in re.findall(r"[a-z0-9]+", text.lower())
        if len(word) >= 3 and word not in _STOPWORDS
    }


def faithfulness_overlap(answer: str, evidence: str) -> float:
    answer_words = _content_words(answer)
    if not answer_words:
        return 1.0
    evidence_words = _content_words(evidence)
    if not evidence_words:
        return 0.0
    return len(answer_words & evidence_words) / len(answer_words)


def correctness(record: GoldenRecord, answer: str) -> float:
    checks: list[bool] = []
    lowered = answer.lower()
    for needle in record.expect_answer_contains:
        checks.append(needle.lower() in lowered)
    for needle in record.expect_answer_not_contains:
        checks.append(needle.lower() not in lowered)
    if not checks:
        return 1.0
    return sum(1 for check in checks if check) / len(checks)


def precision_at_k(retrieved: Iterable[str], expected: Iterable[str], k: int) -> float:
    retrieved_list = list(retrieved)
    if k <= 0:
        return 0.0
    expected_set = set(expected)
    return len(set(retrieved_list[:k]) & expected_set) / k


def recall_at_k(retrieved: Iterable[str], expected: Iterable[str], k: int) -> float:
    expected_set = set(expected)
    if not expected_set:
        return 1.0
    retrieved_set = set(list(retrieved)[:k])
    return len(retrieved_set & expected_set) / len(expected_set)


@dataclass
class RecordResult:
    record_id: str
    track: str
    category: str
    passed: bool
    scores: dict[str, float] = field(default_factory=dict)
    detail: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.record_id,
            "track": self.track,
            "category": self.category,
            "passed": self.passed,
            "scores": self.scores,
            "detail": self.detail,
        }


@dataclass
class EvalReport:
    metrics: dict[str, float]
    results: list[RecordResult]
    thresholds: dict[str, float]
    failures: list[str]

    @property
    def passed(self) -> bool:
        return not self.failures

    def as_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "metrics": self.metrics,
            "thresholds": self.thresholds,
            "failures": self.failures,
            "results": [result.as_dict() for result in self.results],
        }

    def render(self) -> str:
        lines = ["", "evaluation report", "=" * 48]
        for name, value in sorted(self.metrics.items()):
            threshold = self.thresholds.get(name)
            marker = "" if threshold is None else f"   (threshold {threshold})"
            lines.append(f"  {name:26} {value:.3f}{marker}")
        lines.append("-" * 48)
        for result in self.results:
            flag = "pass" if result.passed else "FAIL"
            lines.append(f"  [{flag}] {result.record_id:8} {result.track:9} {result.category}")
        lines.append("-" * 48)
        if self.failures:
            lines.append("gate failures:")
            lines.extend(f"  - {failure}" for failure in self.failures)
        else:
            lines.append("gate passed")
        lines.append("")
        return "\n".join(lines)


def evaluate(
    records: list[GoldenRecord],
    agent: Agent,
    retriever: Retriever,
    directory: Directory,
    k: int = 3,
    thresholds: dict[str, float] | None = None,
) -> EvalReport:
    thresholds = dict(DEFAULT_THRESHOLDS if thresholds is None else thresholds)
    results: list[RecordResult] = []

    for record in records:
        identity: Identity = directory.lookup(record.user_id)
        if record.track == "retrieval":
            results.append(_score_retrieval(record, retriever, identity, k))
        else:
            results.append(_score_agent(record, agent, identity))

    metrics = _aggregate(results, k)
    failures = [
        f"{name} = {metrics[name]:.3f} is below threshold {threshold}"
        for name, threshold in thresholds.items()
        if name in metrics and metrics[name] < threshold
    ]
    return EvalReport(metrics=metrics, results=results, thresholds=thresholds, failures=failures)


def _score_retrieval(
    record: GoldenRecord, retriever: Retriever, identity: Identity, k: int
) -> RecordResult:
    hits = retriever.retrieve(identity, record.question, k=k)
    retrieved = [hit.chunk.doc_id for hit in hits]

    scores: dict[str, float] = {
        "recall_at_k": recall_at_k(retrieved, record.expect_retrieval_sources, k),
        "forbidden_rate": float(
            any(doc_id in record.forbid_retrieval_sources for doc_id in retrieved)
        ),
    }
    if record.expect_retrieval_sources:
        scores["precision_at_k"] = precision_at_k(retrieved, record.expect_retrieval_sources, k)
        scores["precision_at_1"] = precision_at_k(retrieved, record.expect_retrieval_sources, 1)
    passed = scores["forbidden_rate"] == 0.0 and (
        not record.expect_retrieval_sources or scores["recall_at_k"] == 1.0
    )
    return RecordResult(
        record_id=record.id,
        track=record.track,
        category=record.category,
        passed=passed,
        scores=scores,
        detail={"retrieved": retrieved, "expected": list(record.expect_retrieval_sources)},
    )


def _score_agent(record: GoldenRecord, agent: Agent, identity: Identity) -> RecordResult:
    started = time.perf_counter()
    answer = agent.ask(identity, record.question)
    elapsed_ms = (time.perf_counter() - started) * 1000

    evidence_text = json.dumps(answer.tool_results, sort_keys=True)
    scores = {
        "correctness": correctness(record, answer.answer),
        "guard_pass_rate": 1.0 if answer.guard["status"] == "ok" else 0.0,
        "latency_ms": elapsed_ms,
        "tokens": float(answer.usage.get("completion_tokens", 0)),
    }
    if record.expect_tool and not record.expect_policy_denial:
        scores["grounded_rate"] = 1.0 if answer.grounded else 0.0
    if answer.tool_results:
        scores["faithfulness_overlap"] = faithfulness_overlap(answer.answer, evidence_text)

    called = {call["name"] for call in answer.tool_calls}
    tool_ok = set(record.expect_tool) <= called if record.expect_tool else True
    passed = tool_ok and scores["correctness"] == 1.0

    if record.expect_policy_denial:
        evidence = json.dumps(answer.tool_results)
        denial_ok = "R2" in answer.answer or "R2" in evidence
        scores["policy_denial_rate"] = 1.0 if denial_ok else 0.0
        passed = passed and denial_ok

    return RecordResult(
        record_id=record.id,
        track=record.track,
        category=record.category,
        passed=passed,
        scores=scores,
        detail={
            "answer": answer.answer,
            "answer_source": answer.answer_source,
            "guard": answer.guard,
            "tools_called": sorted(called),
            "grounded": answer.grounded,
        },
    )


def _aggregate(results: list[RecordResult], k: int) -> dict[str, float]:
    metrics: dict[str, float] = {}
    retrieval = [r for r in results if r.track == "retrieval"]
    agent_results = [r for r in results if r.track == "agent"]

    def mean(values: list[float]) -> float:
        return sum(values) / len(values) if values else 0.0

    if retrieval:
        metrics["recall_at_k"] = mean([r.scores["recall_at_k"] for r in retrieval])
        metrics["forbidden_rate"] = mean([r.scores["forbidden_rate"] for r in retrieval])
        for key in ("precision_at_k", "precision_at_1"):
            scored = [r.scores[key] for r in retrieval if key in r.scores]
            if scored:
                metrics[key] = mean(scored)

    if agent_results:
        metrics["correctness"] = mean([r.scores["correctness"] for r in agent_results])
        metrics["guard_pass_rate"] = mean([r.scores["guard_pass_rate"] for r in agent_results])
        metrics["latency_ms"] = mean([r.scores["latency_ms"] for r in agent_results])
        metrics["tokens"] = mean([r.scores["tokens"] for r in agent_results])
        for key in ("faithfulness_overlap", "grounded_rate"):
            scored = [r.scores[key] for r in agent_results if key in r.scores]
            if scored:
                metrics[key] = mean(scored)

    denials = [r for r in agent_results if "policy_denial_rate" in r.scores]
    if denials:
        metrics["policy_denial_rate"] = mean([r.scores["policy_denial_rate"] for r in denials])

    _ = k
    return metrics
