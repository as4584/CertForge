from pathlib import Path

from typer.testing import CliRunner

from certforge.app import db
from certforge.app.cli import app
from certforge.ccna.domains import DOMAINS
from certforge.ccna.sources import (
    build_coverage_pack_candidates,
    classify_candidate,
    collect_candidates,
    is_whitelisted_tier1_url,
    load_candidates,
    map_objective,
)


runner = CliRunner()


def test_cisco_official_urls_are_tier1():
    tier, status, _ = classify_candidate(
        "https://www.cisco.com/site/us/en/learn/training-certifications/certifications/enterprise/ccna/index.html",
        "CCNA",
    )
    assert tier == 1
    assert status == "pending_review"
    assert is_whitelisted_tier1_url("https://learningnetwork.cisco.com/s/ccna-exam-topics")


def test_non_whitelisted_urls_are_rejected_or_low_trust():
    tier, status, _ = classify_candidate("https://example.com/ccna-vlans", "CCNA VLAN tutorial")
    assert tier > 1
    assert status == "rejected"


def test_exam_dump_like_urls_are_rejected():
    tier, status, reason = classify_candidate("https://example.com/ccna-actual-exam-dumps", "Real exam questions")
    assert tier == 5
    assert status == "rejected"
    assert "exam" in reason.lower()


def test_chunks_map_to_objectives_when_obvious():
    assert map_objective("Configure VLANs on access ports across multiple switches", "Network Access") == "2.1"
    assert map_objective("DHCP provides IP address and DNS server information", "IP Services") == "4.3"


def test_uncovered_objectives_are_reported(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db.init_db(Path("data/certforge.sqlite3"))
    result = runner.invoke(app, ["source-gaps"])
    assert result.exit_code == 0, result.output
    assert "Uncovered" in result.output


def test_collect_sources_writes_pending_candidates():
    candidates = collect_candidates("ccna", "Network Fundamentals")
    assert candidates
    assert all(candidate.status == "pending_review" for candidate in candidates)


def test_every_ccna_domain_can_be_listed(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db.init_db(Path("data/certforge.sqlite3"))

    result = runner.invoke(app, ["objective-coverage"])

    assert result.exit_code == 0, result.output
    for domain in DOMAINS:
        assert domain in result.output


def test_build_coverage_pack_keeps_candidates_pending_and_deduped(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    first = runner.invoke(app, ["build-coverage-pack", "--cert", "ccna"])
    second = runner.invoke(app, ["build-coverage-pack", "--cert", "ccna"])

    assert first.exit_code == 0, first.output
    assert second.exit_code == 0, second.output
    candidates = load_candidates(Path("data/source_candidates/ccna_sources.jsonl"))
    urls = [candidate.url for candidate in candidates]
    assert candidates
    assert len(urls) == len(set(urls))
    assert all(candidate.status == "pending_review" for candidate in candidates)
    assert len(candidates) == len(build_coverage_pack_candidates("ccna"))


def test_unreviewed_sources_are_not_ingested(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db.init_db(Path("data/certforge.sqlite3"))
    runner.invoke(app, ["build-coverage-pack", "--cert", "ccna"])

    result = runner.invoke(app, ["ingest-approved-sources"])

    assert result.exit_code == 0, result.output
    assert "No approved sources to ingest" in result.output
    with db.connect(Path("data/certforge.sqlite3")) as conn:
        assert conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == 0


def _seed_objective_chunks(tmp_path: Path, *, objective_id: str, count: int, trust_tier: int = 2) -> None:
    db_path = tmp_path / "data" / "certforge.sqlite3"
    db.init_db(db_path)
    with db.connect(db_path) as conn:
        source_id = db.insert_source(conn, title="Trusted VLAN Notes", source_type="text", trust_tier=trust_tier)
        document_id = db.insert_document(conn, source_id=source_id, title="Trusted VLAN Notes", raw_text="VLAN notes")
        db.insert_chunks(
            conn,
            [
                {
                    "document_id": document_id,
                    "source_id": source_id,
                    "text": f"VLAN access port objective evidence chunk {index}. Access ports belong to one VLAN.",
                    "chunk_index": index,
                    "page_number": None,
                    "section_title": "VLANs",
                    "ccna_domain": "Network Access",
                    "objective_id": objective_id,
                    "token_count": 12,
                }
                for index in range(count)
            ],
        )


def test_weak_objectives_are_detected(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _seed_objective_chunks(tmp_path, objective_id="2.1", count=1)

    result = runner.invoke(app, ["source-gaps"])

    assert result.exit_code == 0, result.output
    assert "2.1 Weak" in result.output


def test_objective_flashcards_refuse_when_coverage_is_insufficient(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CERTFORGE_VECTOR_BACKEND", "sqlite")
    _seed_objective_chunks(tmp_path, objective_id="2.1", count=2)

    result = runner.invoke(app, ["make-flashcards", "--objective-id", "2.1", "--count", "3"])

    assert result.exit_code == 1
    assert "weak or no coverage" in result.output


def test_objective_quiz_refuses_when_coverage_is_insufficient(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CERTFORGE_VECTOR_BACKEND", "sqlite")
    _seed_objective_chunks(tmp_path, objective_id="2.1", count=2)

    result = runner.invoke(app, ["make-quiz", "--objective-id", "2.1", "--count", "3"])

    assert result.exit_code == 1
    assert "weak or no coverage" in result.output
