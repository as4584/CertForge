from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from certforge.app import db
from certforge.app.config import get_settings
from certforge.generation.chat import answer_question
from certforge.ingest.chunker import chunk_text
from certforge.ingest.pdf import extract_pdf
from certforge.ingest.text import extract_text_file
from certforge.ingest.web import extract_web
from certforge.evaluation import (
    evaluate_study_material_generation,
    load_eval_dataset,
    run_eval_item,
    score_results,
)
from certforge.ccna.sources import (
    DEFAULT_CANDIDATES_PATH,
    append_candidates,
    build_coverage_pack_candidates,
    collect_candidates,
    is_whitelisted_tier1_url,
    load_blueprint,
    load_candidates,
    map_objective,
    normalized_domain,
    review_warning,
    save_candidates,
)
from certforge.ccna.domains import DOMAINS
from certforge.generation.flashcards import generate_flashcards
from certforge.generation.quizzes import generate_quiz_questions
from certforge.retrieval.hybrid import configured_hybrid_search
from certforge.retrieval.vector import index_vectors
from certforge.truth.source_quality import validate_trust_tier

app = typer.Typer(help="CertForge local-first certification study engine.")


def _conn(db_path: Path | None = None):
    settings = get_settings(db_path=db_path)
    db.init_db(settings.sqlite_path)
    return db.connect(settings.sqlite_path)


@app.command()
def init(db_path: Path = typer.Option(Path("data/certforge.sqlite3"), "--db")) -> None:
    """Initialize the local SQLite database."""
    db.init_db(db_path)
    typer.echo(f"Initialized CertForge database at {db_path}")


def _ingest_text(
    text: str,
    *,
    source_title: str,
    source_type: str,
    trust_tier: int,
    path: str | None = None,
    url: str | None = None,
    fetched_at: str | None = None,
    source_domain: str | None = None,
) -> None:
    validate_trust_tier(trust_tier)
    settings = get_settings()
    db.init_db(settings.sqlite_path)
    with db.connect(settings.sqlite_path) as conn:
        source_id = db.insert_source(
            conn,
            title=source_title,
            source_type=source_type,
            trust_tier=trust_tier,
            url=url,
            fetched_at=fetched_at,
            source_domain=source_domain,
        )
        document_id = db.insert_document(conn, source_id=source_id, title=source_title, raw_text=text, path=path)
        chunks = chunk_text(text, max_tokens=settings.chunk_tokens, overlap=settings.chunk_overlap)
        blueprint = load_blueprint()
        payload = [
            {
                "document_id": document_id,
                "source_id": source_id,
                "text": chunk.text,
                "chunk_index": chunk.chunk_index,
                "page_number": chunk.page_number,
                "section_title": chunk.section_title,
                "ccna_domain": chunk.ccna_domain,
                "objective_id": map_objective(chunk.text, chunk.ccna_domain, blueprint),
                "token_count": chunk.token_count,
            }
            for chunk in chunks
        ]
        chunk_ids = db.insert_chunks(conn, payload)
        vector_result = index_vectors(
            conn,
            chunk_ids=chunk_ids,
            texts=[item["text"] for item in payload],
            metadata=[
                {
                    "source_id": source_id,
                    "document_id": document_id,
                    "source_title": source_title,
                    "ccna_domain": item["ccna_domain"],
                    "objective_id": item["objective_id"],
                    "trust_tier": trust_tier,
                }
                for item in payload
            ],
            vector_backend=settings.vector_backend,
            qdrant_url=settings.qdrant_url,
            qdrant_collection=settings.qdrant_collection,
            embedding_model=settings.embedding_model,
        )
        typer.echo(f"Ingested {len(chunk_ids)} chunks from {source_title}")
        typer.echo(f"Vector backend: {vector_result.backend} ({vector_result.provider})")
        if vector_result.fallback_reason:
            typer.echo(f"Qdrant fallback reason: {vector_result.fallback_reason}")


@app.command("ingest-text")
def ingest_text(
    path: Path,
    source_title: str = typer.Option(..., "--source-title"),
    trust_tier: int = typer.Option(..., "--trust-tier"),
) -> None:
    _ingest_text(
        extract_text_file(path),
        source_title=source_title,
        source_type="text",
        trust_tier=trust_tier,
        path=str(path),
    )


@app.command("ingest-pdf")
def ingest_pdf(
    path: Path,
    source_title: str = typer.Option(..., "--source-title"),
    trust_tier: int = typer.Option(..., "--trust-tier"),
) -> None:
    _ingest_text(extract_pdf(path), source_title=source_title, source_type="pdf", trust_tier=trust_tier, path=str(path))


@app.command("ingest-web")
def ingest_web(url: str, trust_tier: int = typer.Option(..., "--trust-tier")) -> None:
    text, fetched_at = extract_web(url)
    _ingest_text(
        text,
        source_title=url,
        source_type="web",
        trust_tier=trust_tier,
        url=url,
        fetched_at=fetched_at,
        source_domain=normalized_domain(url),
    )


@app.command("collect-sources")
def collect_sources(
    cert: str = typer.Option(..., "--cert"),
    domain: Optional[str] = typer.Option(None, "--domain"),
    output: Path = typer.Option(DEFAULT_CANDIDATES_PATH, "--output"),
) -> None:
    candidates = collect_candidates(cert, domain)
    append_candidates(candidates, output)
    for candidate in candidates:
        typer.echo(f"{candidate.status}: tier {candidate.trust_tier} {candidate.domain} {candidate.title} <{candidate.url}>")
    typer.echo(f"Saved {len(candidates)} candidates to {output}")


@app.command("build-coverage-pack")
def build_coverage_pack(
    cert: str = typer.Option(..., "--cert"),
    output: Path = typer.Option(DEFAULT_CANDIDATES_PATH, "--output"),
) -> None:
    candidates = build_coverage_pack_candidates(cert)
    append_candidates(candidates, output)
    typer.echo(f"Collected {len(candidates)} Tier 1 coverage-pack candidates into {output}")
    typer.echo("All candidates remain pending_review; nothing was ingested.")


@app.command("review-sources")
def review_sources(
    approve_all: bool = typer.Option(False, "--approve-all"),
    reject_all: bool = typer.Option(False, "--reject-all"),
    candidates_path: Path = typer.Option(DEFAULT_CANDIDATES_PATH, "--candidates"),
) -> None:
    candidates = load_candidates(candidates_path)
    updated = []
    for candidate in candidates:
        if candidate.status != "pending_review":
            updated.append(candidate)
            continue
        warning = review_warning(candidate)
        typer.echo(
            f"{candidate.title}\n"
            f"  URL: {candidate.url}\n"
            f"  Proposed domain: {candidate.domain}\n"
            f"  Proposed objective_id: {candidate.likely_objective_id}\n"
            f"  Source domain: {normalized_domain(candidate.url)}\n"
            f"  Trust tier: {candidate.trust_tier}\n"
            f"  Reason: {candidate.reason}"
        )
        if warning:
            typer.echo(f"  Warning: {warning}")
        if approve_all:
            status = "approved"
        elif reject_all:
            status = "rejected"
        else:
            response = typer.prompt("Approve this source? y/n", default="n").strip().lower()
            status = "approved" if response in {"y", "yes"} else "rejected"
        updated.append(type(candidate)(**{**candidate.__dict__, "status": status}))
        typer.echo(f"  -> {status}")
    save_candidates(updated, candidates_path)


@app.command("ingest-approved-sources")
def ingest_approved_sources(
    candidates_path: Path = typer.Option(DEFAULT_CANDIDATES_PATH, "--candidates"),
) -> None:
    candidates = load_candidates(candidates_path)
    approved = [candidate for candidate in candidates if candidate.status == "approved"]
    if not approved:
        typer.echo("No approved sources to ingest.")
        return
    ingested = 0
    for candidate in approved:
        if candidate.trust_tier != 1 or not is_whitelisted_tier1_url(candidate.url):
            typer.echo(f"Skipping non-Tier-1 or non-whitelisted source: {candidate.url}")
            continue
        text, fetched_at = extract_web(candidate.url)
        _ingest_text(
            text,
            source_title=candidate.title,
            source_type="web",
            trust_tier=1,
            url=candidate.url,
            fetched_at=fetched_at,
            source_domain=normalized_domain(candidate.url),
        )
        ingested += 1
    typer.echo(f"Ingested {ingested} approved sources.")


@app.command()
def search(query: str, limit: int = 5) -> None:
    settings = get_settings()
    with _conn() as conn:
        for result in configured_hybrid_search(
            conn,
            query,
            limit=limit,
            vector_backend=settings.vector_backend,
            qdrant_url=settings.qdrant_url,
            qdrant_collection=settings.qdrant_collection,
            embedding_model=settings.embedding_model,
        ):
            typer.echo(f"[{result.chunk_id}] score={result.retrieval_score:.2f} tier={result.source_tier} {result.source_title}")
            typer.echo(result.text[:400] + ("\n" if len(result.text) <= 400 else "...\n"))


@app.command()
def ask(query: str, show_chunks: bool = typer.Option(False, "--show-chunks")) -> None:
    settings = get_settings()
    with _conn() as conn:
        answer = answer_question(
            conn,
            query,
            vector_backend=settings.vector_backend,
            qdrant_url=settings.qdrant_url,
            qdrant_collection=settings.qdrant_collection,
            embedding_model=settings.embedding_model,
        )
        if show_chunks and answer.retrieved_chunks:
            typer.echo("Retrieved chunks:")
            for chunk in answer.retrieved_chunks:
                page = f", page {chunk.page_number}" if chunk.page_number else ""
                typer.echo(
                    f"- [{chunk.chunk_id}] score={chunk.retrieval_score:.2f} "
                    f"tier={chunk.source_tier} {chunk.source_title}{page} "
                    f"domain={chunk.ccna_domain}"
                )
                typer.echo(f"  {chunk.text[:260]}{'...' if len(chunk.text) > 260 else ''}")
            typer.echo("")
        typer.echo(answer.text)
        if answer.citations:
            typer.echo("\nCitations:")
            for item in answer.citations:
                typer.echo(f"- {item}")
        typer.echo(f"\nCCNA domain: {answer.ccna_domain}")
        if answer.verification_results:
            typer.echo("\nClaim verification:")
            for result in answer.verification_results:
                typer.echo(f"- {result.status}: {result.claim} -> chunks {result.supporting_chunk_ids}")
        typer.echo(f"\nConfidence: {answer.confidence_score:.2f}")


@app.command("list-sources")
def list_sources(trust_tier: Optional[int] = typer.Option(None, "--trust-tier")) -> None:
    with _conn() as conn:
        where = "WHERE trust_tier = ?" if trust_tier else ""
        params = (trust_tier,) if trust_tier else ()
        for row in conn.execute(
            f"SELECT id, title, source_type, trust_tier, created_at FROM sources {where} ORDER BY trust_tier, id",
            params,
        ):
            typer.echo(f"{row['id']}: tier {row['trust_tier']} {row['source_type']} - {row['title']}")


@app.command("list-documents")
def list_documents() -> None:
    with _conn() as conn:
        for row in conn.execute(
            """
            SELECT documents.id, documents.title, documents.path, sources.title AS source_title, sources.trust_tier
            FROM documents
            JOIN sources ON sources.id = documents.source_id
            ORDER BY documents.id
            """
        ):
            typer.echo(
                f"{row['id']}: {row['title']} source={row['source_title']} "
                f"tier={row['trust_tier']} ({row['path'] or 'stored text'})"
            )


@app.command("list-chunks")
def list_chunks(domain: Optional[str] = typer.Option(None, "--domain")) -> None:
    with _conn() as conn:
        params: tuple[str, ...] = ()
        where = ""
        if domain:
            where = "WHERE chunks.ccna_domain = ?"
            params = (domain,)
        rows = conn.execute(
            f"""
            SELECT chunks.id, chunks.ccna_domain, chunks.objective_id, chunks.page_number, chunks.section_title,
                   sources.title AS source_title, sources.trust_tier, documents.title AS document_title
            FROM chunks
            JOIN sources ON sources.id = chunks.source_id
            JOIN documents ON documents.id = chunks.document_id
            {where}
            ORDER BY chunks.id
            """,
            params,
        )
        for row in rows:
            typer.echo(
                f"{row['id']}: domain={row['ccna_domain']} source={row['source_title']} "
                f"objective={row['objective_id'] or '-'} "
                f"tier={row['trust_tier']} document={row['document_title']} "
                f"page={row['page_number'] or '-'} section={row['section_title'] or '-'}"
            )


@app.command("show-chunk")
def show_chunk(chunk_id: int) -> None:
    with _conn() as conn:
        rows = db.fetch_chunk_metadata(conn, [chunk_id])
        if not rows:
            raise typer.BadParameter(f"No chunk found with id {chunk_id}")
        row = rows[0]
        typer.echo(
            f"{row['source_title']} / tier {row['source_tier']} / {row['document_title']} / "
            f"page {row['page_number'] or '-'} / section {row['section_title'] or '-'} / "
            f"{row['ccna_domain']} / objective {row['objective_id'] or '-'}"
        )
        typer.echo(row["text"])


@app.command("verify-answer")
def verify_answer(answer: str, query: str) -> None:
    settings = get_settings()
    with _conn() as conn:
        chunks = configured_hybrid_search(
            conn,
            query,
            limit=6,
            vector_backend=settings.vector_backend,
            qdrant_url=settings.qdrant_url,
            qdrant_collection=settings.qdrant_collection,
            embedding_model=settings.embedding_model,
        )
        from certforge.truth.verifier import verify_claims

        for result in verify_claims(answer, chunks):
            typer.echo(f"{result.status}: {result.claim} -> chunks {result.supporting_chunk_ids}")


def objective_chunks(conn, objective_id: str):
    return list(
        conn.execute(
            """
            SELECT chunks.id AS chunk_id, sources.title AS source_title, sources.trust_tier AS source_tier,
                   documents.title AS document_title, chunks.page_number, chunks.ccna_domain,
                   chunks.objective_id, chunks.text
            FROM chunks
            JOIN sources ON sources.id = chunks.source_id
            JOIN documents ON documents.id = chunks.document_id
            WHERE chunks.objective_id = ?
            ORDER BY sources.trust_tier, chunks.id
            """,
            (objective_id,),
        )
    )


def objective_coverage_counts(conn, objective_id: str) -> dict[str, int]:
    row = conn.execute(
        """
        SELECT
          COUNT(*) AS chunks,
          SUM(CASE WHEN sources.trust_tier <= 2 THEN 1 ELSE 0 END) AS trusted_chunks,
          SUM(CASE WHEN sources.trust_tier = 1 THEN 1 ELSE 0 END) AS tier1_chunks
        FROM chunks JOIN sources ON sources.id = chunks.source_id
        WHERE chunks.objective_id = ?
        """,
        (objective_id,),
    ).fetchone()
    cards = conn.execute("SELECT COUNT(*) FROM flashcards WHERE objective_id = ?", (objective_id,)).fetchone()[0]
    questions = conn.execute("SELECT COUNT(*) FROM quiz_questions WHERE objective_id = ?", (objective_id,)).fetchone()[0]
    return {
        "chunks": int(row["chunks"] or 0),
        "trusted_chunks": int(row["trusted_chunks"] or 0),
        "tier1_chunks": int(row["tier1_chunks"] or 0),
        "flashcards": int(cards or 0),
        "quiz_questions": int(questions or 0),
    }


def objective_coverage_status(counts: dict[str, int]) -> str:
    chunks = counts["chunks"]
    trusted_chunks = counts["trusted_chunks"]
    tier1_chunks = counts["tier1_chunks"]
    if chunks == 0:
        return "Uncovered"
    if chunks <= 2:
        return "Weak"
    if chunks >= 5 and tier1_chunks >= 1:
        return "Strong"
    if trusted_chunks >= 3:
        return "Covered"
    return "Weak"


def objective_is_sufficient(conn, objective_id: str) -> bool:
    return objective_coverage_status(objective_coverage_counts(conn, objective_id)) in {"Covered", "Strong"}


@app.command("make-flashcards")
def make_flashcards(
    topic: str = typer.Option("VLANs", "--topic"),
    objective_id: Optional[str] = typer.Option(None, "--objective-id"),
    count: int = typer.Option(10, "--count"),
) -> None:
    settings = get_settings()
    with _conn() as conn:
        if objective_id:
            if not objective_is_sufficient(conn, objective_id):
                typer.echo(f"Objective {objective_id} has weak or no coverage. Ingest more trusted sources before generating flashcards.")
                raise typer.Exit(1)
            from certforge.app.models import RetrievedChunk

            chunks = [
                RetrievedChunk(
                    row["chunk_id"],
                    row["source_title"],
                    row["source_tier"],
                    row["document_title"],
                    row["page_number"],
                    row["ccna_domain"],
                    row["text"],
                    1.0,
                    row["objective_id"],
                )
                for row in objective_chunks(conn, objective_id)
            ]
            topic = objective_id
        else:
            chunks = configured_hybrid_search(
                conn,
                topic,
                limit=max(count, 8),
                vector_backend=settings.vector_backend,
                qdrant_url=settings.qdrant_url,
                qdrant_collection=settings.qdrant_collection,
                embedding_model=settings.embedding_model,
            )
        cards = generate_flashcards(topic, chunks, count=count)
        for card in cards:
            conn.execute(
                """
                INSERT INTO flashcards(front, back, source_chunk_ids, source_title, ccna_domain, objective_id, difficulty, confidence_score)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    card.front,
                    card.back,
                    db.dump_json(card.source_chunk_ids),
                    card.source_title,
                    card.ccna_domain,
                    card.objective_id,
                    card.difficulty,
                    card.confidence_score,
                ),
            )
            typer.echo(f"Q: {card.front}\nA: {card.back}\nSource: {card.source_title} chunks {card.source_chunk_ids}\n")
        typer.echo(f"Stored {len(cards)} flashcards.")


@app.command("make-quiz")
def make_quiz(
    topic: str = typer.Option("VLANs", "--topic"),
    objective_id: Optional[str] = typer.Option(None, "--objective-id"),
    count: int = typer.Option(10, "--count"),
) -> None:
    settings = get_settings()
    with _conn() as conn:
        if objective_id:
            if not objective_is_sufficient(conn, objective_id):
                typer.echo(f"Objective {objective_id} has weak or no coverage. Ingest more trusted sources before generating quizzes.")
                raise typer.Exit(1)
            from certforge.app.models import RetrievedChunk

            chunks = [
                RetrievedChunk(
                    row["chunk_id"],
                    row["source_title"],
                    row["source_tier"],
                    row["document_title"],
                    row["page_number"],
                    row["ccna_domain"],
                    row["text"],
                    1.0,
                    row["objective_id"],
                )
                for row in objective_chunks(conn, objective_id)
            ]
            topic = objective_id
        else:
            chunks = configured_hybrid_search(
                conn,
                topic,
                limit=max(count, 8),
                vector_backend=settings.vector_backend,
                qdrant_url=settings.qdrant_url,
                qdrant_collection=settings.qdrant_collection,
                embedding_model=settings.embedding_model,
            )
        questions = generate_quiz_questions(topic, chunks, count=count)
        cur = conn.execute("INSERT INTO quizzes(topic) VALUES (?)", (topic,))
        quiz_id = int(cur.lastrowid)
        for question in questions:
            conn.execute(
                """
                INSERT INTO quiz_questions(
                  quiz_id, question, question_type, choices, correct_answer, explanation,
                  source_chunk_ids, source_title, ccna_domain, objective_id, difficulty, confidence_score
                )
                VALUES (?, ?, 'multiple_choice', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    quiz_id,
                    question.question,
                    db.dump_json(question.choices),
                    question.correct_answer,
                    question.explanation,
                    db.dump_json(question.source_chunk_ids),
                    question.source_title,
                    question.ccna_domain,
                    question.objective_id,
                    question.difficulty,
                    question.confidence_score,
                ),
            )
            typer.echo(f"Q: {question.question}\nChoices: {', '.join(question.choices or [])}\nAnswer: {question.correct_answer}\n")
        typer.echo(f"Stored quiz {quiz_id} with {len(questions)} questions.")


@app.command("review-flashcards")
def review_flashcards(
    limit: int = typer.Option(10, "--limit"),
    answers: Optional[str] = typer.Option(None, "--answers", help="Comma-separated y/n values for noninteractive review."),
) -> None:
    supplied = [item.strip().lower() for item in answers.split(",")] if answers else []
    with _conn() as conn:
        rows = list(conn.execute("SELECT * FROM flashcards ORDER BY id LIMIT ?", (limit,)))
        for index, row in enumerate(rows):
            typer.echo(f"Card {row['id']} [{row['ccna_domain']}]\nQ: {row['front']}\nA: {row['back']}")
            response = supplied[index] if index < len(supplied) else typer.prompt("Remembered? y/n", default="y")
            remembered = 1 if response in {"y", "yes", "1", "true"} else 0
            conn.execute(
                "INSERT INTO flashcard_reviews(flashcard_id, remembered, ccna_domain) VALUES (?, ?, ?)",
                (row["id"], remembered, row["ccna_domain"]),
            )
        typer.echo(f"Reviewed {len(rows)} flashcards.")


@app.command("take-quiz")
def take_quiz(
    quiz_id: Optional[int] = typer.Option(None, "--quiz-id"),
    answers: Optional[str] = typer.Option(None, "--answers", help="Pipe-separated selected answers for noninteractive quiz taking."),
) -> None:
    supplied = [item.strip() for item in answers.split("|")] if answers else []
    with _conn() as conn:
        if quiz_id is None:
            row = conn.execute("SELECT id FROM quizzes ORDER BY id DESC LIMIT 1").fetchone()
            if row is None:
                typer.echo("No quizzes available.")
                raise typer.Exit(1)
            quiz_id = int(row["id"])
        rows = list(conn.execute("SELECT * FROM quiz_questions WHERE quiz_id = ? ORDER BY id", (quiz_id,)))
        correct = 0
        for index, row in enumerate(rows):
            choices = db.load_json(row["choices"]) if row["choices"] else []
            typer.echo(f"Question {row['id']} [{row['ccna_domain']}]\n{row['question']}")
            for choice_index, choice in enumerate(choices, start=1):
                typer.echo(f"  {choice_index}. {choice}")
            selected = supplied[index] if index < len(supplied) else typer.prompt("Answer")
            if selected.isdigit() and 1 <= int(selected) <= len(choices):
                selected = choices[int(selected) - 1]
            is_correct = selected == row["correct_answer"]
            correct += 1 if is_correct else 0
            conn.execute(
                """
                INSERT INTO quiz_attempts(quiz_id, quiz_question_id, selected_answer, is_correct, ccna_domain)
                VALUES (?, ?, ?, ?, ?)
                """,
                (quiz_id, row["id"], selected, 1 if is_correct else 0, row["ccna_domain"]),
            )
            typer.echo("Correct." if is_correct else f"Incorrect. Correct answer: {row['correct_answer']}")
            typer.echo(row["explanation"])
        typer.echo(f"Score: {correct}/{len(rows)}")


@app.command("study-report")
def study_report() -> None:
    with _conn() as conn:
        def count(table: str) -> int:
            return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

        typer.echo("CertForge Study Report")
        typer.echo(f"Sources: {count('sources')}")
        typer.echo(f"Documents: {count('documents')}")
        typer.echo(f"Chunks: {count('chunks')}")
        typer.echo("\nChunks by domain:")
        for row in conn.execute("SELECT ccna_domain, COUNT(*) AS count FROM chunks GROUP BY ccna_domain ORDER BY ccna_domain"):
            typer.echo(f"- {row['ccna_domain']}: {row['count']}")
        typer.echo("\nFlashcards by domain:")
        for row in conn.execute("SELECT ccna_domain, COUNT(*) AS count FROM flashcards GROUP BY ccna_domain ORDER BY ccna_domain"):
            typer.echo(f"- {row['ccna_domain']}: {row['count']}")
        typer.echo("\nQuiz questions by domain:")
        for row in conn.execute("SELECT ccna_domain, COUNT(*) AS count FROM quiz_questions GROUP BY ccna_domain ORDER BY ccna_domain"):
            typer.echo(f"- {row['ccna_domain']}: {row['count']}")
        typer.echo("\nRecent quiz/review performance:")
        quiz = conn.execute("SELECT COUNT(*) AS total, SUM(is_correct) AS correct FROM quiz_attempts").fetchone()
        reviews = conn.execute("SELECT COUNT(*) AS total, SUM(remembered) AS remembered FROM flashcard_reviews").fetchone()
        typer.echo(f"- Quiz: {quiz['correct'] or 0}/{quiz['total'] or 0} correct")
        typer.echo(f"- Flashcards: {reviews['remembered'] or 0}/{reviews['total'] or 0} remembered")
        typer.echo("\nWeak domains:")
        for row in conn.execute(
            """
            SELECT ccna_domain, SUM(miss) AS misses FROM (
              SELECT ccna_domain, CASE WHEN is_correct = 0 THEN 1 ELSE 0 END AS miss FROM quiz_attempts
              UNION ALL
              SELECT ccna_domain, CASE WHEN remembered = 0 THEN 1 ELSE 0 END AS miss FROM flashcard_reviews
            )
            GROUP BY ccna_domain HAVING misses > 0 ORDER BY misses DESC
            """
        ):
            typer.echo(f"- {row['ccna_domain']}: {row['misses']} misses")
        typer.echo("\nSource trust distribution:")
        for row in conn.execute("SELECT trust_tier, COUNT(*) AS count FROM sources GROUP BY trust_tier ORDER BY trust_tier"):
            typer.echo(f"- Tier {row['trust_tier']}: {row['count']}")


@app.command("objective-coverage")
def objective_coverage() -> None:
    blueprint = load_blueprint()
    with _conn() as conn:
        typer.echo("CCNA Objective Coverage")
        for domain in DOMAINS:
            typer.echo(f"\n{domain}")
            for objective in [item for item in blueprint if item.domain == domain]:
                counts = objective_coverage_counts(conn, objective.objective_id)
                status = objective_coverage_status(counts)
                typer.echo(
                    f"- {objective.objective_id} {status}: chunks={counts['chunks']} "
                    f"trusted={counts['trusted_chunks']} tier1={counts['tier1_chunks']} "
                    f"cards={counts['flashcards']} questions={counts['quiz_questions']} {objective.objective_text}"
                )


@app.command("source-gaps")
def source_gaps() -> None:
    blueprint = load_blueprint()
    with _conn() as conn:
        typer.echo("Uncovered or weakly covered objectives")
        for objective in blueprint:
            counts = objective_coverage_counts(conn, objective.objective_id)
            status = objective_coverage_status(counts)
            if status in {"Uncovered", "Weak"}:
                typer.echo(
                    f"- {objective.objective_id} {status} [{objective.domain}]: "
                    f"chunks={counts['chunks']} trusted={counts['trusted_chunks']} {objective.objective_text}"
                )


@app.command("eval")
def eval_command(path: Path) -> None:
    settings = get_settings()
    items = load_eval_dataset(path)
    results = []
    with _conn() as conn:
        for index, item in enumerate(items, start=1):
            result = run_eval_item(
                conn,
                item,
                vector_backend=settings.vector_backend,
                qdrant_url=settings.qdrant_url,
                qdrant_collection=settings.qdrant_collection,
                embedding_model=settings.embedding_model,
            )
            results.append(result)
            status = "PASS" if result.passed else "FAIL"
            typer.echo(f"{status} {index}. {item.question}")
            typer.echo(f"  domain={result.answer.ccna_domain} confidence={result.answer.confidence_score:.2f}")
            if result.answer.citations:
                typer.echo(f"  citations={'; '.join(result.answer.citations)}")
            if result.failures:
                typer.echo(f"  failures={'; '.join(result.failures)}")
        generation_failures = evaluate_study_material_generation(
            conn,
            topic="VLANs",
            vector_backend=settings.vector_backend,
            qdrant_url=settings.qdrant_url,
            qdrant_collection=settings.qdrant_collection,
            embedding_model=settings.embedding_model,
        )
        if generation_failures:
            typer.echo("\nFAIL generated study material checks")
            for failure in generation_failures:
                typer.echo(f"  - {failure}")
        else:
            typer.echo("\nPASS generated study material checks")

    score = score_results(results)
    typer.echo(f"\nOverall score: {sum(1 for result in results if result.passed)}/{len(results)} ({score:.0%})")
    if any(not result.passed for result in results) or generation_failures:
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
