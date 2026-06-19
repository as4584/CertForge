from __future__ import annotations

from pathlib import Path

import typer

from certforge.app import db
from certforge.app.config import get_settings
from certforge.generation.chat import answer_question
from certforge.ingest.chunker import chunk_text
from certforge.ingest.pdf import extract_pdf
from certforge.ingest.text import extract_text_file
from certforge.ingest.web import extract_web
from certforge.evaluation import load_eval_dataset, run_eval_item, score_results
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
        )
        document_id = db.insert_document(conn, source_id=source_id, title=source_title, raw_text=text, path=path)
        chunks = chunk_text(text, max_tokens=settings.chunk_tokens, overlap=settings.chunk_overlap)
        payload = [
            {
                "document_id": document_id,
                "source_id": source_id,
                "text": chunk.text,
                "chunk_index": chunk.chunk_index,
                "page_number": chunk.page_number,
                "section_title": chunk.section_title,
                "ccna_domain": chunk.ccna_domain,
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
    _ingest_text(text, source_title=url, source_type="web", trust_tier=trust_tier, url=url, fetched_at=fetched_at)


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
def list_sources() -> None:
    with _conn() as conn:
        for row in conn.execute("SELECT id, title, source_type, trust_tier, created_at FROM sources ORDER BY id"):
            typer.echo(f"{row['id']}: tier {row['trust_tier']} {row['source_type']} - {row['title']}")


@app.command("list-documents")
def list_documents() -> None:
    with _conn() as conn:
        for row in conn.execute("SELECT id, title, path, created_at FROM documents ORDER BY id"):
            typer.echo(f"{row['id']}: {row['title']} ({row['path'] or 'stored text'})")


@app.command("show-chunk")
def show_chunk(chunk_id: int) -> None:
    with _conn() as conn:
        rows = db.fetch_chunk_metadata(conn, [chunk_id])
        if not rows:
            raise typer.BadParameter(f"No chunk found with id {chunk_id}")
        row = rows[0]
        typer.echo(f"{row['source_title']} / {row['document_title']} / {row['ccna_domain']}")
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


@app.command("make-flashcards")
def make_flashcards(topic: str = typer.Option(..., "--topic"), count: int = typer.Option(10, "--count")) -> None:
    settings = get_settings()
    with _conn() as conn:
        from certforge.generation.flashcards import make_flashcard_from_chunk

        for chunk in configured_hybrid_search(
            conn,
            topic,
            limit=count,
            vector_backend=settings.vector_backend,
            qdrant_url=settings.qdrant_url,
            qdrant_collection=settings.qdrant_collection,
            embedding_model=settings.embedding_model,
        ):
            try:
                card = make_flashcard_from_chunk(topic, chunk)
            except ValueError:
                continue
            typer.echo(f"Q: {card.front}\nA: {card.back}\nSources: {card.source_chunk_ids}\n")


@app.command("make-quiz")
def make_quiz(topic: str = typer.Option(..., "--topic"), count: int = typer.Option(10, "--count")) -> None:
    typer.echo("Quiz generation validation is scaffolded; full grounded distractor generation is next milestone.")
    typer.echo(f"Requested topic={topic}, count={count}")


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

    score = score_results(results)
    typer.echo(f"\nOverall score: {sum(1 for result in results if result.passed)}/{len(results)} ({score:.0%})")
    if any(not result.passed for result in results):
        raise typer.Exit(1)


if __name__ == "__main__":
    app()
