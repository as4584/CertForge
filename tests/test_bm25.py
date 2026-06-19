from certforge.retrieval.bm25 import fts_query


def test_fts_query_strips_question_punctuation():
    query = fts_query("What is a trunk port?")
    assert "?" not in query
    assert '"trunk"' in query
    assert '"port"' in query
