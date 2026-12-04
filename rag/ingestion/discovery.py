"""Topic discovery: fetch recent papers for a query from arXiv and OpenAlex."""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Callable

from rag.ingestion.arxiv import fetch_arxiv
from rag.ingestion.openalex import fetch_openalex
from rag.ingestion.normalize import CanonicalPaper

logger = logging.getLogger("research_platform.discovery")

SUPPORTED_SOURCES = ("arxiv", "openalex")

_FETCHERS: dict[str, Callable[..., list[CanonicalPaper]]] = {
    "arxiv": fetch_arxiv,
    "openalex": fetch_openalex,
}


async def fetch_topic(
    query: str,
    sources: list[str] | None = None,
    limit: int = 10,
    timeout: int = 30,
) -> tuple[list[CanonicalPaper], dict[str, str]]:
    """Fetch recent papers for *query* from every requested source concurrently.

    Returns the merged canonical records plus a mapping of source -> error
    message for any source that failed. Failures are isolated so one
    unavailable provider never blocks results from the other.
    """
    query = (query or "").strip()
    if not query:
        return [], {}

    requested = [s.lower() for s in (sources or SUPPORTED_SOURCES) if s.lower() in _FETCHERS]
    if not requested:
        requested = list(SUPPORTED_SOURCES)

    async def _fetch(source: str) -> tuple[str, list[CanonicalPaper] | Exception]:
        try:
            records = await asyncio.to_thread(_FETCHERS[source], query, limit, timeout)
            return source, records
        except Exception as exc:  # noqa: BLE001 - isolate provider failures
            logger.warning("%s fetch failed for %r: %s", source, query, exc)
            return source, exc

    results = await asyncio.gather(*(_fetch(source) for source in requested))

    records: list[CanonicalPaper] = []
    errors: dict[str, str] = {}
    for source, outcome in results:
        if isinstance(outcome, Exception):
            errors[source] = str(outcome)
        else:
            records.extend(outcome)

    # Exclude future-dated records (e.g. ahead-of-print journal issues) and sort newest first.
    today_utc = datetime.now(timezone.utc).date()
    records = [p for p in records if p.published_at.astimezone(timezone.utc).date() <= today_utc]
    records.sort(key=lambda p: p.published_at, reverse=True)
    return records, errors
