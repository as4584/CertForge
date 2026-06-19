from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Any


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  author TEXT,
  url TEXT,
  source_type TEXT NOT NULL,
  trust_tier INTEGER NOT NULL CHECK (trust_tier BETWEEN 1 AND 5),
  source_domain TEXT,
  fetched_at TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  notes TEXT
);

CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  path TEXT,
  raw_text TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS chunks (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  text TEXT NOT NULL,
  chunk_index INTEGER NOT NULL,
  page_number INTEGER,
  section_title TEXT,
  ccna_domain TEXT NOT NULL DEFAULT 'Unmapped',
  objective_id TEXT,
  token_count INTEGER NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
  text,
  source_title UNINDEXED,
  document_title UNINDEXED,
  content='chunks',
  content_rowid='id'
);

CREATE TABLE IF NOT EXISTS chunk_vectors (
  chunk_id INTEGER PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE,
  embedding_json TEXT NOT NULL,
  provider TEXT NOT NULL,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS flashcards (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  front TEXT NOT NULL,
  back TEXT NOT NULL,
  source_chunk_ids TEXT NOT NULL,
  source_title TEXT NOT NULL DEFAULT '',
  ccna_domain TEXT NOT NULL,
  objective_id TEXT,
  difficulty TEXT NOT NULL DEFAULT 'medium',
  confidence_score REAL NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS quizzes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  topic TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS quiz_questions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quiz_id INTEGER REFERENCES quizzes(id) ON DELETE CASCADE,
  question TEXT NOT NULL,
  question_type TEXT NOT NULL,
  choices TEXT,
  correct_answer TEXT NOT NULL,
  explanation TEXT NOT NULL,
  source_chunk_ids TEXT NOT NULL,
  source_title TEXT NOT NULL DEFAULT '',
  ccna_domain TEXT NOT NULL,
  objective_id TEXT,
  difficulty TEXT NOT NULL DEFAULT 'medium',
  confidence_score REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS flashcard_reviews (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  flashcard_id INTEGER NOT NULL REFERENCES flashcards(id) ON DELETE CASCADE,
  remembered INTEGER NOT NULL CHECK (remembered IN (0, 1)),
  ccna_domain TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS quiz_attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  quiz_id INTEGER REFERENCES quizzes(id) ON DELETE SET NULL,
  quiz_question_id INTEGER NOT NULL REFERENCES quiz_questions(id) ON DELETE CASCADE,
  selected_answer TEXT NOT NULL,
  is_correct INTEGER NOT NULL CHECK (is_correct IN (0, 1)),
  ccna_domain TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS chat_sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS chat_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER REFERENCES chat_sessions(id) ON DELETE CASCADE,
  role TEXT NOT NULL,
  content TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS claims (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  answer_text TEXT NOT NULL,
  claim_text TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS verification_results (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  claim_id INTEGER NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
  status TEXT NOT NULL,
  supporting_chunk_ids TEXT NOT NULL,
  explanation TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
  INSERT INTO chunks_fts(rowid, text, source_title, document_title)
  SELECT new.id, new.text, sources.title, documents.title
  FROM sources, documents
  WHERE sources.id = new.source_id AND documents.id = new.document_id;
END;

CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
  INSERT INTO chunks_fts(chunks_fts, rowid, text, source_title, document_title)
  VALUES('delete', old.id, old.text, '', '');
END;

CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
  INSERT INTO chunks_fts(chunks_fts, rowid, text, source_title, document_title)
  VALUES('delete', old.id, old.text, '', '');
  INSERT INTO chunks_fts(rowid, text, source_title, document_title)
  SELECT new.id, new.text, sources.title, documents.title
  FROM sources, documents
  WHERE sources.id = new.source_id AND documents.id = new.document_id;
END;
"""


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: Path) -> None:
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)
        ensure_columns(conn)


def ensure_columns(conn: sqlite3.Connection) -> None:
    table_columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(flashcards)").fetchall()
    }
    if "source_title" not in table_columns:
        conn.execute("ALTER TABLE flashcards ADD COLUMN source_title TEXT NOT NULL DEFAULT ''")
    if "objective_id" not in table_columns:
        conn.execute("ALTER TABLE flashcards ADD COLUMN objective_id TEXT")
    table_columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(quiz_questions)").fetchall()
    }
    if "source_title" not in table_columns:
        conn.execute("ALTER TABLE quiz_questions ADD COLUMN source_title TEXT NOT NULL DEFAULT ''")
    if "objective_id" not in table_columns:
        conn.execute("ALTER TABLE quiz_questions ADD COLUMN objective_id TEXT")
    table_columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(sources)").fetchall()
    }
    if "source_domain" not in table_columns:
        conn.execute("ALTER TABLE sources ADD COLUMN source_domain TEXT")
    table_columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(chunks)").fetchall()
    }
    if "objective_id" not in table_columns:
        conn.execute("ALTER TABLE chunks ADD COLUMN objective_id TEXT")


def insert_source(
    conn: sqlite3.Connection,
    *,
    title: str,
    source_type: str,
    trust_tier: int,
    author: str | None = None,
    url: str | None = None,
    fetched_at: str | None = None,
    notes: str | None = None,
    source_domain: str | None = None,
) -> int:
    cur = conn.execute(
        """
        INSERT INTO sources(title, author, url, source_type, trust_tier, source_domain, fetched_at, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (title, author, url, source_type, trust_tier, source_domain, fetched_at, notes),
    )
    return int(cur.lastrowid)


def insert_document(
    conn: sqlite3.Connection,
    *,
    source_id: int,
    title: str,
    raw_text: str,
    path: str | None = None,
) -> int:
    cur = conn.execute(
        "INSERT INTO documents(source_id, title, path, raw_text) VALUES (?, ?, ?, ?)",
        (source_id, title, path, raw_text),
    )
    return int(cur.lastrowid)


def insert_chunks(conn: sqlite3.Connection, chunks: Iterable[dict[str, Any]]) -> list[int]:
    ids: list[int] = []
    for chunk in chunks:
        cur = conn.execute(
            """
            INSERT INTO chunks(
              document_id, source_id, text, chunk_index, page_number, section_title,
              ccna_domain, objective_id, token_count
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                chunk["document_id"],
                chunk["source_id"],
                chunk["text"],
                chunk["chunk_index"],
                chunk.get("page_number"),
                chunk.get("section_title"),
                chunk["ccna_domain"],
                chunk.get("objective_id"),
                chunk["token_count"],
            ),
        )
        ids.append(int(cur.lastrowid))
    return ids


def fetch_chunk_metadata(conn: sqlite3.Connection, chunk_ids: Iterable[int]) -> list[sqlite3.Row]:
    ids = list(chunk_ids)
    if not ids:
        return []
    placeholders = ",".join("?" for _ in ids)
    return list(
        conn.execute(
            f"""
            SELECT chunks.*, sources.title AS source_title, sources.trust_tier AS source_tier,
                   documents.title AS document_title
            FROM chunks
            JOIN sources ON sources.id = chunks.source_id
            JOIN documents ON documents.id = chunks.document_id
            WHERE chunks.id IN ({placeholders})
            """,
            ids,
        )
    )


def dump_json(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"))


def load_json(value: str) -> Any:
    return json.loads(value)
