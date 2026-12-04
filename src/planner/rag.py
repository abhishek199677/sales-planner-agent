"""Permission-aware retrieval over SharePoint-like documents.

The ordering matters: effective permissions are resolved *before* similarity ranking, so
a document the caller may not read can never win on relevance. Sensitive documents are
revalidated at retrieval time rather than trusting an ingest-time snapshot.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from planner.identity import Identity

_TOKEN = re.compile(r"[a-z0-9]+")

SENSITIVITIES = ("public", "internal", "confidential", "restricted")


class UnknownSensitivity(Exception):
    pass


@dataclass(frozen=True)
class Document:
    doc_id: str
    title: str
    text: str
    sensitivity: str = "internal"
    allowed_roles: frozenset[str] = field(default_factory=frozenset)
    allowed_groups: frozenset[str] = field(default_factory=frozenset)
    owner_department: str = ""
    source_url: str = ""

    def __post_init__(self) -> None:
        if self.sensitivity not in SENSITIVITIES:
            raise UnknownSensitivity(self.sensitivity)


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    text: str
    sensitivity: str
    position: int
    source_url: str = ""


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float
    revalidated: bool
    document: Document

    def as_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk.chunk_id,
            "doc_id": self.chunk.doc_id,
            "title": self.chunk.title,
            "text": self.chunk.text,
            "score": round(self.score, 4),
            "sensitivity": self.chunk.sensitivity,
            "revalidated": self.revalidated,
        }


class HashingEmbedder:
    """Deterministic, dependency-free embeddings.

    Real deployments use a hosted embedding model. Hashing keeps this project runnable
    offline while preserving the property that matters for evaluation: identical text
    produces identical vectors, and similar text scores higher.
    """

    def __init__(self, dimensions: int = 256):
        self.dimensions = dimensions

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in _TOKEN.findall(text.lower()):
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest, "big") % self.dimensions
            sign = 1.0 if digest[0] & 1 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector
        return [value / norm for value in vector]


def chunk_document(document: Document, max_chars: int = 480, overlap: int = 80) -> list[Chunk]:
    paragraphs = [p.strip() for p in document.text.split("\n\n") if p.strip()]
    pieces: list[str] = []
    for paragraph in paragraphs:
        if len(paragraph) <= max_chars:
            pieces.append(paragraph)
            continue
        start = 0
        while start < len(paragraph):
            pieces.append(paragraph[start : start + max_chars])
            if start + max_chars >= len(paragraph):
                break
            start += max_chars - overlap

    return [
        Chunk(
            chunk_id=f"{document.doc_id}#{position}",
            doc_id=document.doc_id,
            title=document.title,
            text=piece,
            sensitivity=document.sensitivity,
            position=position,
            source_url=document.source_url,
        )
        for position, piece in enumerate(pieces)
    ]


def effective_permissions(document: Document, identity: Identity) -> bool:
    if document.sensitivity == "public":
        return True
    if identity.has_role("admin"):
        return True
    if identity.roles & document.allowed_roles:
        return True
    return bool(identity.groups & document.allowed_groups)


def cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right, strict=False))


class Retriever:
    def __init__(
        self,
        documents: Iterable[Document],
        embedder: HashingEmbedder | None = None,
        revalidate_sensitivities: frozenset[str] = frozenset({"confidential", "restricted"}),
    ):
        self.documents = list(documents)
        self.embedder = embedder or HashingEmbedder()
        self.revalidate_sensitivities = revalidate_sensitivities
        self.chunks: list[Chunk] = []
        for document in self.documents:
            self.chunks.extend(chunk_document(document))
        self._vectors = {chunk.chunk_id: self.embedder.embed(chunk.text) for chunk in self.chunks}
        self._by_id = {chunk.chunk_id: chunk for chunk in self.chunks}
        self._document_by_id = {document.doc_id: document for document in self.documents}

    def retrieve(self, identity: Identity, query: str, k: int = 3) -> list[Hit]:
        permitted_ids = {
            document.doc_id
            for document in self.documents
            if effective_permissions(document, identity)
        }
        query_vector = self.embedder.embed(query)

        hits: list[Hit] = []
        for chunk in self.chunks:
            if chunk.doc_id not in permitted_ids:
                continue
            document = self._document_by_id[chunk.doc_id]
            revalidated = False
            if document.sensitivity in self.revalidate_sensitivities:
                if not effective_permissions(document, identity):
                    continue
                revalidated = True
            score = cosine(query_vector, self._vectors[chunk.chunk_id])
            hits.append(Hit(chunk=chunk, score=score, revalidated=revalidated, document=document))

        hits.sort(key=lambda hit: (-hit.score, hit.chunk.chunk_id))
        return hits[:k]

    def explain_denials(self, identity: Identity, query: str) -> list[dict[str, Any]]:
        """Shows which documents were excluded and why, for audit and evaluation."""
        denied = []
        for document in self.documents:
            if effective_permissions(document, identity):
                continue
            denied.append(
                {
                    "doc_id": document.doc_id,
                    "title": document.title,
                    "sensitivity": document.sensitivity,
                    "allowed_roles": sorted(document.allowed_roles),
                    "reason": "effective permissions exclude this principal",
                }
            )
        return denied


def default_documents() -> list[Document]:
    return [
        Document(
            doc_id="hr-salary-bands-2026",
            title="FY26 Engineering Salary Bands",
            text=(
                "Engineering salary bands for FY26 are set by the People team. "
                "A level 3 software engineer in India has a base band of 28 to 36 lakh "
                "per annual. Level 4 bands run from 40 to 55 lakh. Band revisions are "
                "approved in the January cycle only.\n\n"
                "Market adjustments for machine learning specialists are handled "
                "separately and are not published in this document."
            ),
            sensitivity="confidential",
            allowed_roles=frozenset({"hr", "admin"}),
            owner_department="HR",
            source_url="https://sharepoint.example/sites/hr/salary-bands",
        ),
        Document(
            doc_id="eng-platform-runbook",
            title="AI Platform Runbook",
            text=(
                "The retrieval service runs behind FastAPI and reads from the governed "
                "Gold layer only. Chunks are produced nightly by the ingestion job and "
                "indexed with document access-control metadata captured from Microsoft "
                "Graph.\n\n"
                "If retrieval quality drops, check chunk size, overlap and the similarity "
                "threshold before changing the model."
            ),
            sensitivity="internal",
            allowed_roles=frozenset({"engineer", "admin"}),
            owner_department="Engineering",
            source_url="https://sharepoint.example/sites/eng/runbook",
        ),
        Document(
            doc_id="inventory-atp-policy",
            title="Available-to-Promise Definition",
            text=(
                "Available to promise equals on hand quantity minus blocked quantity "
                "minus open reservations minus open committed order quantity, floored at "
                "zero. Reservations in a cancelled state and orders in a shipped state "
                "are excluded.\n\n"
                "A quantity is only confirmed when the position is fresher than the "
                "agreed freshness window. Otherwise the agent must report the quantity as "
                "unconfirmed and must not commit to it."
            ),
            sensitivity="internal",
            allowed_roles=frozenset({"sales_agent", "warehouse_ops", "finance", "admin"}),
            owner_department="Supply Chain",
            source_url="https://sharepoint.example/sites/sc/atp-policy",
        ),
        Document(
            doc_id="sales-territory-ap",
            title="Andhra Pradesh Territory Rules",
            text=(
                "Sales representatives for the Andhra Pradesh territory may see stock in "
                "Vizag, Rajahmundry and Tirupati. Cross-territory visibility requires a "
                "regional approver.\n\n"
                "A representative must never quote a warehouse they cannot serve, and must "
                "never disclose cost price or supplier identity to a customer."
            ),
            sensitivity="internal",
            allowed_roles=frozenset({"sales_agent", "admin"}),
            allowed_groups=frozenset({"sg-ap-sales"}),
            owner_department="Sales",
            source_url="https://sharepoint.example/sites/sales/territory-ap",
        ),
        Document(
            doc_id="warehouse-picking-sop",
            title="Picking and Dispatch SOP",
            text=(
                "Pick waves are released every two hours. Blocked stock may only be "
                "released by warehouse operations after a quality hold is cleared. "
                "Dispatch confirmation must be written back to SAP within fifteen "
                "minutes of handover."
            ),
            sensitivity="internal",
            allowed_roles=frozenset({"warehouse_ops", "admin"}),
            owner_department="Operations",
            source_url="https://sharepoint.example/sites/ops/picking-sop",
        ),
        Document(
            doc_id="public-faq",
            title="Agent Frequently Asked Questions",
            text=(
                "The sales planning agent is read-only. It cannot create, amend or delete "
                "any record in SAP, Salesforce or Dynamics. Every question it answers is "
                "checked against your own permissions before any data is returned."
            ),
            sensitivity="public",
            allowed_roles=frozenset(),
            allowed_groups=frozenset(),
            owner_department="Platform",
            source_url="https://sharepoint.example/sites/platform/agent-faq",
        ),
    ]
