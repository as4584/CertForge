from __future__ import annotations

import re
import sqlite3

from certforge.app.models import Answer, RetrievedChunk
from certforge.ccna.mapping import best_effort_domain
from certforge.retrieval.hybrid import configured_hybrid_search
from certforge.truth.confidence import confidence_score
from certforge.truth.source_quality import average_tier_warning
from certforge.truth.verifier import store_verification, verify_claims

INSUFFICIENT = "I do not have enough trusted source material to answer that confidently."


def _query_terms(query: str) -> set[str]:
    stopwords = {
        "what",
        "which",
        "when",
        "where",
        "why",
        "how",
        "the",
        "and",
        "or",
        "for",
        "with",
        "does",
        "used",
        "between",
    }
    return {word.lower() for word in re.findall(r"[A-Za-z0-9-]{3,}", query) if word.lower() not in stopwords}


def _requires_exact_evidence(query: str) -> bool:
    lowered = query.lower()
    return "what port" in lowered or "which port" in lowered


def _best_sentences(query: str, chunks: list[RetrievedChunk], *, max_sentences: int = 4) -> list[tuple[str, RetrievedChunk]]:
    terms = _query_terms(query)
    candidates: list[tuple[float, str, RetrievedChunk]] = []
    for chunk in chunks:
        for sentence in re.split(r"(?<=[.!?])\s+", chunk.text):
            sentence = sentence.strip()
            if len(sentence.split()) < 5:
                continue
            words = _query_terms(sentence)
            overlap = len(terms & words)
            if _requires_exact_evidence(query) and terms - words:
                continue
            score = overlap + chunk.retrieval_score
            if overlap:
                candidates.append((score, sentence, chunk))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [(sentence, chunk) for _, sentence, chunk in candidates[:max_sentences]]


def citation(chunk: RetrievedChunk) -> str:
    page = f", p. {chunk.page_number}" if chunk.page_number else ""
    return f"{chunk.source_title}{page}, chunk {chunk.chunk_id}"


def answer_question(
    conn: sqlite3.Connection,
    query: str,
    *,
    top_k: int = 6,
    vector_backend: str = "qdrant",
    qdrant_url: str = "http://localhost:6333",
    qdrant_collection: str = "certforge_chunks",
    embedding_model: str = "BAAI/bge-small-en-v1.5",
) -> Answer:
    chunks = configured_hybrid_search(
        conn,
        query,
        limit=top_k,
        vector_backend=vector_backend,
        qdrant_url=qdrant_url,
        qdrant_collection=qdrant_collection,
        embedding_model=embedding_model,
    )
    domain = best_effort_domain(query, chunks)
    if not chunks or all(chunk.source_tier > 3 for chunk in chunks[:3]):
        return Answer(INSUFFICIENT, [], 0.0, [], chunks, domain)

    selected = _best_sentences(query, chunks)
    if not selected:
        return Answer(INSUFFICIENT, [], 0.0, [], chunks, domain)

    lines = [f"{sentence} [{citation(chunk)}]" for sentence, chunk in selected]
    warning = average_tier_warning([chunk.source_tier for chunk in chunks])
    if warning:
        lines.append(f"Confidence note: {warning}")
    text = " ".join(lines)
    verification = verify_claims(text, chunks)
    if any(item.status == "unsupported" for item in verification):
        supported_lines = [
            f"{sentence} [{citation(chunk)}]"
            for sentence, chunk in selected
            if any(chunk.chunk_id in result.supporting_chunk_ids for result in verification)
        ]
        text = " ".join(supported_lines) if supported_lines else INSUFFICIENT
        verification = verify_claims(text, chunks) if supported_lines else []

    store_verification(conn, answer_text=text, results=verification)
    citations = sorted({citation(chunk) for _, chunk in selected})
    domain = best_effort_domain(text, chunks)
    return Answer(text, citations, confidence_score(chunks, verification), verification, chunks, domain)
