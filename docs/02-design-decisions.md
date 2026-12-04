# Design decisions

Each entry records a decision, the reason, and what would make us reverse it.

---

## ADR-001 — The LLM is a decision-making component, not a trusted executor

**Decision.** The model proposes which approved tool to call and how to phrase the
answer. It never receives credentials, never sees raw tables, never runs arbitrary SQL,
never computes a quantity, and never decides whether it is allowed to act.

**Reason.** Quoted directly from the interview: the candidate's answer the CTO engaged
with most was "I would treat the LLM as a decision-making component, not a trusted
executor." Every control in this codebase is designed so it holds even if the model
cooperates fully with a hostile instruction.

**Reversal trigger.** None that keeps the system safe. A model with a strong safety
record still gets the same boundaries; the boundary is a property of the system, not of
the model.

---

## ADR-002 — The agent boundary is read-only

**Decision.** Rules `R1` and `R3`: no operation with a `write` or `destructive` effect
may execute at the agent boundary. `R3` is checked first and applies even to an
administrator.

**Reason.** The CTO's words: "Even an administrator should not automatically have
destructive capabilities through an AI interface." Giving an admin blanket destructive
rights through a chat box converts a permission mistake into an irreversible one, and
removes the second pair of eyes that a separate, audited admin tool would provide.

**Reversal trigger.** A human-in-the-flow approval step that is itself outside the model's
control — for example a signed approval token issued by a separate system — could justify
allowing *approved* writes. Unsupervised writes at the agent boundary never.

---

## ADR-003 — Destructive means business effect, not HTTP verb

**Decision.** `classify_effect()` inspects the *action name*. `cancel_order` and
`delete_account` are destructive regardless of whether they arrive as `POST`, `PATCH` or
`DELETE`. `create_order` is a write, `find_available_warehouse` is a read.

**Reason.** Explicit requirement from the interview: "Destructive operations must be
identified by business effect, not only HTTP DELETE, because POST and PATCH may also
change data." REST conventions do not map cleanly onto harm — `POST /orders/{id}/cancel`
is a `POST`.

**Reversal trigger.** A verified classification table maintained by the platform team
would be preferable to keyword matching. The current heuristic is deliberately
conservative: unknown actions fall through to `write`, which the agent boundary then
refuses.

---

## ADR-004 — Row scope comes from identity claims; empty means none

**Decision.** Region scope is injected by the catalog from the caller's identity as bound
parameters. An identity with no regions receives zero rows.

**Reason.** The default failure mode of a permission filter is inverted: `WHERE region IN
()` is invalid SQL, and the tempting fix — drop the clause when the list is empty — turns
an empty scope into a wildcard. Treating empty as deny is the only safe reading of "this
user has no territory."

**Reversal trigger.** Nothing. An empty scope must never mean all scopes.

---

## ADR-005 — Column masking lives below the agent

**Decision.** `cost_price` and `supplier_id` are masked in the catalog on the way out,
conditional on the caller's roles, independent of what the SQL requested.

**Reason.** Masking in the prompt ("do not reveal cost price") is a request, not a
control. Masking in the data layer is a control, because it also covers a developer
writing an ad-hoc query, a future endpoint, and a model that ignores instructions.

**Reversal trigger.** Nothing while the requirement stands. Masking in the serving layer
is strictly stronger than masking in the prompt.

---

## ADR-006 — Availability and distance are computed deterministically

**Decision.** ATP and distance ranking happen in SQL (`haversine_km` is a registered
deterministic function). The model does no arithmetic.

**Reason.** The CTO asked "how do you ensure the numbers were correct?" and the accepted
answer was to compute them in SQL or a business service rather than in the model. A
language model asked to subtract 40 from 100 will sometimes answer 60, and will do so
confidently, in prose, to a customer.

**Reversal trigger.** Nothing. Even if a model could do the arithmetic reliably, doing it
elsewhere costs nothing and removes an entire failure class.

---

## ADR-007 — Freshness is the least fresh input, not the most recent

**Decision.** `freshness_ts = min(stock_ts, reservation_ts, order_ts)`.

**Reason.** `max()` — the obvious choice, and the one this project used initially — lets a
recent reservation make a 20-day-old stock count look current. The position is only as
trustworthy as its weakest input. This was caught by a failing test, not by review.

**Reversal trigger.** A business rule that says reservation movement alone revalidates a
stock count. That rule would need to be stated and signed off, not assumed.

---

## ADR-008 — A numeric guard verifies every figure in the answer

**Decision.** After composition, `NumericGuard` extracts every quantity from the prose
(timestamps and clock times excluded) and checks each against the figures in the tool
results, with a rounding tolerance. On any mismatch the backend template replaces the
prose entirely.

**Reason.** The model already had the right numbers and wrote the wrong ones in the
sentence. That is the specific failure the CTO was pointing at when he said the LLM must
not alter numbers. `tests/test_agent.py` drives a model that deliberately adds 7 to the
quantity and asserts the customer never sees 82.

**Reversal trigger.** A guard with claim-level grounding (an LLM judge returning a
structured verdict per claim) would be a strict improvement. Replacing the guard with
trust in the model is not.

---

## ADR-009 — SQLite stands in for Databricks; the substitution rule

**Decision.** The medallion layers, the governed views and the deterministic SQL run on
SQLite. `pyspark` is an optional extra, not a dependency.

**Reason.** This machine has no Java runtime, and the point of the project is the
permission and determinism model, not the execution engine. The SQL is written so it
translates directly to a Databricks SQL warehouse: the layer boundaries, the view names,
the grants and the parameter binding are the transferable parts.

**Reversal trigger.** A Databricks workspace. Then `src/planner/data/medallion.py`
becomes a Spark job and `src/planner/registry.py` becomes real Unity Catalog grants —
the tests should not need to change.

---

## ADR-010 — Offline evaluation with a deterministic model

**Decision.** The default model is `FakeLLM`, which plans tool use from the question's
intent. `OpenAIChatLLM` is used only when `OPENAI_API_KEY` is set. The gate runs offline.

**Reason.** A regression gate that needs a network call and a spend is a gate people
skip. The deterministic model makes the baseline reproducible, which is what makes a
metric movement meaningful. It is explicitly *not* a claim that the model is good — see
`docs/05-learning-log.md` for the gaps it exposes.

**Reversal trigger.** Running the same golden set against a real model in CI as a second,
non-blocking job. The offline gate stays, because it catches code regressions rather than
model regressions.
