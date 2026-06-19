import os
from pathlib import Path

import pytest

from certforge.app import db
from certforge.ingest.chunker import chunk_text
from certforge.retrieval.hybrid import configured_hybrid_search
from certforge.retrieval.vector import index_vectors


pytestmark = pytest.mark.skipif(
    os.getenv("CERTFORGE_RUN_QDRANT_TESTS") != "1",
    reason="Qdrant integration tests require CERTFORGE_RUN_QDRANT_TESTS=1 and a running Qdrant service.",
)


def test_qdrant_indexes_and_searches_sample(tmp_path: Path):
    db_path = tmp_path / "certforge.sqlite3"
    db.init_db(db_path)
    text = "An access port belongs to one VLAN. A trunk port carries multiple VLANs with 802.1Q tags."
    with db.connect(db_path) as conn:
        source_id = db.insert_source(conn, title="Sample", source_type="text", trust_tier=2)
        document_id = db.insert_document(conn, source_id=source_id, title="Sample", raw_text=text)
        chunks = chunk_text(text, max_tokens=20, overlap=3)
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
        result = index_vectors(
            conn,
            chunk_ids=ids,
            texts=[item["text"] for item in payload],
            metadata=[{"source_title": "Sample", "trust_tier": 2} for _ in payload],
            vector_backend="qdrant",
            qdrant_url=os.getenv("CERTFORGE_QDRANT_URL", "http://localhost:6333"),
            qdrant_collection="certforge_test_chunks",
        )

        assert result.backend == "qdrant"
        results = configured_hybrid_search(
            conn,
            "trunk VLAN",
            vector_backend="qdrant",
            qdrant_url=os.getenv("CERTFORGE_QDRANT_URL", "http://localhost:6333"),
            qdrant_collection="certforge_test_chunks",
        )
        assert results
