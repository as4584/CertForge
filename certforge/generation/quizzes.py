from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class QuizQuestionDraft:
    question: str
    choices: list[str] | None
    correct_answer: str
    explanation: str
    source_chunk_ids: list[int]
    ccna_domain: str
    difficulty: str
    confidence_score: float


def validate_quiz_question(question: QuizQuestionDraft) -> bool:
    if not question.source_chunk_ids:
        return False
    if not question.explanation or len(question.explanation.split()) < 5:
        return False
    if question.choices is not None:
        if len(question.choices) != 4:
            return False
        if len(set(choice.lower() for choice in question.choices)) != 4:
            return False
        if question.correct_answer not in question.choices:
            return False
    return True

