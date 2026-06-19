from __future__ import annotations

from certforge.app.models import RetrievedChunk, VerificationResult


def confidence_score(chunks: list[RetrievedChunk], verification: list[VerificationResult]) -> float:
    if not chunks:
        return 0.0
    source_quality = sum((6 - chunk.source_tier) / 5 for chunk in chunks) / len(chunks)
    retrieval = min(1.0, sum(chunk.retrieval_score for chunk in chunks[:3]) / 2.0)
    if not verification:
        verification_quality = 0.5
    else:
        weights = {"supported": 1.0, "weakly_supported": 0.6, "unsupported": 0.0, "contradicted": 0.0}
        verification_quality = sum(weights.get(item.status, 0.0) for item in verification) / len(verification)
    return round(max(0.0, min(1.0, 0.35 * source_quality + 0.35 * retrieval + 0.30 * verification_quality)), 2)

