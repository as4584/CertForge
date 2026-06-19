from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int
    source_title: str
    source_tier: int
    document_title: str
    page_number: int | None
    ccna_domain: str
    text: str
    retrieval_score: float
    objective_id: str | None = None


@dataclass(frozen=True)
class VerificationResult:
    claim: str
    status: str
    supporting_chunk_ids: list[int]
    explanation: str


@dataclass(frozen=True)
class Answer:
    text: str
    citations: list[str]
    confidence_score: float
    verification_results: list[VerificationResult]
    retrieved_chunks: list[RetrievedChunk] = field(default_factory=list)
    ccna_domain: str = "Unmapped"
