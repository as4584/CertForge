from __future__ import annotations

from datetime import datetime, timezone

from certforge.ingest.text import clean_text


def extract_web(url: str) -> tuple[str, str]:
    try:
        import trafilatura  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Web ingestion requires trafilatura. Install with `pip install trafilatura`.") from exc

    downloaded = trafilatura.fetch_url(url)
    if not downloaded:
        raise RuntimeError(f"Could not fetch {url}")
    extracted = trafilatura.extract(downloaded)
    if not extracted:
        raise RuntimeError(f"Could not extract article text from {url}")
    return clean_text(extracted), datetime.now(timezone.utc).isoformat()

