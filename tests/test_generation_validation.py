from certforge.generation.flashcards import FlashcardDraft, validate_flashcard
from certforge.generation.quizzes import QuizQuestionDraft, validate_quiz_question


def test_flashcard_rejects_unsourced_cards():
    card = FlashcardDraft("What is VLAN?", "A broadcast domain.", [], "", "Network Access", None, "easy", 0.5)
    assert not validate_flashcard(card)


def test_quiz_rejects_duplicate_choices():
    question = QuizQuestionDraft(
        question="Which port carries multiple VLANs?",
        choices=["trunk", "trunk", "access", "routed"],
        correct_answer="trunk",
        explanation="A trunk carries multiple VLANs according to the cited chunk.",
        source_chunk_ids=[1],
        source_title="Sample",
        ccna_domain="Network Access",
        objective_id="2.1",
        difficulty="easy",
        confidence_score=0.8,
    )
    assert not validate_quiz_question(question)
