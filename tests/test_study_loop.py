from pathlib import Path

from typer.testing import CliRunner

from certforge.app import db
from certforge.app.cli import app
from certforge.ingest.chunker import chunk_text
from certforge.retrieval.vector import index_vectors


runner = CliRunner()


SAMPLE = """# VLAN Basics

An access port belongs to one VLAN and carries traffic for that single VLAN.
A trunk port carries traffic for multiple VLANs across one physical link.
IEEE 802.1Q tagging identifies which VLAN a frame belongs to while it traverses a trunk.

# DHCP Basics

DHCP automatically provides hosts with IP configuration such as IP address, subnet mask, default gateway, and DNS server.
"""


def seed_db(tmp_path: Path, monkeypatch):
    data_dir = tmp_path / "data"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CERTFORGE_VECTOR_BACKEND", "sqlite")
    db_path = data_dir / "certforge.sqlite3"
    db.init_db(db_path)
    with db.connect(db_path) as conn:
        source_id = db.insert_source(conn, title="Sample", source_type="text", trust_tier=2)
        document_id = db.insert_document(conn, source_id=source_id, title="Sample", raw_text=SAMPLE)
        chunks = chunk_text(SAMPLE, max_tokens=80, overlap=5)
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
        ids = db.insert_chunks(conn, payload)
        index_vectors(conn, chunk_ids=ids, texts=[item["text"] for item in payload], metadata=[], vector_backend="sqlite")
    return db_path


def test_flashcard_and_quiz_attempt_storage(tmp_path: Path, monkeypatch):
    db_path = seed_db(tmp_path, monkeypatch)

    result = runner.invoke(app, ["make-flashcards", "--topic", "VLANs", "--count", "3"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["make-quiz", "--topic", "VLANs", "--count", "2"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["review-flashcards", "--limit", "2", "--answers", "y,n"])
    assert result.exit_code == 0, result.output
    result = runner.invoke(app, ["take-quiz", "--answers", "1|1"])
    assert result.exit_code == 0, result.output

    with db.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM flashcards").fetchone()[0] >= 2
        assert conn.execute("SELECT COUNT(*) FROM quiz_questions").fetchone()[0] >= 1
        assert conn.execute("SELECT COUNT(*) FROM flashcard_reviews").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM quiz_attempts").fetchone()[0] >= 1


def test_study_report_output(tmp_path: Path, monkeypatch):
    seed_db(tmp_path, monkeypatch)
    runner.invoke(app, ["make-flashcards", "--topic", "VLANs", "--count", "2"])
    runner.invoke(app, ["make-quiz", "--topic", "VLANs", "--count", "1"])

    result = runner.invoke(app, ["study-report"])

    assert result.exit_code == 0, result.output
    assert "CertForge Study Report" in result.output
    assert "Chunks by domain" in result.output
    assert "Source trust distribution" in result.output
