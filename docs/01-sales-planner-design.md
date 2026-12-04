# Sales Planner Agent — design

This is the system from the CTO's central design exercise: a salesperson is standing in
front of a customer in Vizag who wants 50 units of product X, and instead of logging into
SAP the salesperson asks an agent where the stock is.

Two constraints were stated explicitly, in this order:

1. **Safety and security are the primary goal.**
2. **Then the numbers must be correct.**

Everything below follows from those two sentences.

---

## The shape of the answer

The agent returns a structured object. It never returns free-form prose as its only
output, because prose cannot be verified.

```json
{
  "product_id": "PROD-X",
  "requested_qty": 50,
  "origin": {"city": "Vizag", "lat": 17.6868, "lon": 83.2185},
  "status": "found",
  "warehouse": {
    "warehouse_id": "WH-RAJ",
    "city": "Rajahmundry",
    "region": "AP-AND",
    "available_qty": 75.0,
    "distance_km": 170.88,
    "freshness_ts": "2026-12-03T06:00:00Z",
    "is_fresh": true,
    "can_supply": true
  },
  "unconfirmed_candidates": [],
  "insufficient_candidates": [
    {"city": "Vizag", "available_qty": 30.0, "distance_km": 0.0}
  ],
  "confirmed": true,
  "freshness_cutoff": "2026-12-02T12:00:00Z"
}
```

The worked example from the interview is reproduced exactly: **Vizag holds 30 and cannot
supply 50; Rajahmundry holds 75 and can.** See `tests/test_tools.py`.

Note what the response does *not* contain: cost price, supplier identity, margin, raw
table names, SQL, credentials, or any figure the model produced.

---

## Layers

```
   user question
        |
        v
  +-----------+   proposes tool call    +------------------+
  |   LLM     | ----------------------> | approved tool     |
  | (untrusted| <---------------------- | registry          |
  +-----------+   tool result           +--------+---------+
        |                                       |
        | final prose                           v
        |                              +------------------+
        |                              | policy engine    |  R1..R5, audited
        |                              +--------+---------+
        |                                       |
        |                                       v
        |                              +------------------+
        |                              | Unity Catalog    |  grants, row filters,
        |                              | simulator        |  column masks
        |                              +--------+---------+
        |                                       |
        |                                       v
        |                              +------------------+
        v                              | SQLite (gold)    |
  +-----------+                       +------------------+
  |  numeric  |  verifies every figure against the
  |  guard    |  structured result; on mismatch the
  +-----------+  backend template replaces the prose
```

Three separate mechanisms stop the model from affecting an outcome:

| Stage | What the model may do | What it may not do |
| --- | --- | --- |
| Tool selection | choose among approved tools | invent a tool, pass unvalidated arguments |
| Execution | nothing | reach a table, a credential, or an SQL channel |
| Answer composition | phrase the result | introduce a figure that is not in the result |

---

## Data path (medallion)

| Layer | Contents | Purpose |
| --- | --- | --- |
| **Bronze** | raw SAP-style extracts, with duplicate rows, padded IDs, cancelled reservations, shipped orders, inactive warehouses | the mess the real world arrives in |
| **Silver** | trimmed, deduplicated, filtered by status and activity | cleansed and typed |
| **Gold** | `inventory_position`, `warehouse_master`, `product_master` | the only things an agent can read |

### Available to promise

The interview named the requirement without giving the formula, so this project states it
as an explicit, reviewable definition:

```
available_qty = max(0,
    on_hand_qty
  - blocked_qty
  - open_reservation_qty      -- cancelled reservations excluded
  - open_committed_order_qty  -- shipped orders excluded
)
```

Implemented in `src/planner/data/medallion.py`. The floor at zero matters: reservations
can legitimately exceed on-hand after an oversell, and a negative quantity offered to a
customer is worse than no quantity.

### Freshness

A position is only as trustworthy as its **least fresh input**:

```
freshness_ts = min(stock_ts, reservation_ts, order_ts)
```

A stale count with a recent reservation is still a stale count. `WH-TPT` is seeded with a
20-day-old count and surfaces only under `unconfirmed_candidates`, never as a confirmed
answer.

---

## Distance ranking

The whole selection is one SQL statement:

```sql
SELECT ...,
       CASE WHEN p.available_qty >= {p:required_qty} THEN 1 ELSE 0 END AS can_supply,
       CASE WHEN p.freshness_ts  >= {p:fresh_before}  THEN 1 ELSE 0 END AS is_fresh,
       ROUND(haversine_km(w.lat, w.lon, {p:origin_lat}, {p:origin_lon}), 2) AS distance_km
FROM gold_inventory_position p
JOIN gold_warehouse_master w ON w.warehouse_id = p.warehouse_id
WHERE p.product_id = {p:product_id}
  AND p.region   IN ({row_filter:regions})
  AND w.region   IN ({row_filter:regions})
ORDER BY can_supply DESC, is_fresh DESC, distance_km ASC
LIMIT {p:row_limit}
```

Ordering by `can_supply` first and `is_fresh` second means row 1 is always "can supply,
fresh, nearest". The model never sorts, never filters and never computes a distance —
`haversine_km` is a registered deterministic SQL function.

`{p:*}` values are caller input and become bound parameters. `{row_filter:regions}` is
expanded from the caller's identity claims and also becomes bound parameters. Neither is
ever concatenated as text.

---

## Permission model

Three independent controls, all below the agent:

**Grants** — `sales_agent`, `warehouse_ops`, `finance` and `admin` hold `SELECT` on the
gold tables. `engineer` holds `SELECT` on `product_master` only. A principal with no
matching role is denied before a row is read.

**Row filters** — `inventory_position` and `warehouse_master` carry a `region` row filter.
The catalog refuses to register a statement against those tables unless it declares the
`{row_filter:regions}` placeholder, so a developer cannot forget it. An identity with an
empty region scope gets no rows, not all rows.

**Column masks** — `cost_price` and `supplier_id` are masked to `***REDACTED***` unless the
caller holds `finance` or `admin`. Masking happens on the way out of the catalog, so it
applies regardless of what the SQL selected.

---

## Retrieval with permissions

For the document side (competency C1), `src/planner/rag.py` resolves effective permissions
**before** similarity ranking. A document the caller may not read cannot win on relevance,
because it is never scored.

Sensitive documents (`confidential`, `restricted`) are revalidated at retrieval time
rather than trusting the ingest-time ACL snapshot — the interview explicitly asked for
source revalidation on sensitive content.

The demonstration case: an engineer asking "what are the engineer salary bands" gets the
platform runbook, not the HR salary document, even though the HR document is the closer
semantic match. The admin asking the same question gets the HR document, flagged
`revalidated: true`.

---

## Evaluation

`src/planner/evaluation.py` runs five separate stages — prepare, retrieve, generate,
score, report — over `src/planner/golden.jsonl`, split into two tracks:

- **agent track**: tool selection, answer expectations, numeric guard, grounding, policy
  denial
- **retrieval track**: precision@1, precision@k, recall@k, forbidden-document rate

Metrics are grouped the way the interview grouped them: retrieval quality, generated
answer quality, and operational cost (latency, tokens). `python -m planner.cli eval
--gate` exits non-zero when any metric drops below its threshold.
