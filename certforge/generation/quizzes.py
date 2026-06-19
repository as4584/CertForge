from __future__ import annotations

from dataclasses import dataclass
import re

from certforge.app.models import RetrievedChunk


@dataclass(frozen=True)
class QuizQuestionDraft:
    question: str
    choices: list[str] | None
    correct_answer: str
    explanation: str
    source_chunk_ids: list[int]
    source_title: str
    ccna_domain: str
    objective_id: str | None
    difficulty: str
    confidence_score: float


def validate_quiz_question(question: QuizQuestionDraft) -> bool:
    if not question.source_chunk_ids:
        return False
    if not question.source_title.strip():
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


def _sentences(chunk: RetrievedChunk) -> list[str]:
    return [
        sentence.strip()
        for sentence in re.split(r"(?<=[.!?])\s+", chunk.text)
        if len(sentence.split()) >= 5
    ]


def _question_for_sentence(sentence: str) -> tuple[str, list[str], str] | None:
    lowered = sentence.lower()
    if "access port" in lowered:
        return (
            "Which statement describes an access port?",
            [
                "It belongs to one VLAN and carries traffic for that VLAN.",
                "It carries multiple VLANs using 802.1Q tags.",
                "It forwards packets between IP networks.",
                "It assigns DNS servers to hosts.",
            ],
            "It belongs to one VLAN and carries traffic for that VLAN.",
        )
    if "trunk port" in lowered:
        return (
            "Which statement describes a trunk port?",
            [
                "It carries traffic for multiple VLANs across one physical link.",
                "It belongs to exactly one VLAN for an end-user device.",
                "It assigns an IP address to a host.",
                "It is the router address used outside the local subnet.",
            ],
            "It carries traffic for multiple VLANs across one physical link.",
        )
    if "802.1q" in lowered:
        return (
            "What does IEEE 802.1Q tagging identify?",
            [
                "Which VLAN a frame belongs to on a trunk.",
                "Which DNS port a host should use.",
                "Which OSPF area is the backbone.",
                "Which device is the STP root bridge.",
            ],
            "Which VLAN a frame belongs to on a trunk.",
        )
    if "default gateway" in lowered:
        return (
            "What is a default gateway?",
            [
                "The router address a host uses to reach destinations outside its local subnet.",
                "A switch port that carries only one VLAN.",
                "A tag that identifies VLAN membership on trunks.",
                "A protocol that elects a root bridge.",
            ],
            "The router address a host uses to reach destinations outside its local subnet.",
        )
    if "dhcp" in lowered:
        return (
            "Which configuration can DHCP provide to hosts?",
            [
                "IP address, subnet mask, default gateway, and DNS server.",
                "OSPF area ID and neighbor priority.",
                "STP bridge ID and root path cost.",
                "EIGRP feasible distance and successor state.",
            ],
            "IP address, subnet mask, default gateway, and DNS server.",
        )
    if "router forwards" in lowered:
        return (
            "What does a router do between different IP networks?",
            [
                "It forwards packets between different IP networks.",
                "It carries multiple VLANs over one switch link.",
                "It tags Ethernet frames with VLAN IDs.",
                "It automatically provides DNS server settings.",
            ],
            "It forwards packets between different IP networks.",
        )
    return None


def generate_quiz_questions(topic: str, chunks: list[RetrievedChunk], *, count: int) -> list[QuizQuestionDraft]:
    del topic
    questions: list[QuizQuestionDraft] = []
    seen: set[str] = set()
    for chunk in chunks:
        for sentence in _sentences(chunk):
            template = _question_for_sentence(sentence)
            if template is None:
                continue
            question_text, choices, correct = template
            draft = QuizQuestionDraft(
                question=question_text,
                choices=choices,
                correct_answer=correct,
                explanation=f"{sentence} Citation: {chunk.source_title}, chunk {chunk.chunk_id}.",
                source_chunk_ids=[chunk.chunk_id],
                source_title=chunk.source_title,
                ccna_domain=chunk.ccna_domain,
                objective_id=chunk.objective_id,
                difficulty="medium",
                confidence_score=0.72 if chunk.source_tier <= 3 else 0.45,
            )
            if question_text.lower() in seen or not validate_quiz_question(draft):
                continue
            seen.add(question_text.lower())
            questions.append(draft)
            if len(questions) >= count:
                return questions
    return questions
