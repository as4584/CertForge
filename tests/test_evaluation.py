from pathlib import Path

from certforge.app import db
from certforge.app.models import Answer, RetrievedChunk, VerificationResult
from certforge.evaluation import EvalItem, evaluate_answer, evaluate_study_material_generation, load_eval_dataset, run_eval_item
from certforge.generation.chat import INSUFFICIENT
from certforge.ingest.chunker import chunk_text
from certforge.retrieval.vector import index_vectors


SAMPLE = """# VLAN Basics

An access port belongs to one VLAN and carries traffic for that single VLAN.
A trunk port carries traffic for multiple VLANs across one physical link.
IEEE 802.1Q tagging identifies which VLAN a frame belongs to while it traverses a trunk.

# DHCP Basics

DHCP automatically provides hosts with IP configuration such as IP address, subnet mask, default gateway, and DNS server.
"""


def seed_sample(tmp_path: Path):
    db_path = tmp_path / "certforge.sqlite3"
    db.init_db(db_path)
    conn = db.connect(db_path)
    source_id = db.insert_source(conn, title="Sample", source_type="text", trust_tier=2)
    document_id = db.insert_document(conn, source_id=source_id, title="Sample", raw_text=SAMPLE)
    chunks = chunk_text(SAMPLE, max_tokens=60, overlap=5)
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
    index_vectors(
        conn,
        chunk_ids=ids,
        texts=[item["text"] for item in payload],
        metadata=[],
        vector_backend="sqlite",
    )
    return conn


def test_eval_dataset_loading(tmp_path: Path):
    path = tmp_path / "eval.jsonl"
    path.write_text(
        '{"question":"Q?","expected_source_keywords":["x"],"expected_domain":"Unmapped",'
        '"minimum_confidence":0.1,"should_answer":true,"notes":"n"}\n',
        encoding="utf-8",
    )

    items = load_eval_dataset(path)

    assert len(items) == 1
    assert items[0].question == "Q?"


def test_positive_eval_pass(tmp_path: Path):
    conn = seed_sample(tmp_path)
    item = EvalItem(
        question="What is the difference between an access port and a trunk port?",
        expected_source_keywords=["access port", "trunk port"],
        expected_domain="Network Access",
        minimum_confidence=0.3,
        should_answer=True,
        notes="",
    )

    result = run_eval_item(
        conn,
        item,
        vector_backend="sqlite",
        qdrant_url="http://localhost:6333",
        qdrant_collection="unused",
        embedding_model="unused",
    )

    assert result.passed, result.failures


def test_negative_refusal_eval_pass(tmp_path: Path):
    conn = seed_sample(tmp_path)
    item = EvalItem(
        question="What port does DNS use?",
        expected_source_keywords=[],
        expected_domain="IP Services",
        minimum_confidence=0.0,
        should_answer=False,
        notes="",
    )

    result = run_eval_item(
        conn,
        item,
        vector_backend="sqlite",
        qdrant_url="http://localhost:6333",
        qdrant_collection="unused",
        embedding_model="unused",
    )

    assert result.passed, result.failures


def test_missing_citation_failure():
    item = EvalItem("Q?", ["access"], "Network Access", 0.1, True, "")
    answer = Answer(
        text="An access port belongs to one VLAN.",
        citations=[],
        confidence_score=0.8,
        verification_results=[VerificationResult("An access port belongs to one VLAN.", "supported", [1], "")],
        retrieved_chunks=[RetrievedChunk(1, "Sample", 2, "Sample", None, "Network Access", "access port", 1.0, "2.1")],
        ccna_domain="Network Access",
    )

    result = evaluate_answer(item, answer)

    assert not result.passed
    assert "missing citations" in result.failures


def test_confidence_threshold_failure():
    item = EvalItem("Q?", ["access"], "Network Access", 0.9, True, "")
    answer = Answer(
        text="An access port belongs to one VLAN.",
        citations=["Sample, chunk 1"],
        confidence_score=0.4,
        verification_results=[VerificationResult("An access port belongs to one VLAN.", "supported", [1], "")],
        retrieved_chunks=[RetrievedChunk(1, "Sample", 2, "Sample", None, "Network Access", "access port", 1.0, "2.1")],
        ccna_domain="Network Access",
    )

    result = evaluate_answer(item, answer)

    assert not result.passed
    assert any("below minimum" in failure for failure in result.failures)


def test_domain_mismatch_failure():
    item = EvalItem("Q?", [], "IP Services", 0.0, False, "")
    answer = Answer(INSUFFICIENT, [], 0.0, [], [], "Network Access")

    result = evaluate_answer(item, answer)

    assert not result.passed
    assert any("did not match expected" in failure for failure in result.failures)


def test_generated_study_material_eval_pass(tmp_path: Path):
    conn = seed_sample(tmp_path)

    failures = evaluate_study_material_generation(
        conn,
        topic="VLANs",
        vector_backend="sqlite",
        qdrant_url="http://localhost:6333",
        qdrant_collection="unused",
        embedding_model="unused",
    )

    assert failures == []
