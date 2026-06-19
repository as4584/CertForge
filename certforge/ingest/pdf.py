from __future__ import annotations

from pathlib import Path

from certforge.ingest.text import clean_text


def extract_pdf(path: Path) -> str:
    try:
        import fitz  # type: ignore
    except ImportError as exc:
        raise RuntimeError("PDF ingestion requires PyMuPDF. Install with `pip install PyMuPDF`.") from exc

    parts: list[str] = []
    with fitz.open(path) as doc:
        for page_index, page in enumerate(doc, start=1):
            parts.append(f"\n\nPage {page_index}\n{page.get_text()}")
    return clean_text("\n".join(parts))

