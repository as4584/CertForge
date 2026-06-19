from __future__ import annotations

from dataclasses import dataclass
import re

from certforge.app.models import RetrievedChunk
from certforge.truth.claim_check import claim_terms


@dataclass(frozen=True)
class FlashcardDraft:
    front: str
    back: str
    source_chunk_ids: list[int]
    source_title: str
    ccna_domain: str
    objective_id: str | None
    difficulty: str
    confidence_score: float


def validate_flashcard(card: FlashcardDraft) -> bool:
    if not card.source_chunk_ids:
        return False
    if not card.source_title.strip():
        return False
    if len(card.front.split()) < 3 or len(card.back.split()) < 3:
        return False
    vague_fronts = {"what should you know about"}
    if any(card.front.lower().startswith(prefix) for prefix in vague_fronts):
        return False
    if len(card.back.split()) > 55:
        return False
    return True


def sentence_candidates(chunk: RetrievedChunk) -> list[str]:
    return [
        sentence.strip()
        for sentence in re.split(r"(?<=[.!?])\s+", chunk.text)
        if len(sentence.split()) >= 5
    ]


def _front_for_sentence(sentence: str) -> str:
    lowered = sentence.lower()
    if "access ports are commonly used" in lowered:
        return "Where are access ports commonly used?"
    if "access port" in lowered:
        return "What does an access port carry?"
    if "trunk links commonly connect" in lowered:
        return "When are trunk links commonly used?"
    if "trunk port" in lowered:
        return "What does a trunk port carry?"
    if "802.1q" in lowered:
        return "What does IEEE 802.1Q tagging identify?"
    if "default gateway" in lowered:
        return "What is a default gateway used for?"
    if "dhcp" in lowered:
        return "What host configuration does DHCP provide?"
    if "router forwards" in lowered or "router" in lowered:
        return "What does a router do between IP networks?"
    terms = list(claim_terms(sentence))
    subject = " ".join(terms[:3]) if terms else "this concept"
    return f"What does the source say about {subject}?"


def make_flashcard_from_chunk(topic: str, chunk: RetrievedChunk) -> FlashcardDraft:
    del topic
    sentence = sentence_candidates(chunk)[0]
    card = FlashcardDraft(
        front=_front_for_sentence(sentence),
        back=sentence[:280],
        source_chunk_ids=[chunk.chunk_id],
        source_title=chunk.source_title,
        ccna_domain=chunk.ccna_domain,
        objective_id=chunk.objective_id,
        difficulty="medium",
        confidence_score=0.7 if chunk.source_tier <= 3 else 0.45,
    )
    if not validate_flashcard(card):
        raise ValueError("Generated flashcard failed validation")
    return card


def generate_flashcards(topic: str, chunks: list[RetrievedChunk], *, count: int) -> list[FlashcardDraft]:
    del topic
    cards: list[FlashcardDraft] = []
    seen_fronts: set[str] = set()
    seen_backs: set[str] = set()
    for chunk in chunks:
        for sentence in sentence_candidates(chunk):
            candidate = FlashcardDraft(
                front=_front_for_sentence(sentence),
                back=sentence[:280],
                source_chunk_ids=[chunk.chunk_id],
                source_title=chunk.source_title,
                ccna_domain=chunk.ccna_domain,
                objective_id=chunk.objective_id,
                difficulty="medium",
                confidence_score=0.7 if chunk.source_tier <= 3 else 0.45,
            )
            front_key = candidate.front.lower()
            back_key = candidate.back.lower()
            if front_key in seen_fronts or back_key in seen_backs or not validate_flashcard(candidate):
                continue
            seen_fronts.add(front_key)
            seen_backs.add(back_key)
            cards.append(candidate)
            if len(cards) >= count:
                return cards
    return cards
