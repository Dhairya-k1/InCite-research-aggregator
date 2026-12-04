import hashlib
import logging
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.database.models import IngestionJob, Paper, PaperAuthor, Source
from backend.services.paper_service import paper_service
from rag.ingestion.dedup import find_duplicate, normalize_doi
from rag.ingestion.normalize import CanonicalPaper

logger = logging.getLogger("research_platform.ingestion")

SOURCE_URLS = {
    "arxiv": "https://export.arxiv.org/api/query",
    "openalex": "https://api.openalex.org/works",
}


class IngestionService:
    async def _get_or_create_source(self, db: AsyncSession, source_name: str) -> Source:
        normalized = source_name.lower()
        source = (await db.execute(select(Source).where(Source.name == normalized))).scalars().first()
        if not source:
            source = Source(
                name=normalized,
                base_url=SOURCE_URLS.get(normalized, f"https://{normalized}.org"),
            )
            db.add(source)
            await db.flush()
        return source

    async def ingest(self, db: AsyncSession, records: list[CanonicalPaper]) -> dict:
        started = time.perf_counter()
        created = updated = duplicates = failed = 0
        dedup_reasons: dict[str, int] = {}

        existing_papers = list(
            (
                await db.execute(
                    select(Paper).options(
                        selectinload(Paper.author_associations).selectinload(PaperAuthor.author)
                    )
                )
            )
            .scalars()
            .all()
        )

        for record in records:
            source_obj = await self._get_or_create_source(db, record.source)
            job_key = hashlib.sha256(f"{record.source}:{record.external_id}:v{record.version}".encode()).hexdigest()
            existing_job = (
                await db.execute(select(IngestionJob).where(IngestionJob.idempotency_key == job_key))
            ).scalars().first()
            if existing_job and existing_job.status in {"completed", "duplicate"}:
                duplicates += 1
                dedup_reasons["idempotent_job"] = dedup_reasons.get("idempotent_job", 0) + 1
                continue

            job = IngestionJob(
                job_id=str(uuid.uuid4()),
                source_name=record.source,
                source_id=source_obj.id,
                external_id=record.external_id,
                idempotency_key=job_key,
                status="running",
                started_at=datetime.now(timezone.utc),
            )
            db.add(job)
            try:
                match = find_duplicate(record, existing_papers)
                if match:
                    existing = match.paper
                    if match.reason == "exact_id" and record.version > (existing.version or 1):
                        diff_parts = []
                        if existing.title != record.title:
                            diff_parts.append("title updated")
                        if (existing.abstract or "") != (record.abstract or ""):
                            diff_parts.append("abstract updated")
                        diff_summary = (
                            f"v{existing.version} -> v{record.version}"
                            + (f" ({', '.join(diff_parts)})" if diff_parts else "")
                        )
                        await paper_service.upsert_paper(
                            db,
                            record.paper_id,
                            record.title,
                            record.abstract,
                            record.published_at,
                            record.source,
                            record.authors,
                            record.version,
                            record.doi,
                            record.primary_category,
                            pdf_url=record.pdf_url,
                            citation_count=record.citation_count,
                            source_id=source_obj.id,
                            diff_summary=diff_summary,
                        )
                        updated += 1
                        job.status = "completed"
                        job.completed_at = datetime.now(timezone.utc)
                        continue

                    # Cross-source duplicate or already-ingested revision: enrich missing metadata.
                    if record.doi and not existing.doi:
                        existing.doi = normalize_doi(record.doi) or record.doi
                    if record.citation_count and record.citation_count > (existing.citation_count or 0):
                        existing.citation_count = record.citation_count
                    if record.abstract and not existing.abstract:
                        existing.abstract = record.abstract
                    if record.primary_category and not existing.primary_category:
                        existing.primary_category = record.primary_category

                    duplicates += 1
                    dedup_reasons[match.reason] = dedup_reasons.get(match.reason, 0) + 1
                    job.status = "duplicate"
                    job.completed_at = datetime.now(timezone.utc)
                    continue

                created += 1
                new_paper = await paper_service.upsert_paper(
                    db,
                    record.paper_id,
                    record.title,
                    record.abstract,
                    record.published_at,
                    record.source,
                    record.authors,
                    record.version,
                    record.doi,
                    record.primary_category,
                    pdf_url=record.pdf_url,
                    citation_count=record.citation_count,
                    source_id=source_obj.id,
                )
                existing_papers.append(new_paper)
                job.status = "completed"
                job.completed_at = datetime.now(timezone.utc)
            except Exception as exc:
                failed += 1
                job.status = "failed"
                job.error_log = str(exc)
                job.completed_at = datetime.now(timezone.utc)
                logger.exception("Failed to ingest %s", record.external_id)
        await db.commit()
        return {
            "received": len(records),
            "created": created,
            "updated": updated,
            "duplicates": duplicates,
            "failed": failed,
            "dedup_reasons": dedup_reasons,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }


ingestion_service = IngestionService()
