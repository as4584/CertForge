from __future__ import annotations

import sqlite3
import re

from certforge.app.models import RetrievedChunk
from certforge.truth.source_quality import trust_boost


def fts_query(query: str) -> str:
    terms = re.findall(r"[A-Za-z0-9][A-Za-z0-9_-]*", query)
    if not terms:
        return '""'
    return " OR ".join(f'"{term}"' for term in terms)


def keyword_search(conn: sqlite3.Connection, query: str, *, limit: int = 8) -> list[RetrievedChunk]:
    rows = conn.execute(
        """
        SELECT chunks.id AS chunk_id, sources.title AS source_title, sources.trust_tier AS source_tier,
               documents.title AS document_title, chunks.page_number, chunks.ccna_domain, chunks.objective_id, chunks.text,
               bm25(chunks_fts) AS rank
        FROM chunks_fts
        JOIN chunks ON chunks.id = chunks_fts.rowid
        JOIN sources ON sources.id = chunks.source_id
        JOIN documents ON documents.id = chunks.document_id
        WHERE chunks_fts MATCH ?
        ORDER BY rank
        LIMIT ?
        """,
        (fts_query(query), limit),
    ).fetchall()
    results: list[RetrievedChunk] = []
    for row in rows:
        raw = abs(float(row["rank"]))
        score = (1.0 / (1.0 + raw)) * trust_boost(int(row["source_tier"]))
        results.append(
            RetrievedChunk(
                chunk_id=int(row["chunk_id"]),
                source_title=row["source_title"],
                source_tier=int(row["source_tier"]),
                document_title=row["document_title"],
                page_number=row["page_number"],
                ccna_domain=row["ccna_domain"],
                text=row["text"],
                retrieval_score=score,
                objective_id=row["objective_id"],
            )
        )
    return results
