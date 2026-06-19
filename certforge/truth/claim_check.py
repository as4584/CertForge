from __future__ import annotations

import re

STOPWORDS = {
    "the",
    "a",
    "an",
    "and",
    "or",
    "to",
    "of",
    "in",
    "is",
    "are",
    "for",
    "with",
    "that",
    "this",
    "as",
    "by",
}


def split_claims(answer: str) -> list[str]:
    answer = re.sub(r"\[[^\]]+\]", "", answer)
    sentences = re.split(r"(?<=[.!?])\s+", answer.strip())
    return [sentence.strip() for sentence in sentences if len(sentence.split()) >= 4]


def claim_terms(claim: str) -> set[str]:
    words = re.findall(r"[a-zA-Z0-9][a-zA-Z0-9-]+", claim.lower())
    return {word for word in words if word not in STOPWORDS and len(word) > 2}
