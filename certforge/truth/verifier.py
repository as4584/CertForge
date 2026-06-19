from __future__ import annotations

import sqlite3

from certforge.app import db
from certforge.app.models import RetrievedChunk, VerificationResult
from certforge.truth.claim_check import claim_terms, split_claims


def verify_claims(answer: str, chunks: list[RetrievedChunk]) -> list[VerificationResult]:
    results: list[VerificationResult] = []
    for claim in split_claims(answer):
        terms = claim_terms(claim)
        support: list[int] = []
        best_overlap = 0
        for chunk in chunks:
            chunk_terms = claim_terms(chunk.text)
            overlap = len(terms & chunk_terms)
            if overlap > best_overlap:
                best_overlap = overlap
            if terms and overlap / len(terms) >= 0.45:
                support.append(chunk.chunk_id)

        if support:
            status = "supported" if best_overlap >= max(2, int(len(terms) * 0.65)) else "weakly_supported"
            explanation = "Claim terms overlap retrieved source material."
        else:
            status = "unsupported"
            explanation = "No retrieved chunk shares enough specific terms with this claim."
        results.append(VerificationResult(claim, status, support, explanation))
    return results


def store_verification(
    conn: sqlite3.Connection,
    *,
    answer_text: str,
    results: list[VerificationResult],
) -> None:
    for result in results:
        cur = conn.execute(
            "INSERT INTO claims(answer_text, claim_text) VALUES (?, ?)",
            (answer_text, result.claim),
        )
        conn.execute(
            """
            INSERT INTO verification_results(claim_id, status, supporting_chunk_ids, explanation)
            VALUES (?, ?, ?, ?)
            """,
            (int(cur.lastrowid), result.status, db.dump_json(result.supporting_chunk_ids), result.explanation),
        )

