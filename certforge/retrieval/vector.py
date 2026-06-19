from __future__ import annotations

import hashlib
import math
import sqlite3
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from certforge.app import db
from certforge.app.models import RetrievedChunk
from certforge.truth.source_quality import trust_boost


class HashEmbeddingProvider:
    """Deterministic local embedding fallback for tests and offline first-run use."""

    provider_name = "hash-local-v1"

    def __init__(self, dimensions: int = 128) -> None:
        self.dimensions = dimensions

    def embed(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        words = [word.lower() for word in text.split()]
        counts = Counter(words)
        for word, count in counts.items():
            digest = hashlib.sha256(word.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign * float(count)
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]


class SentenceTransformerEmbeddingProvider:
    provider_name: str

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
        except ImportError as exc:
            raise RuntimeError("sentence-transformers is not installed") from exc
        self.provider_name = model_name
        try:
            self._model = SentenceTransformer(model_name, local_files_only=True)
        except Exception:
            self._model = SentenceTransformer(model_name)

    def embed(self, text: str) -> list[float]:
        vector = self._model.encode(text, normalize_embeddings=True, show_progress_bar=False)
        return [float(value) for value in vector.tolist()]


@dataclass(frozen=True)
class VectorIndexResult:
    provider: str
    backend: str
    fallback_reason: str | None = None


@lru_cache(maxsize=4)
def get_sentence_transformer_provider(model_name: str) -> SentenceTransformerEmbeddingProvider:
    return SentenceTransformerEmbeddingProvider(model_name)


def cosine(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    return sum(a * b for a, b in zip(left, right)) / (
        math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right)) or 1.0
    )


def store_sqlite_vectors(
    conn: sqlite3.Connection,
    chunk_ids: Iterable[int],
    texts: Iterable[str],
    *,
    provider: HashEmbeddingProvider | None = None,
) -> None:
    embedder = provider or HashEmbeddingProvider()
    for chunk_id, text in zip(chunk_ids, texts):
        conn.execute(
            """
            INSERT INTO chunk_vectors(chunk_id, embedding_json, provider, updated_at)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(chunk_id) DO UPDATE SET
              embedding_json = excluded.embedding_json,
              provider = excluded.provider,
              updated_at = CURRENT_TIMESTAMP
            """,
            (chunk_id, db.dump_json(embedder.embed(text)), embedder.provider_name),
        )


def store_qdrant_vectors(
    *,
    collection_name: str,
    url: str,
    chunk_ids: Iterable[int],
    texts: Iterable[str],
    metadata: Iterable[dict[str, object]],
    provider: SentenceTransformerEmbeddingProvider,
) -> None:
    try:
        from qdrant_client import QdrantClient  # type: ignore
        from qdrant_client.models import Distance, PointStruct, VectorParams  # type: ignore
    except ImportError as exc:
        raise RuntimeError("qdrant-client is not installed") from exc

    ids = list(chunk_ids)
    text_list = list(texts)
    metadata_list = list(metadata)
    vectors = [provider.embed(text) for text in text_list]
    if not vectors:
        return

    client = QdrantClient(url=url)
    existing = {collection.name for collection in client.get_collections().collections}
    if collection_name not in existing:
        client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(size=len(vectors[0]), distance=Distance.COSINE),
        )
    points = [
        PointStruct(id=chunk_id, vector=vector, payload={"chunk_id": chunk_id, "text": text, **meta})
        for chunk_id, vector, text, meta in zip(ids, vectors, text_list, metadata_list)
    ]
    client.upsert(collection_name=collection_name, points=points)


def index_vectors(
    conn: sqlite3.Connection,
    *,
    chunk_ids: Iterable[int],
    texts: Iterable[str],
    metadata: Iterable[dict[str, object]],
    vector_backend: str = "qdrant",
    qdrant_url: str = "http://localhost:6333",
    qdrant_collection: str = "certforge_chunks",
    embedding_model: str = "BAAI/bge-small-en-v1.5",
) -> VectorIndexResult:
    ids = list(chunk_ids)
    text_list = list(texts)
    metadata_list = list(metadata)
    if vector_backend == "qdrant":
        try:
            provider = get_sentence_transformer_provider(embedding_model)
            store_qdrant_vectors(
                collection_name=qdrant_collection,
                url=qdrant_url,
                chunk_ids=ids,
                texts=text_list,
                metadata=metadata_list,
                provider=provider,
            )
            store_sqlite_vectors(conn, ids, text_list, provider=HashEmbeddingProvider())
            return VectorIndexResult(provider=provider.provider_name, backend="qdrant")
        except Exception as exc:
            store_sqlite_vectors(conn, ids, text_list, provider=HashEmbeddingProvider())
            return VectorIndexResult(
                provider=HashEmbeddingProvider.provider_name,
                backend="sqlite",
                fallback_reason=str(exc),
            )
    if vector_backend != "sqlite":
        raise ValueError("vector_backend must be either 'qdrant' or 'sqlite'")

    store_sqlite_vectors(conn, ids, text_list, provider=HashEmbeddingProvider())
    return VectorIndexResult(provider=HashEmbeddingProvider.provider_name, backend="sqlite")


def _rows_to_retrieved(
    rows: Sequence[sqlite3.Row],
    *,
    scores: dict[int, float],
) -> list[RetrievedChunk]:
    results: list[RetrievedChunk] = []
    for row in rows:
        chunk_id = int(row["chunk_id"])
        score = scores.get(chunk_id, 0.0) * trust_boost(int(row["source_tier"]))
        if score <= 0:
            continue
        results.append(
            RetrievedChunk(
                chunk_id=chunk_id,
                source_title=row["source_title"],
                source_tier=int(row["source_tier"]),
                document_title=row["document_title"],
                page_number=row["page_number"],
                ccna_domain=row["ccna_domain"],
                text=row["text"],
                retrieval_score=score,
                objective_id=row["objective_id"],
            )
        )
    return sorted(results, key=lambda item: item.retrieval_score, reverse=True)


def sqlite_vector_search(
    conn: sqlite3.Connection,
    query: str,
    *,
    limit: int = 8,
    provider: HashEmbeddingProvider | None = None,
) -> list[RetrievedChunk]:
    embedder = provider or HashEmbeddingProvider()
    query_vector = embedder.embed(query)
    rows = conn.execute(
        """
        SELECT chunks.id AS chunk_id, sources.title AS source_title, sources.trust_tier AS source_tier,
               documents.title AS document_title, chunks.page_number, chunks.ccna_domain, chunks.objective_id, chunks.text,
               chunk_vectors.embedding_json
        FROM chunk_vectors
        JOIN chunks ON chunks.id = chunk_vectors.chunk_id
        JOIN sources ON sources.id = chunks.source_id
        JOIN documents ON documents.id = chunks.document_id
        """
    ).fetchall()
    scores: dict[int, float] = {}
    for row in rows:
        scores[int(row["chunk_id"])] = cosine(query_vector, db.load_json(row["embedding_json"]))
    return _rows_to_retrieved(rows, scores=scores)[:limit]


def qdrant_vector_search(
    conn: sqlite3.Connection,
    query: str,
    *,
    limit: int = 8,
    qdrant_url: str = "http://localhost:6333",
    qdrant_collection: str = "certforge_chunks",
    embedding_model: str = "BAAI/bge-small-en-v1.5",
) -> list[RetrievedChunk]:
    try:
        from qdrant_client import QdrantClient  # type: ignore
    except ImportError as exc:
        raise RuntimeError("qdrant-client is not installed") from exc

    provider = get_sentence_transformer_provider(embedding_model)
    query_vector = provider.embed(query)
    client = QdrantClient(url=qdrant_url)

    if hasattr(client, "query_points"):
        response = client.query_points(collection_name=qdrant_collection, query=query_vector, limit=limit)
        points = response.points
    else:
        points = client.search(collection_name=qdrant_collection, query_vector=query_vector, limit=limit)

    ids = [int(point.id) for point in points]
    if not ids:
        return []
    scores = {int(point.id): float(point.score) for point in points}
    rows = db.fetch_chunk_metadata(conn, ids)
    return _rows_to_retrieved(rows, scores=scores)[:limit]


def vector_search(
    conn: sqlite3.Connection,
    query: str,
    *,
    limit: int = 8,
    vector_backend: str = "qdrant",
    qdrant_url: str = "http://localhost:6333",
    qdrant_collection: str = "certforge_chunks",
    embedding_model: str = "BAAI/bge-small-en-v1.5",
    fallback_to_sqlite: bool = True,
) -> list[RetrievedChunk]:
    if vector_backend == "sqlite":
        return sqlite_vector_search(conn, query, limit=limit)
    if vector_backend != "qdrant":
        raise ValueError("vector_backend must be either 'qdrant' or 'sqlite'")
    try:
        return qdrant_vector_search(
            conn,
            query,
            limit=limit,
            qdrant_url=qdrant_url,
            qdrant_collection=qdrant_collection,
            embedding_model=embedding_model,
        )
    except Exception:
        if not fallback_to_sqlite:
            raise
        return sqlite_vector_search(conn, query, limit=limit)
