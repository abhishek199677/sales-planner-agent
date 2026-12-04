# Business questions

The CTO said the thing that separates an engineer from a technical leader is whether the
right questions were asked before the work started:

> Business success depends on understanding the real problem. If a team delivers
> something the customer did not request, the engineer or technical leader should examine
> whether the right questions were asked.

This is the list for the Sales Planner scenario. Each question is answered somewhere in
this repository — the reference says where the answer currently lives, and whether it is a
**fact** (established) or an **assumption** (invented for this project and needing
sign-off).

---

## 1. What is the actual business problem?

| # | Question | Status |
| --- | --- | --- |
| 1.1 | Is the goal *find stock* or *promise delivery*? Finding a warehouse and committing to a date are different products. | **assumption** — this project only finds stock and explicitly marks the result `confirmed: true/false` |
| 1.2 | Does the customer accept a split shipment across two warehouses, or must one warehouse cover the whole order? | **assumption** — single-warehouse fulfilment; see `find_available_warehouse` ordering |
| 1.3 | Is "nearest" distance, drive time, or landed cost? A 190 km warehouse may be cheaper than a 10 km one. | **assumption** — straight-line haversine; `docs/01-sales-planner-design.md` |
| 1.4 | What happens when no warehouse qualifies — escalate to a human, offer a later date, or show nothing? | **assumption** — returns `insufficient_stock` with the nearest shortfall |
| 1.5 | Who is the actual user: field sales, inside sales, or a planner running batch scenarios? | **unresolved** — the interview did not establish this |

## 2. Where does the data come from?

The CTO asked repeatedly for the real source system and business process and, per the
interview record, that was not clearly established.

| # | Question | Status |
| --- | --- | --- |
| 2.1 | Which system is the system of record for on-hand quantity — SAP, Dynamics, or a warehouse management system? | **assumption** — SAP-shaped extracts in `src/planner/data/medallion.py` |
| 2.2 | Who owns the available-to-promise definition, and has it been signed off? | **assumption** — the formula in `medallion.py` is stated explicitly so it *can* be signed off |
| 2.3 | Are blocked quantity and reservations already netted in the source, or must we subtract them? | **assumption** — subtracted here; double-subtracting is a silent, expensive bug |
| 2.4 | What is the freshness SLA per source — minutes, hours, daily batch? | **assumption** — 48 hours, `config.FRESHNESS_WINDOW_HOURS` |
| 2.5 | How do we reconcile the Gold view against SAP when they disagree, and who investigates? | **unresolved** — reconciliation is named as a requirement but not implemented |
| 2.6 | Are there negative or zero on-hand cases in production, and what should the agent say? | **partially** — floored at zero in SQL; the *message* for an oversell is not defined |

## 3. Who may see what?

| # | Question | Status |
| --- | --- | --- |
| 3.1 | What are the real Entra ID roles and group names, and who administers them? | **assumption** — `sales_agent`, `warehouse_ops`, `finance`, `admin`, `engineer` in `identity.py` |
| 3.2 | Is territory a claim on the user, a claim on the document, or both? | **both, separately** — regions scope rows; roles and groups scope documents. These are deliberately independent |
| 3.3 | Who owns SharePoint ACLs when a document moves teams? | **unresolved** — revalidation at retrieval exists; ownership does not |
| 3.4 | Should an admin be able to read HR salary data through this agent at all? | **assumption** — yes for read; never for destructive operations (`R3`) |
| 3.5 | What is the audit retention requirement, and where does the log go? | **assumption** — in-memory for this project; needs a real sink |

## 4. What must the agent never do?

| # | Question | Status |
| --- | --- | --- |
| 4.1 | Is the boundary read-only permanently, or only for the first release? | **assumption** — permanently, per `R1`/`R3` in `docs/02-design-decisions.md` |
| 4.2 | If a write is ever allowed, who approves it and where does that approval live? | **unresolved** — deliberately out of scope |
| 4.3 | What is the escalation path when the agent says "I don't know"? | **assumption** — returns a structured status rather than improvising |
| 4.4 | Does the customer ever see the agent's raw output, or only a salesperson who can correct it? | **unresolved** — materially changes the tolerance for error |

## 5. How do we know it works?

The interview record notes that exact thresholds, measured results and a completed
regression-gating implementation were *not* established in the spoken answer.

| # | Question | Status |
| --- | --- | --- |
| 5.1 | Who owns the golden dataset, and how does a new business case get added? | **assumption** — `src/planner/golden.jsonl`, one record per line |
| 5.2 | What are the acceptance thresholds, and who sets them? | **assumption** — `DEFAULT_THRESHOLDS` in `evaluation.py`; every value is a guess until a stakeholder agrees |
| 5.3 | Is a missing answer worse than a wrong answer? | **assumption** — yes; the guard withholds rather than guesses |
| 5.4 | What is the acceptable latency for a field salesperson on a warehouse floor? | **unresolved** — measured (`latency_ms`) but no target set |
| 5.5 | Which metric would you sacrifice first: precision or recall? | **assumption** — precision. Returning the wrong warehouse costs a customer; returning nothing costs a phone call |

---

## Questions worth asking in the interview itself

The candidate asked about 30/60/90 expectations, which was the right shape. Questions
that would have closed the gaps above:

1. **"Which system is the system of record for stock, and who owns the ATP definition?"**
   — the interview record shows this was asked and not clearly answered.
2. **"Is this agent read-only permanently, or is a write path planned?"** — separates a
   design principle from a phase-one constraint.
3. **"What is the current failure rate you care most about — wrong warehouse, wrong
   quantity, or a permission leak?"** — the answer sets the evaluation priorities for
   you.
4. **"Who would be the first five users, and what do they do today without this?"** —
   reveals whether the problem is real.
5. **"If I shipped nothing for 30 days and only asked questions, would that be a
   failure?"** — tests whether the 30-day expectation is ownership or output.
