from pathlib import Path

from typer.testing import CliRunner

from certforge.app import db
from certforge.app.cli import app
from certforge.ccna.sources import classify_candidate, collect_candidates, is_whitelisted_tier1_url, map_objective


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
    assert "uncovered" in result.output


def test_collect_sources_writes_pending_candidates():
    candidates = collect_candidates("ccna", "Network Fundamentals")
    assert candidates
    assert all(candidate.status == "pending_review" for candidate in candidates)
