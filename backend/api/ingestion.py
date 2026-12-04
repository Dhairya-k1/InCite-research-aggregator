from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.connection import get_db
from rag.ingestion.arxiv import fetch_arxiv
from rag.ingestion.discovery import SUPPORTED_SOURCES, fetch_topic
from rag.ingestion.openalex import fetch_openalex
from rag.ingestion.service import ingestion_service

router = APIRouter(prefix="/ingestion", tags=["Ingestion"])


@router.post("/discover", summary="Discover Recent Papers By Topic")
async def discover_topic(
    query: str = Query(..., min_length=2, description="Research topic, e.g. 'speculative decoding'"),
    limit: int = Query(10, ge=1, le=50, description="Papers to fetch per source"),
    sources: str = Query(
        ",".join(SUPPORTED_SOURCES),
        description="Comma-separated sources to search (arxiv, openalex)",
    ),
    db: AsyncSession = Depends(get_db),
):
    """Fetch the most recent papers for a topic from arXiv and OpenAlex, then ingest them.

    Both providers are queried concurrently and deduplicated against the local
    corpus. A provider outage is reported per-source instead of failing the call.
    """
    requested = [s.strip().lower() for s in sources.split(",") if s.strip()]
    if not requested:
        raise HTTPException(status_code=400, detail="At least one source is required")

    records, errors = await fetch_topic(query, sources=requested, limit=limit)
    if not records and errors:
        detail = "; ".join(f"{src}: {msg}" for src, msg in errors.items())
        raise HTTPException(status_code=502, detail=f"All sources failed for '{query}' ({detail})")

    result = await ingestion_service.ingest(db, records)
    result["query"] = query
    result["sources"] = requested
    result["source_errors"] = errors
    return result


@router.post("/{source}")
async def ingest_source(source: str, query: str = Query(..., min_length=2), limit: int = Query(10, ge=1, le=50),
                        db: AsyncSession = Depends(get_db)):
    try:
        records = fetch_arxiv(query, limit) if source.lower() == "arxiv" else fetch_openalex(query, limit) if source.lower() == "openalex" else None
        if records is None:
            raise HTTPException(status_code=400, detail="Supported sources are arxiv and openalex")
        return await ingestion_service.ingest(db, records)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"{source} ingestion failed: {exc}") from exc
