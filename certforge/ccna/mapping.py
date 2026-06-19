from __future__ import annotations

from collections import Counter

from certforge.app.models import RetrievedChunk
from certforge.ccna.domains import DOMAINS, map_ccna_domain

CCNA_DOMAINS = DOMAINS


def best_effort_domain(text: str, chunks: list[RetrievedChunk] | None = None) -> str:
    mapped = map_ccna_domain(text)
    if mapped != "Unmapped":
        return mapped
    if not chunks:
        return "Unmapped"
    counts = Counter(chunk.ccna_domain for chunk in chunks if chunk.ccna_domain != "Unmapped")
    if not counts:
        return "Unmapped"
    return counts.most_common(1)[0][0]
