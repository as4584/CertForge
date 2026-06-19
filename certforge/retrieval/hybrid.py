from __future__ import annotations

import sqlite3
import re

from certforge.app.models import RetrievedChunk
from certforge.retrieval.bm25 import keyword_search
from certforge.retrieval.vector import vector_search


def query_terms(query: str) -> set[str]:
    stopwords = {"what", "which", "when", "where", "why", "how", "the", "and", "or", "between", "does", "this"}
    return {
        term.lower()
        for term in re.findall(r"[A-Za-z0-9][A-Za-z0-9_-]*", query)
        if len(term) > 2 and term.lower() not in stopwords
    }


def lexical_overlap_score(query: str, text: str) -> float:
    terms = query_terms(query)
    if not terms:
        return 0.0
    text_lower = text.lower()
    return len({term for term in terms if term in text_lower}) / len(terms)


def merge_results(
    keyword_results: list[RetrievedChunk],
    vector_results: list[RetrievedChunk],
    *,
    keyword_weight: float = 0.55,
    vector_weight: float = 0.45,
    limit: int = 8,
) -> list[RetrievedChunk]:
    merged: dict[int, RetrievedChunk] = {}
    scores: dict[int, float] = {}
    for result in keyword_results:
        merged[result.chunk_id] = result
        scores[result.chunk_id] = scores.get(result.chunk_id, 0.0) + result.retrieval_score * keyword_weight
    for result in vector_results:
        merged[result.chunk_id] = result
        scores[result.chunk_id] = scores.get(result.chunk_id, 0.0) + result.retrieval_score * vector_weight
    reranked = [
        RetrievedChunk(
            chunk_id=item.chunk_id,
            source_title=item.source_title,
            source_tier=item.source_tier,
            document_title=item.document_title,
            page_number=item.page_number,
            ccna_domain=item.ccna_domain,
            text=item.text,
            retrieval_score=scores[item.chunk_id],
            objective_id=item.objective_id,
        )
        for item in merged.values()
    ]
    return sorted(reranked, key=lambda item: item.retrieval_score, reverse=True)[:limit]


def rerank_with_query_overlap(query: str, results: list[RetrievedChunk]) -> list[RetrievedChunk]:
    reranked: list[RetrievedChunk] = []
    for item in results:
        overlap = lexical_overlap_score(query, item.text)
        lexical_multiplier = 0.2 if overlap == 0 else 0.65 + 0.35 * overlap
        score = item.retrieval_score * lexical_multiplier + (0.35 * overlap)
        reranked.append(
            RetrievedChunk(
                chunk_id=item.chunk_id,
                source_title=item.source_title,
                source_tier=item.source_tier,
                document_title=item.document_title,
                page_number=item.page_number,
                ccna_domain=item.ccna_domain,
                text=item.text,
                retrieval_score=score,
                objective_id=item.objective_id,
            )
        )
    return sorted(reranked, key=lambda item: item.retrieval_score, reverse=True)


def hybrid_search(conn: sqlite3.Connection, query: str, *, limit: int = 8) -> list[RetrievedChunk]:
    return rerank_with_query_overlap(query, merge_results(
        keyword_search(conn, query, limit=limit),
        vector_search(conn, query, limit=limit),
        limit=limit,
    ))[:limit]


def configured_hybrid_search(
    conn: sqlite3.Connection,
    query: str,
    *,
    vector_backend: str = "qdrant",
    qdrant_url: str = "http://localhost:6333",
    qdrant_collection: str = "certforge_chunks",
    embedding_model: str = "BAAI/bge-small-en-v1.5",
    limit: int = 8,
) -> list[RetrievedChunk]:
    return rerank_with_query_overlap(query, merge_results(
        keyword_search(conn, query, limit=limit),
        vector_search(
            conn,
            query,
            limit=limit,
            vector_backend=vector_backend,
            qdrant_url=qdrant_url,
            qdrant_collection=qdrant_collection,
            embedding_model=embedding_model,
        ),
        limit=limit,
    ))[:limit]
