from __future__ import annotations

from dataclasses import dataclass

from certforge.app.models import RetrievedChunk


@dataclass(frozen=True)
class FlashcardDraft:
    front: str
    back: str
    source_chunk_ids: list[int]
    ccna_domain: str
    difficulty: str
    confidence_score: float


def validate_flashcard(card: FlashcardDraft) -> bool:
    if not card.source_chunk_ids:
        return False
    if len(card.front.split()) < 3 or len(card.back.split()) < 3:
        return False
    if len(card.back.split()) > 55:
        return False
    return True


def make_flashcard_from_chunk(topic: str, chunk: RetrievedChunk) -> FlashcardDraft:
    first_sentence = chunk.text.split(".")[0].strip()
    card = FlashcardDraft(
        front=f"What should you know about {topic}?",
        back=first_sentence[:280],
        source_chunk_ids=[chunk.chunk_id],
        ccna_domain=chunk.ccna_domain,
        difficulty="medium",
        confidence_score=0.7 if chunk.source_tier <= 3 else 0.45,
    )
    if not validate_flashcard(card):
        raise ValueError("Generated flashcard failed validation")
    return card

