from __future__ import annotations


TRUST_TIER_LABELS = {
    1: "Official standards or Cisco source",
    2: "Official guide, textbook, or vendor documentation",
    3: "Respected instructor, course note, transcript, or lab",
    4: "Blog, tutorial, or forum",
    5: "Random, AI-generated, or unsourced material",
}


def validate_trust_tier(tier: int) -> int:
    if tier not in TRUST_TIER_LABELS:
        raise ValueError("trust_tier must be an integer from 1 to 5")
    return tier


def trust_boost(tier: int) -> float:
    validate_trust_tier(tier)
    return {1: 1.35, 2: 1.2, 3: 1.0, 4: 0.85, 5: 0.7}[tier]


def average_tier_warning(tiers: list[int]) -> str | None:
    if not tiers:
        return "No retrieved sources were available."
    if sum(tiers) / len(tiers) > 3:
        return "Retrieved chunks are mostly lower-trust sources; treat this as low confidence."
    return None

