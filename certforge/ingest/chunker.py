from __future__ import annotations

import re
from dataclasses import dataclass

from certforge.ccna.domains import map_ccna_domain


@dataclass(frozen=True)
class Chunk:
    text: str
    chunk_index: int
    page_number: int | None
    section_title: str | None
    ccna_domain: str
    token_count: int


HEADING_RE = re.compile(r"^(#{1,6}\s+.+|[A-Z][A-Za-z0-9 /:()-]{3,80})$")
PAGE_RE = re.compile(r"^Page\s+(\d+)$", re.IGNORECASE)


def tokenize(text: str) -> list[str]:
    return re.findall(r"\S+", text)


def chunk_text(text: str, *, max_tokens: int = 220, overlap: int = 45) -> list[Chunk]:
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    if overlap < 0 or overlap >= max_tokens:
        raise ValueError("overlap must be between 0 and max_tokens - 1")

    blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    chunks: list[Chunk] = []
    current: list[str] = []
    section_title: str | None = None
    page_number: int | None = None

    def flush() -> None:
        nonlocal current
        if not current:
            return
        body = " ".join(current).strip()
        words = tokenize(body)
        chunks.append(
            Chunk(
                text=body,
                chunk_index=len(chunks),
                page_number=page_number,
                section_title=section_title,
                ccna_domain=map_ccna_domain(body),
                token_count=len(words),
            )
        )
        current = words[-overlap:] if overlap else []

    for block in blocks:
        normalized_heading = block.removeprefix("#").strip()
        page_match = PAGE_RE.match(block)
        if page_match:
            if current:
                flush()
                current = []
            page_number = int(page_match.group(1))
            continue
        if "\n" not in block and HEADING_RE.match(block) and len(tokenize(block)) <= 10:
            if current:
                flush()
                current = []
            section_title = normalized_heading
            continue

        block_words = tokenize(block)
        if len(current) + len(block_words) > max_tokens:
            flush()
        if len(block_words) > max_tokens:
            for start in range(0, len(block_words), max_tokens - overlap):
                window = block_words[start : start + max_tokens]
                if not window:
                    continue
                body = " ".join(window)
                chunks.append(
                    Chunk(
                        text=body,
                        chunk_index=len(chunks),
                        page_number=page_number,
                        section_title=section_title,
                        ccna_domain=map_ccna_domain(body),
                        token_count=len(window),
                    )
                )
            current = []
        else:
            current.extend(block_words)
    if current:
        flush()
    return chunks
