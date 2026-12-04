"""Exit test for M6: the offline evaluation harness and its regression gate."""

from __future__ import annotations

import json

import pytest

from planner.agent import Agent
from planner.evaluation import (
    DEFAULT_THRESHOLDS,
    GoldenFormatError,
    GoldenRecord,
    correctness,
    evaluate,
    faithfulness_overlap,
    load_golden,
    precision_at_k,
    recall_at_k,
)
from planner.llm import FakeLLM
from planner.rag import Retriever, default_documents


@pytest.fixture
def records():
    return load_golden()


def test_golden_dataset_covers_every_category(records):
    categories = {record.category for record in records}
    assert categories == {"factual", "ambiguous", "unanswerable", "multi_context", "policy"}
    assert {record.track for record in records} == {"agent", "retrieval"}
    assert len({record.id for record in records}) == len(records)


def test_malformed_records_are_rejected():
    with pytest.raises(GoldenFormatError):
        GoldenRecord.from_dict({"id": "x", "track": "nope", "question": "q", "category": "factual"})
    with pytest.raises(GoldenFormatError):
        GoldenRecord.from_dict({"id": "x", "track": "agent", "question": "q", "category": "nope"})
    with pytest.raises(GoldenFormatError):
        GoldenRecord.from_dict({"id": "x"})


def test_baseline_passes_the_gate(records, container, directory):
    agent = Agent(FakeLLM(), container.executor, container.audit)
    retriever = Retriever(default_documents())

    report = evaluate(records, agent, retriever, directory)

    assert report.passed, report.failures
    assert report.metrics["guard_pass_rate"] == 1.0
    assert report.metrics["forbidden_rate"] == 0.0
    assert report.metrics["precision_at_1"] >= DEFAULT_THRESHOLDS["precision_at_1"]
    assert report.metrics["correctness"] >= DEFAULT_THRESHOLDS["correctness"]


def test_gate_fails_when_a_metric_regresses(records, container, directory):
    agent = Agent(FakeLLM(), container.executor, container.audit)
    retriever = Retriever(default_documents())

    report = evaluate(records, agent, retriever, directory, thresholds={"correctness": 1.5})

    assert report.passed is False
    assert any("correctness" in failure for failure in report.failures)
    assert "gate passed" not in report.render()


def test_report_is_serialisable(records, container, directory):
    agent = Agent(FakeLLM(), container.executor, container.audit)
    retriever = Retriever(default_documents())
    report = evaluate(records, agent, retriever, directory)

    payload = json.loads(json.dumps(report.as_dict()))
    assert payload["passed"] is True
    assert len(payload["results"]) == len(records)


def test_metric_maths():
    assert precision_at_k(["a", "b", "c"], ["b"], 3) == pytest.approx(1 / 3)
    assert precision_at_k(["b", "a", "c"], ["b"], 1) == 1.0
    assert precision_at_k([], ["b"], 3) == 0.0
    assert recall_at_k(["a", "b", "c"], ["b"], 3) == 1.0
    assert recall_at_k(["a", "b"], ["b", "z"], 3) == 0.5
    assert recall_at_k(["a"], [], 3) == 1.0


def test_correctness_checks_both_directions():
    record = GoldenRecord(
        id="t",
        track="agent",
        question="q",
        category="factual",
        expect_answer_contains=("yes",),
        expect_answer_not_contains=("no",),
    )
    assert correctness(record, "yes, definitely") == 1.0
    assert correctness(record, "no way") == 0.0
    assert correctness(record, "yes but also no") == 0.5


def test_faithfulness_overlap_is_high_for_supported_answers_and_low_for_invented_ones():
    evidence = json.dumps({"warehouse": {"city": "Rajahmundry", "available_qty": 75}})
    supported = "Rajahmundry holds 75 units in the warehouse"
    invented = "Chennai warehouse has 480 units ready for dispatch tomorrow"
    assert faithfulness_overlap(supported, evidence) > faithfulness_overlap(invented, evidence)
    assert faithfulness_overlap("", evidence) == 1.0
    assert faithfulness_overlap("something", "") == 0.0


def test_corrupt_model_fails_the_guard_metric(records, container, directory):
    agent = Agent(FakeLLM(corrupt=True), container.executor, container.audit)
    retriever = Retriever(default_documents())

    report = evaluate(records, agent, retriever, directory)

    assert report.metrics["guard_pass_rate"] < 1.0
    assert any("guard_pass_rate" in failure for failure in report.failures)
