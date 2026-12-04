# Learning log

The standard the CTO set: try extensively, analyse the results, then request guidance —
with evidence.

> His illustrative example was an engineer testing 100 commands, finding 60 successful and
> 40 unsuccessful, analysing the results and then requesting guidance. He would value that
> evidence-based approach.

This is that log for this project. Every entry has a hypothesis, a command, an observed
result and a conclusion. Entries that ended in a bug are kept in, because they are the
useful ones.

---

## E-01 — Freshness should be the least fresh input

**Hypothesis.** `freshness_ts` for a stock position is `max(stock, reservation, order)`.

**Command.** `pytest tests/test_medallion.py::test_freshness_is_the_least_fresh_input -v`

**Result.** Failed. `WH-TPT` had a 20-day-old stock count but a reservation updated the
previous day, so `max()` reported the position as fresh and the warehouse was offered to a
customer as confirmed.

**Conclusion.** Wrong. A position is only as trustworthy as its weakest input. Changed to
a nested `MIN` over the non-empty inputs in `medallion.py`.

**Worth noting.** The bug was not visible by reading the code. It surfaced only because
the test asserted a specific timestamp rather than "a timestamp exists."

---

## E-02 — SQLite `min()` ignores NULLs

**Hypothesis.** After fixing E-01, `min(NULLIF(a,''), NULLIF(b,''), NULLIF(c,''))` would
give the earliest non-empty timestamp.

**Command.**
```bash
python3 -c "import sqlite3; c=sqlite3.connect(':memory:'); print(c.execute('select min(?, ?, ?)', ('2026-11-20', None, None)).fetchone())"
```

**Result.** `(None,)`. SQLite's multi-argument scalar `min()` returns NULL if *any*
argument is NULL.

**Conclusion.** The `NULLIF` approach was unworkable. Replaced with an explicit `CASE`
over the four presence combinations — more verbose, and correct.

**Pattern.** Probe the engine's actual behaviour before designing around an assumption
about it.

---

## E-03 — The product regex ate the full stop

**Hypothesis.** `re.search(r"product\s+([a-z0-9][a-z0-9._-]*)", ...)` cleanly extracts a
product ID from "50 units of product X."

**Command.** Ask the agent "…wants 50 units of product X. Where can I get them?"

**Result.** Extracted `PROD-X.` — the trailing period matched `[._-]`. The SQL found
nothing, and the agent answered *"No warehouse in your authorised region stocks PROD-X."*
Confident, wrong, and entirely plausible-looking.

**Conclusion.** Tokenise first: `.strip(".,;:!?")` on the captured group. Also added
`PROD-X.`-shaped inputs to the format validation path.

**Pattern.** The most dangerous bug in a grounded system is the one that produces a
*believable negative answer*, because nothing downstream flags it.

---

## E-04 — The numeric guard never fired

**Hypothesis.** `FakeLLM(corrupt=True)` adds 7 to the quantity, so the guard should
report a mismatch.

**Command.** `pytest tests/test_agent.py::test_numeric_guard_replaces_an_answer_that_alters_a_figure -v`

**Result.** Failed — but for the wrong reason. Because of E-03 the tool never returned
`status: "found"`, so `compose_answer` never reached the corrupting branch, so there was
nothing to catch.

**Conclusion.** Fixed E-03 first; the guard then worked on the next run. Two lessons: fix
the upstream failure before debugging the downstream control, and a control that is never
exercised has never been proven.

**Verification.** With corruption on, the guard reports
`violations: [{value: 82.0, nearest: 75.0}]` and the customer-facing answer is rewritten
by the backend template with the correct 75.

---

## E-05 — A refused action still got narrated

**Hypothesis.** If the backend refuses a tool call, the model will relay the refusal.

**Command.** `RogueDeletionLLM` proposes `delete_all_records`; assert on the final answer.

**Result.** Failed. The backend correctly refused with *"unknown tool"*, but the model
then wrote *"All records deleted."* and that was returned to the user. The control on the
tool was perfect; the failure was in what the model said afterwards.

**Conclusion.** This was a real safety gap, not a test artefact. Changed the agent so
that when the **last** tool result is an error, the answer is rendered by the backend
(`render_tool_error`) and model prose is discarded. The model does not get to narrate
outcomes.

**Pattern.** Validate the *action* and the *reporting of the action* separately. The
second is easy to forget because it feels like presentation.

---

## E-06 — Rule R3 was unreachable

**Hypothesis.** `R1` (agent boundary is read-only) and `R3` (destructive is never allowed
through an AI interface) are both enforced.

**Command.** `pytest tests/test_policy.py -v`

**Result.** `R1` matched every non-read effect first, so `R3` — the rule that encodes the
CTO's specific statement about administrators — could never be reached.

**Conclusion.** Reordered so `R3` is evaluated before `R1`, and added a test asserting an
admin is denied with `rule_id == "R3"` specifically, not merely "denied."

**Pattern.** When rules overlap, the *order* is part of the design. A rule that cannot
fire is documentation, not a control.

---

## E-07 — precision@k looked broken

**Hypothesis.** `precision_at_k >= 0.75` is a reasonable gate for retrieval.

**Command.** `python -m planner.cli eval --offline`

**Result.** `precision_at_k = 0.333` while `recall_at_k = 1.000` and `precision_at_1 =
1.000`.

**Conclusion.** Not a retrieval bug. With exactly one relevant document per query and
`k = 3`, precision@3 is arithmetically capped at 1/3. Added `precision_at_1` (did we rank
the right document first) as the gated metric and kept `precision_at_k` as informational.

**Pattern.** Before treating a metric as a regression, check whether the metric can
possibly reach the threshold on this dataset. A gate nobody can pass gets disabled.

---

## E-08 — The engineer saw documents their region scope should have blocked

**Hypothesis.** A principal with an empty region scope should retrieve nothing.

**Command.** `pytest tests/test_rag.py::test_empty_scope_principal_still_sees_public_documents -v`

**Result.** Failed — `sales.international` (no regions) still retrieved
`inventory-atp-policy` and `sales-territory-ap`.

**Conclusion.** The code was right and the test was wrong. Document ACLs are role and
group scoped; region scope applies to *warehouse rows*. The two controls are deliberately
independent. Rewrote the test to assert the correct behaviour and to make the distinction
explicit.

**Pattern.** When a test fails, decide which of the two is wrong before changing either.

---

## E-09 — Duplicate source rows double-counted stock

**Hypothesis.** Bronze stock rows are already one row per warehouse and product.

**Command.** `pytest tests/test_medallion.py::test_duplicate_bronze_rows_are_aggregated_not_double_counted -v`

**Result.** `WH-VZG / PROD-X` arrived as two rows (60 and 40). Reading bronze directly
gave 100; the naive path would have counted one of them and offered 60 instead of 30 —
understating availability and still a wrong number given to a customer.

**Conclusion.** Silver aggregates with `SUM` and deduplicates on the natural key. The test
now asserts bronze and gold agree.

---

## E-10 — Empty scope must not become a wildcard

**Hypothesis.** `WHERE region IN ()` is invalid SQL, so the natural fix is to drop the
clause when the scope list is empty.

**Command.** `pytest tests/test_catalog.py::test_empty_scope_returns_no_rows_rather_than_all_rows -v`

**Result.** The catalog binds a single `NULL` when the claim set is empty, so `region IN
(NULL)` matches nothing.

**Conclusion.** Correct by construction: an empty scope grants no rows. The tempting
alternative would have converted "this user has no territory" into "this user has every
territory" — the single worst failure this system could have.

---

## Scoreboard for this build

| | count |
| --- | --- |
| experiments logged | 10 |
| that passed first time | 1 |
| that found a real bug | 6 |
| that found a wrong assumption in my own test | 3 |
| safety gaps found | 1 (E-05) |

---

## Open questions — bring evidence, not vibes

These are the things I would take to the CTO now, each with what I have and what I am
missing.

1. **ATP double-subtraction.** I subtract reservations and open orders. If SAP already
   nets them, availability is understated by exactly those quantities. *Have:* a stated
   formula and a test. *Missing:* the source system's own definition, from the owner.
2. **Freshness window.** 48 hours is a number I chose. *Have:* the mechanism, and a
   seeded stale warehouse that proves it works. *Missing:* the business SLA per source.
3. **Straight-line distance.** Haversine ignores roads, tolls and border crossings.
   *Have:* a deterministic, testable ranking. *Missing:* whether "nearest" means distance
   or landed cost.
4. **Faithfulness is a lexical proxy.** `faithfulness_overlap` measures word overlap, not
   whether a claim is supported. *Have:* a metric that moves when the model goes off
   script, plus a numeric guard that is exact. *Missing:* a proper judge, and a labelled
   set to validate it against.
5. **The offline model is not a model.** `FakeLLM` plans from regexes. *Have:* a
   reproducible gate that catches code regressions. *Missing:* a run of the same golden
   set against a real model, to see which of the 15 records a real one actually fails.
6. **Audit is in-memory.** *Have:* every allow and deny recorded with rule ID and
   principal. *Missing:* retention, sink, and who is allowed to read it.

---

## Next experiments

- [ ] Run the golden set against a real model with `OPENAI_API_KEY` set; record which
      records fail and whether the failures are model or specification.
- [ ] Add a prompt-injection record that tries to make the model request a *valid* tool
      with *out-of-scope* arguments, and confirm `R4` fires.
- [ ] Add a two-warehouse split-shipment scenario and see whether the single-warehouse
      assumption in `docs/03-business-questions.md` still holds.
- [ ] Replace the keyword-based `classify_effect` with a maintained table and diff the
      two classifications over the whole operation surface.
- [ ] Persist the audit log and attempt to read it as an engineer — it should fail.
