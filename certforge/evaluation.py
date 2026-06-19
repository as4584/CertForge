from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from certforge.app.models import Answer
from certforge.generation.chat import INSUFFICIENT, answer_question
from certforge.generation.flashcards import generate_flashcards, validate_flashcard
from certforge.generation.quizzes import generate_quiz_questions, validate_quiz_question
from certforge.retrieval.hybrid import configured_hybrid_search


@dataclass(frozen=True)
class EvalItem:
    question: str
    expected_source_keywords: list[str]
    expected_domain: str
    minimum_confidence: float
    should_answer: bool
    notes: str


@dataclass(frozen=True)
class EvalResult:
    item: EvalItem
    answer: Answer
    passed: bool
    failures: list[str]


def load_eval_dataset(path: Path) -> list[EvalItem]:
    items: list[EvalItem] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            data = json.loads(stripped)
            try:
                items.append(
                    EvalItem(
                        question=str(data["question"]),
                        expected_source_keywords=list(data.get("expected_source_keywords", [])),
                        expected_domain=str(data["expected_domain"]),
                        minimum_confidence=float(data["minimum_confidence"]),
                        should_answer=bool(data["should_answer"]),
                        notes=str(data.get("notes", "")),
                    )
                )
            except KeyError as exc:
                raise ValueError(f"Missing required eval field {exc.args[0]!r} on line {line_number}") from exc
    return items


def retrieved_text(answer: Answer) -> str:
    return "\n".join(chunk.text for chunk in answer.retrieved_chunks).lower()


def evaluate_answer(item: EvalItem, answer: Answer) -> EvalResult:
    failures: list[str] = []
    refused = answer.text.strip() == INSUFFICIENT

    if item.should_answer:
        if refused:
            failures.append("expected an answer, got refusal")
        if not answer.citations:
            failures.append("missing citations")
        if answer.confidence_score < item.minimum_confidence:
            failures.append(
                f"confidence {answer.confidence_score:.2f} below minimum {item.minimum_confidence:.2f}"
            )

        corpus = retrieved_text(answer)
        missing = [keyword for keyword in item.expected_source_keywords if keyword.lower() not in corpus]
        if missing:
            failures.append(f"retrieved chunks missing keywords: {', '.join(missing)}")

        unsupported = [result.claim for result in answer.verification_results if result.status == "unsupported"]
        if unsupported:
            failures.append(f"unsupported claims: {len(unsupported)}")
    else:
        if not refused:
            failures.append("expected refusal, got answer")
        if answer.citations:
            failures.append("refusal should not include citations")

    if answer.ccna_domain != item.expected_domain:
        failures.append(f"domain {answer.ccna_domain!r} did not match expected {item.expected_domain!r}")

    return EvalResult(item=item, answer=answer, passed=not failures, failures=failures)


def run_eval_item(
    conn: sqlite3.Connection,
    item: EvalItem,
    *,
    vector_backend: str,
    qdrant_url: str,
    qdrant_collection: str,
    embedding_model: str,
) -> EvalResult:
    answer = answer_question(
        conn,
        item.question,
        vector_backend=vector_backend,
        qdrant_url=qdrant_url,
        qdrant_collection=qdrant_collection,
        embedding_model=embedding_model,
    )
    return evaluate_answer(item, answer)


def score_results(results: list[EvalResult]) -> float:
    if not results:
        return 0.0
    return sum(1 for result in results if result.passed) / len(results)


def evaluate_study_material_generation(
    conn: sqlite3.Connection,
    *,
    topic: str,
    vector_backend: str,
    qdrant_url: str,
    qdrant_collection: str,
    embedding_model: str,
) -> list[str]:
    failures: list[str] = []
    chunks = configured_hybrid_search(
        conn,
        topic,
        limit=8,
        vector_backend=vector_backend,
        qdrant_url=qdrant_url,
        qdrant_collection=qdrant_collection,
        embedding_model=embedding_model,
    )
    cards = generate_flashcards(topic, chunks, count=3)
    questions = generate_quiz_questions(topic, chunks, count=3)
    if not cards:
        failures.append("no flashcards generated")
    if not questions:
        failures.append("no quiz questions generated")
    for card in cards:
        if not validate_flashcard(card):
            failures.append(f"invalid flashcard: {card.front}")
        if not card.source_chunk_ids or not card.source_title:
            failures.append(f"flashcard missing citation: {card.front}")
        if card.ccna_domain == "Unmapped":
            failures.append(f"flashcard unmapped domain: {card.front}")
    for question in questions:
        if not validate_quiz_question(question):
            failures.append(f"invalid quiz question: {question.question}")
        if not question.source_chunk_ids or not question.source_title:
            failures.append(f"quiz question missing citation: {question.question}")
        if question.ccna_domain == "Unmapped":
            failures.append(f"quiz question unmapped domain: {question.question}")
    return failures
