from certforge.app.models import RetrievedChunk
from certforge.retrieval.hybrid import merge_results


def chunk(chunk_id: int, score: float) -> RetrievedChunk:
    return RetrievedChunk(chunk_id, "src", 2, "doc", None, "Unmapped", "text", score)


def test_merge_deduplicates_and_combines_scores():
    merged = merge_results([chunk(1, 1.0), chunk(2, 0.5)], [chunk(1, 0.5)], limit=5)
    assert [item.chunk_id for item in merged] == [1, 2]
    assert merged[0].retrieval_score > merged[1].retrieval_score

