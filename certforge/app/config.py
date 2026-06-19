from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path

VECTOR_BACKENDS = {"qdrant", "sqlite"}


@dataclass(frozen=True)
class Settings:
    data_dir: Path = Path("data")
    sqlite_path: Path = Path("data/certforge.sqlite3")
    vector_backend: str = "qdrant"
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "certforge_chunks"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    chunk_tokens: int = 220
    chunk_overlap: int = 45


def get_settings(data_dir: Path | None = None, db_path: Path | None = None) -> Settings:
    base = data_dir or Path("data")
    legacy_qdrant = os.getenv("CERTFORGE_USE_QDRANT")
    backend = os.getenv("CERTFORGE_VECTOR_BACKEND")
    if not backend and legacy_qdrant is not None:
        backend = "qdrant" if legacy_qdrant.lower() in {"1", "true", "yes"} else "sqlite"
    vector_backend = (backend or "qdrant").lower()
    if vector_backend not in VECTOR_BACKENDS:
        raise ValueError("CERTFORGE_VECTOR_BACKEND must be either 'qdrant' or 'sqlite'")
    return Settings(
        data_dir=base,
        sqlite_path=db_path or base / "certforge.sqlite3",
        vector_backend=vector_backend,
        qdrant_url=os.getenv("CERTFORGE_QDRANT_URL", "http://localhost:6333"),
        embedding_model=os.getenv("CERTFORGE_EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5"),
    )
