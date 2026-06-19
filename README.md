# CertForge

CertForge is a local-first AI study engine for certification work, starting with CCNA 200-301. It ingests trusted material, chunks it, indexes it with SQLite FTS5 and Qdrant vectors, then answers questions only from stored sources with citations and claim checks.

This is not a SaaS app. There are no users, auth, billing, teams, public APIs, rate limiting, or cloud-first workflows.

## Install on Ubuntu

```bash
cd CertForge
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

If you use `uv`:

```bash
cd CertForge
uv venv --python 3.11
source .venv/bin/activate
uv pip install -e ".[dev]"
```

## Start Qdrant

Qdrant is the default vector backend for normal local use.

```bash
docker run -p 6333:6333 \
  -v "$(pwd)/data/qdrant:/qdrant/storage" \
  qdrant/qdrant
```

In another terminal:

```bash
export CERTFORGE_VECTOR_BACKEND=qdrant
export CERTFORGE_EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
export CERTFORGE_QDRANT_URL=http://localhost:6333
```

Offline/test fallback:

```bash
export CERTFORGE_VECTOR_BACKEND=sqlite
```

Backward compatibility: `CERTFORGE_USE_QDRANT=1` still maps to Qdrant when `CERTFORGE_VECTOR_BACKEND` is not set.

## Initialize

```bash
certforge init
```

This creates `data/certforge.sqlite3` with sources, documents, chunks, FTS5 index triggers, cards, quizzes, chat, claims, and verification results.

## Ingest Sample CCNA Notes

The repo includes `data/sample_ccna_vlans.md`.

```bash
certforge ingest-text data/sample_ccna_vlans.md \
  --source-title "Sample CCNA VLAN Notes" \
  --trust-tier 2
```

Ingestion stores chunks in:

- SQLite `documents` and `chunks`
- SQLite FTS5 keyword index
- Qdrant collection `certforge_chunks`

## Ask Questions

```bash
certforge ask "What is the difference between an access port and a trunk port?" --show-chunks
certforge ask "What does 802.1Q tagging identify on a trunk?" --show-chunks
certforge ask "What does DHCP provide to hosts?" --show-chunks
```

`--show-chunks` prints retrieved chunks, citations, confidence, and claim verification results.

## Search and Inspect

```bash
certforge search "VLAN trunk"
certforge list-sources
certforge list-documents
certforge show-chunk 1
certforge verify-answer "An access port carries one VLAN." "access port VLAN"
```

## Trust Tiers

- Tier 1: Cisco official exam topics, Cisco official docs, RFCs, standards
- Tier 2: official cert guides, textbooks, vendor documentation
- Tier 3: respected instructors, course notes, transcripts, labs
- Tier 4: blogs, tutorials, forums
- Tier 5: random web content, AI notes, unsourced material

Trusted sources receive a retrieval boost and improve confidence.

## Truth Checks

CertForge uses explicit checks in code:

- answers without retrieved chunks are rejected
- lower-trust retrieved sources reduce confidence
- generated text is split into atomic claims
- citations are stripped before claim splitting
- claims are marked `supported`, `weakly_supported`, or `unsupported`
- unsupported answers are revised or replaced with the insufficient-material response
- flashcards and quiz questions are rejected when unsourced, vague, duplicated, or malformed

If stored material is insufficient, CertForge says:

> I do not have enough trusted source material to answer that confidently.

## Tests

Main suite, runnable without Qdrant:

```bash
python -m pytest
```

Optional Qdrant integration test:

```bash
export CERTFORGE_RUN_QDRANT_TESTS=1
export CERTFORGE_QDRANT_URL=http://localhost:6333
python -m pytest tests/test_qdrant_integration.py
```

## Current Limitations

- Answers are extractive and grounded, not yet LLM-synthesized.
- PDF page markers are extracted but not yet propagated into chunk `page_number`.
- Quiz generation is scaffolded with validation; full grounded distractor generation is a later milestone.
