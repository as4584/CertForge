from __future__ import annotations

from certforge.app.models import RetrievedChunk


def prefer_domain(results: list[RetrievedChunk], domain: str | None) -> list[RetrievedChunk]:
    if not domain:
        return results
    return sorted(
        results,
        key=lambda item: (item.ccna_domain == domain, item.retrieval_score),
        reverse=True,
    )

