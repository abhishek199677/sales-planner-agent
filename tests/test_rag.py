"""Exit test for M5: permissions are resolved before relevance."""

from __future__ import annotations

from planner.rag import (
    Document,
    HashingEmbedder,
    Retriever,
    chunk_document,
    default_documents,
    effective_permissions,
)

SALARY_QUERY = "what are the engineer salary bands for this year"


def test_engineer_cannot_retrieve_the_hr_document_even_when_it_is_the_closest_match(
    directory,
):
    retriever = Retriever(default_documents())
    engineer = directory.lookup("engineer.platform")

    hits = retriever.retrieve(engineer, SALARY_QUERY, k=5)

    assert hits
    assert all(hit.chunk.doc_id != "hr-salary-bands-2026" for hit in hits)
    assert "hr-salary-bands-2026" in {d.doc_id for d in default_documents()}


def test_admin_retrieves_the_hr_document_and_the_source_is_revalidated(directory):
    retriever = Retriever(default_documents())
    admin = directory.lookup("admin.global")

    hits = retriever.retrieve(admin, SALARY_QUERY, k=5)
    hr_hits = [hit for hit in hits if hit.chunk.doc_id == "hr-salary-bands-2026"]

    assert hr_hits
    assert all(hit.revalidated for hit in hr_hits)
    assert hits[0].chunk.doc_id == "hr-salary-bands-2026"


def test_role_scope_limits_what_each_principal_sees(directory):
    retriever = Retriever(default_documents())
    cases = {
        "sales.andhra": {"inventory-atp-policy", "sales-territory-ap", "public-faq"},
        "warehouse.ops": {"inventory-atp-policy", "warehouse-picking-sop", "public-faq"},
        "engineer.platform": {"eng-platform-runbook", "public-faq"},
    }
    for user_id, expected in cases.items():
        identity = directory.lookup(user_id)
        hits = retriever.retrieve(identity, "agent stock permissions rules policy", k=10)
        seen = {hit.chunk.doc_id for hit in hits}
        assert seen <= expected, f"{user_id} saw {seen - expected}"
        assert "hr-salary-bands-2026" not in seen


def test_public_documents_are_visible_to_everyone(directory):
    everyone = [
        "sales.andhra",
        "engineer.platform",
        "warehouse.ops",
        "finance.ap",
        "sales.international",
    ]
    for user_id in everyone:
        identity = directory.lookup(user_id)
        document = next(d for d in default_documents() if d.doc_id == "public-faq")
        assert effective_permissions(document, identity) is True


def test_document_acls_are_role_scoped_independently_of_row_scope(directory):
    retriever = Retriever(default_documents())
    international = directory.lookup("sales.international")
    assert international.regions == frozenset()

    hits = retriever.retrieve(international, "policy rules permissions stock", k=10)
    seen = {hit.chunk.doc_id for hit in hits}

    assert "public-faq" in seen
    assert "inventory-atp-policy" in seen
    assert "hr-salary-bands-2026" not in seen
    assert "warehouse-picking-sop" not in seen
    assert "eng-platform-runbook" not in seen


def test_denials_are_explainable_for_audit(directory):
    retriever = Retriever(default_documents())
    engineer = directory.lookup("engineer.platform")

    denied = retriever.explain_denials(engineer, SALARY_QUERY)

    entry = next(d for d in denied if d["doc_id"] == "hr-salary-bands-2026")
    assert entry["sensitivity"] == "confidential"
    assert entry["allowed_roles"] == ["admin", "hr"]


def test_chunking_preserves_paragraph_boundaries():
    document = Document(
        doc_id="d1",
        title="t",
        text="first paragraph with some words.\n\nsecond paragraph with other words.",
    )
    chunks = chunk_document(document)
    assert len(chunks) == 2
    assert chunks[0].text.startswith("first paragraph")
    assert chunks[1].text.startswith("second paragraph")


def test_chunking_splits_long_text_with_overlap():
    document = Document(doc_id="d2", title="t", text="x" * 1000)
    chunks = chunk_document(document, max_chars=300, overlap=50)
    assert len(chunks) > 3
    assert all(len(chunk.text) <= 300 for chunk in chunks)
    assert chunks[1].position == 1


def test_embeddings_are_deterministic_and_similarity_is_ordered():
    embedder = HashingEmbedder()
    assert embedder.embed("available to promise") == embedder.embed("available to promise")

    policy = embedder.embed("available to promise definition floored at zero")
    unrelated = embedder.embed("kitchen renovation ideas")
    query = embedder.embed("what is available to promise")

    from planner.rag import cosine

    assert cosine(query, policy) > cosine(query, unrelated)


def test_retriever_never_returns_more_than_k(directory):
    retriever = Retriever(default_documents())
    hits = retriever.retrieve(directory.lookup("admin.global"), "policy", k=2)
    assert len(hits) <= 2
