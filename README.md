# CertForge

CertForge is a local-first AI study engine for certification work, starting with CCNA 200-301. It ingests trusted material, chunks it, indexes it with SQLite FTS5 and Qdrant vectors, then answers questions only from stored sources with citations and claim checks.

This is not a SaaS app. There are no users, auth, billing, teams, public APIs, rate limiting, or cloud-first workflows.

## Install on Linux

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

## Install on Windows PowerShell

```powershell
cd CertForge
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Start Qdrant

Qdrant is the default vector backend for normal local use.

```bash
docker run -p 6333:6333 \
  -v "$(pwd)/data/qdrant:/qdrant/storage" \
  qdrant/qdrant
```

Windows PowerShell:

```powershell
docker run -p 6333:6333 `
  -v "${PWD}\data\qdrant:/qdrant/storage" `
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

Windows PowerShell:

```powershell
$env:CERTFORGE_VECTOR_BACKEND = "qdrant"
$env:CERTFORGE_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
$env:CERTFORGE_QDRANT_URL = "http://localhost:6333"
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

Windows PowerShell:

```powershell
certforge ingest-text data\sample_ccna_vlans.md `
  --source-title "Sample CCNA VLAN Notes" `
  --trust-tier 2
```

Ingestion stores chunks in:

- SQLite `documents` and `chunks`
- SQLite FTS5 keyword index
- Qdrant collection `certforge_chunks`

## Tier 1 Source Collection

CertForge treats these domains as trusted Tier 1 source candidates:

- `cisco.com`
- `learningnetwork.cisco.com`
- `learningcontent.cisco.com`
- `netacad.com`
- `rfc-editor.org`
- `ietf.org`

Never ingest exam dumps, pirated books, leaked questions, or "actual exam questions." CertForge rejects dump-like URLs and does not mark random blogs/forums as Tier 1.

Collect official source candidates from the curated seed list for one domain:

```bash
certforge collect-sources --cert ccna --domain "Network Access"
```

Windows PowerShell uses the same command:

```powershell
certforge collect-sources --cert ccna --domain "Network Access"
```

Supported CCNA domains:

```bash
certforge collect-sources --cert ccna --domain "Network Fundamentals"
certforge collect-sources --cert ccna --domain "Network Access"
certforge collect-sources --cert ccna --domain "IP Connectivity"
certforge collect-sources --cert ccna --domain "IP Services"
certforge collect-sources --cert ccna --domain "Security Fundamentals"
certforge collect-sources --cert ccna --domain "Automation and Programmability"
```

Build a full pending review queue across the CCNA blueprint:

```bash
certforge build-coverage-pack --cert ccna
```

`build-coverage-pack` iterates over the local CCNA blueprint, adds deduped Tier 1 candidates, and leaves everything as `pending_review`. It never auto-ingests unreviewed sources.

Candidates are saved to `data/source_candidates/ccna_sources.jsonl` with `pending_review` status. Review them manually:

```bash
certforge review-sources
```

The review screen shows the URL, title, proposed domain, proposed objective ID, source domain, trust tier, reason, and any warning for broad or weak mappings. Approve only sources you actually want in the study corpus.

For scripted local testing only, not real studying:

```bash
certforge review-sources --approve-all
```

Fetch and ingest only approved Tier 1 candidates:

```bash
certforge ingest-approved-sources
```

Approved source ingestion stores the URL, title, fetched timestamp, trust tier, source domain, chunks, FTS5 entries, and vector embeddings. Web content is never used for answers until it has been saved, reviewed, ingested, and cited.

## Blueprint Coverage

The CCNA 200-301 v1.1 blueprint lives at `data/blueprints/ccna_200_301_v1_1.json`.

Show objective-level coverage:

```bash
certforge objective-coverage
```

Show uncovered or weakly covered objectives:

```bash
certforge source-gaps
```

Coverage reports include chunks, flashcards, and quiz questions per objective.

Coverage status means:

- `Uncovered`: 0 chunks
- `Weak`: 1-2 chunks, or more chunks without enough trusted evidence
- `Covered`: 3+ chunks from trusted sources
- `Strong`: 5+ chunks with at least one Tier 1 source

Use `source-gaps` after every ingest pass to decide what to collect next.

## Ask Questions

```bash
certforge ask "What is the difference between an access port and a trunk port?" --show-chunks
certforge ask "What does 802.1Q tagging identify on a trunk?" --show-chunks
certforge ask "What does DHCP provide to hosts?" --show-chunks
```

`--show-chunks` prints retrieved chunks, citations, confidence, and claim verification results.

## Generate Flashcards

Linux/macOS and Windows PowerShell:

```bash
certforge make-flashcards --topic "VLANs" --count 20
```

Cards are generated only from retrieved chunks and stored in SQLite with source chunk IDs, source title, CCNA domain, difficulty, and confidence.

Generate by objective after coverage reaches `Covered` or `Strong`:

```bash
certforge make-flashcards --objective-id "2.1" --count 20
```

If the objective has weak or no trusted coverage, CertForge refuses and tells you to ingest more trusted sources.

## Make Quizzes

Linux/macOS and Windows PowerShell:

```bash
certforge make-quiz --topic "VLANs" --count 10
```

The first quiz format is multiple choice. Questions are grounded in retrieved chunks and stored with choices, correct answer, explanation, source title, chunk IDs, CCNA domain, difficulty, and confidence.

Generate a quiz by objective after coverage reaches `Covered` or `Strong`:

```bash
certforge make-quiz --objective-id "2.1" --count 10
```

## Review And Practice

Interactive flashcard review:

```bash
certforge review-flashcards
```

Noninteractive flashcard review for tests or scripted practice:

```bash
certforge review-flashcards --limit 5 --answers y,n,y,y,n
```

Interactive quiz:

```bash
certforge take-quiz
```

Noninteractive quiz:

```bash
certforge take-quiz --answers "1|2|1"
```

## Study Report

```bash
certforge study-report
```

The report shows source/document/chunk counts, chunks/cards/questions by CCNA domain, recent quiz and flashcard performance, weak domains, and source trust distribution.

## Search and Inspect

```bash
certforge search "VLAN trunk"
certforge list-sources --trust-tier 2
certforge list-documents
certforge list-chunks --domain "Network Access"
certforge show-chunk 1
certforge verify-answer "An access port carries one VLAN." "access port VLAN"
```

## Run Evaluations

CertForge includes a small CCNA grounding eval at `data/evals/ccna_vlan_eval.jsonl`.

Linux/macOS:

```bash
certforge eval data/evals/ccna_vlan_eval.jsonl
```

Windows PowerShell:

```powershell
certforge eval data\evals\ccna_vlan_eval.jsonl
```

The eval harness checks:

- answers are refused when source material is insufficient
- citations exist when an answer is expected
- confidence meets the item threshold
- retrieved chunks contain expected source keywords
- unsupported claims are flagged
- the best-effort CCNA domain matches the expected domain
- generated flashcards and quiz questions include citations and mapped domains

Expected output shape:

```text
PASS 1. What is the difference between an access port and a trunk port?
  domain=Network Access confidence=0.70
  citations=Sample CCNA VLAN Notes, chunk 1
...
PASS generated study material checks

Overall score: 9/9 (100%)
```

The command exits non-zero if any eval item fails.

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
- Study generation is deterministic and template-based; richer LLM-assisted generation is a later milestone.
