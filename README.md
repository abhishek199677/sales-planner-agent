# Sales Planner Agent

A hands-on project that builds the exact system discussed in the Simpligence CTO round
(03 December 2026) for the **Gen AI Architect** role: a secure, read-only inventory agent
that answers *"where can I get 50 units of product X nearest to Vizag?"* without ever
letting the LLM touch permissions or arithmetic.

Everything runs locally. No cloud account, no API key, no Java required.

---

## Why this project exists

The CTO stated his priorities in order: **safety and security first, numerical accuracy
second**, then asking the right business questions, and finally self-directed
experimentation. This project is a one-to-one mapping of those priorities onto running code.

| CTO priority | Where it lives here |
| --- | --- |
| Safety and security above all | `src/planner/security/` — identity, policy engine, column masks, row filters, audit log |
| Numerical accuracy | `src/planner/data/atp.py` + deterministic SQL — the LLM never computes a number |
| The LLM must not alter numbers | `src/planner/agent/numeric_guard.py` — post-validates every figure in generated text |
| Destructive operations blocked by *business effect*, not HTTP verb | `src/planner/security/effects.py` |
| Read and edit access are different things | `src/planner/security/masking.py` and `catalog/grants.py` |
| An admin should not get destructive power through an AI interface | `policy.py` rule `R3` |
| Ask the right business questions | `docs/03-business-questions.md` |
| Learn by experimenting, then ask | `docs/05-learning-log.md` |

---

## The competency map

The interview surfaced six distinct competency clusters. Each one has a milestone,
a package, and an exit test.

### C1 — Hands-on AI engineering (RAG and retrieval)
*From: the conversational AI platform discussion, 19:37–19:40.*

You must be able to explain offline vs online workflows, chunking, embeddings, similarity
thresholds, metadata filters, and retrieval count — and name the actual LLM and vector store.

- **Code:** `src/planner/rag/`
- **Milestone:** M5
- **Exit test:** `tests/test_rag_permissions.py` — an engineering user must not retrieve an
  HR salary document even when it is the semantically closest match.

### C2 — Tool-calling agents and MCP
*From: "Did you build agents that call APIs, not just retrieve data?", 19:42–19:44.*

The CTO probed for genuine agentic experience beyond document retrieval, and pushed on
keeping implemented work separate from proposed designs.

- **Code:** `src/planner/tools/`, `src/planner/mcp_server.py`, `src/planner/agent/`
- **Milestone:** M3 + M4
- **Exit test:** `tests/test_agent_loop.py` — the agent may *propose* a tool call but never
  *execute* an unapproved one, and a prompt-injected instruction cannot bypass the backend.

### C3 — Enterprise security architecture
*From: 19:48–19:55, the longest technical stretch of the interview.*

Entra ID token validation, permission-aware retrieval, source revalidation, and the
distinction between read and edit access. Then: destructive API prevention, identified by
business effect rather than HTTP method.

- **Code:** `src/planner/security/`
- **Milestone:** M2
- **Exit test:** `tests/test_policy.py` — even an admin is denied `DELETE` at the agent
  boundary; a `POST` that cancels an order is classified destructive.

### C4 — Platform ecosystems
*From: Databricks business context, 19:55–19:58, and the Unity Catalog design.*

Medallion architecture, governed Gold-layer views, field exclusion, and reconciliation
against the system of record.

- **Code:** `src/planner/catalog/`, `src/planner/data/`
- **Milestone:** M1
- **Exit test:** `tests/test_catalog.py` — a principal without `SELECT` on a table gets a
  denial before any row is read; `cost_price` is masked for non-finance roles.

### C5 — Evaluation and numerical accuracy
*From: "How did you evaluate LLMs in Databricks?", 19:44–19:46.*

Golden datasets with ambiguous, multi-context and unanswerable questions; retrieval,
generation and operational metrics measured separately; a workflow that separates
preparation, retrieval, generation, scoring and reporting.

- **Code:** `src/planner/evaluation.py`, `src/planner/golden.jsonl`
- **Milestone:** M6
- **Exit test:** `pytest --eval-gate` fails the run when a metric drops below threshold.

### C6 — Leadership mindset
*From: 20:06–20:18, the closing half of the interview.*

Ownership of an assigned task in the first 30 days; by day 60–90, cross-training a cluster
of AI engineers. Business success depends on having asked the right questions.

- **Docs:** `docs/03-business-questions.md`, `docs/04-30-60-90.md`, `docs/05-learning-log.md`
- **Milestone:** M7
- **Exit test:** the design doc records every assumption you could not verify in the
  interview, as explicit questions rather than silent guesses.

---

## Milestones

| # | Milestone | Competencies | Exit test | Status |
| --- | --- | --- | --- | --- |
| M0 | Scaffold, competency map | — | — | done |
| M1 | Simulated Unity Catalog, medallion layers, ATP definition | C4 | `tests/test_medallion.py` | done |
| M2 | Identity, policy engine, masking, audit | C3 | `tests/test_policy.py` | done |
| M3 | Read-only MCP tool + FastAPI service | C2, C4 | `tests/test_tools.py`, `tests/test_api.py`, `tests/test_catalog.py` | done |
| M4 | Agent loop + numeric guard | C2, C5 | `tests/test_agent.py` | done |
| M5 | Permission-aware RAG | C1 | `tests/test_rag.py` | done |
| M6 | Offline eval harness + regression gate | C5 | `tests/test_evaluation.py` | done |
| M7 | 30/60/90 plan, design decisions, business questions | C6 | see `docs/03-business-questions.md` | done |

Every milestone has an exit test. **83 tests, all green.**

---

## Documents

| File | What it is |
| --- | --- |
| [`docs/01-sales-planner-design.md`](docs/01-sales-planner-design.md) | architecture, data path, the permission model, how a request flows |
| [`docs/02-design-decisions.md`](docs/02-design-decisions.md) | ten ADRs, each with the reason and the reversal trigger |
| [`docs/03-business-questions.md`](docs/03-business-questions.md) | the questions to ask before building — with each answer marked *fact* or *assumption* |
| [`docs/04-30-60-90.md`](docs/04-30-60-90.md) | plan built from the CTO's stated expectations, with exit criteria |
| [`docs/05-learning-log.md`](docs/05-learning-log.md) | experiment log: ten attempts, six real bugs, one safety gap, open questions |

---

## Quick start

```bash
uv venv --python 3.14
source .venv/bin/activate
uv pip install -e ".[dev]"

# seed the simulated warehouse data and run everything
pytest

# start the service
uvicorn planner.api:app --reload
```

Then, in another shell:

```bash
# 1. get a token for a sales rep scoped to Andhra Pradesh
TOKEN=$(python -m planner.cli token --user sales.andhra)

# 2. ask the question from the interview
curl -s localhost:8000/agent/ask \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"question":"I am in Vizag and a customer wants 50 units of product X. Where can I get them?"}'
```

Expected: **Rajahmundry, 75 units available**, because Vizag only holds 30 — the exact
worked example from the interview.

### Evaluate

```bash
python -m planner.cli eval --offline          # report only
python -m planner.cli eval --offline --gate   # exits non-zero on regression
python -m planner.cli eval --offline --json   # machine-readable
```

### Users

```bash
python -m planner.cli users    # every directory principal, with roles and region scope
```

---

## Design rule that governs the whole codebase

> The LLM is a decision-making component, not a trusted executor.

Concretely: the model may choose *which* approved tool to call and may *phrase* the answer.
It never receives credentials, never sees raw tables, never runs arbitrary SQL, never
computes a quantity, and never decides whether it is allowed to act. Every one of those
gates is a deterministic backend check that runs whether or not the model cooperates.

See `docs/02-design-decisions.md` for the reasoning behind each gate.
