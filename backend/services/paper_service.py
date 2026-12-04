import logging
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc, or_
from sqlalchemy.orm import selectinload

from backend.database.models import Paper, Author, PaperAuthor, PaperVersion
from backend.api.schemas import (
    PaperContract, PaperDetailResponse, AuthorDetail, 
    PaperVersionDetail, PaperNewsItem, PaginatedPapersResponse
)

logger = logging.getLogger("research_platform.paper_service")


def _max_published_cutoff() -> datetime:
    """Return end-of-today in UTC (naive) to exclude future-dated journal issues."""
    return datetime.now(timezone.utc).replace(
        tzinfo=None, hour=23, minute=59, second=59, microsecond=999999
    )


class PaperService:
    """Domain service for research papers, versions, and news."""

    @staticmethod
    def _to_contract(paper: Paper) -> PaperContract:
        authors_list = [assoc.author.name for assoc in paper.author_associations if assoc.author]
        return PaperContract(
            paper_id=paper.paper_id,
            title=paper.title,
            authors=authors_list,
            abstract=paper.abstract,
            published_at=paper.published_at,
            source=paper.source,
            version=paper.version
        )

    @staticmethod
    def _to_detailed_response(paper: Paper) -> PaperDetailResponse:
        authors_list = [assoc.author.name for assoc in paper.author_associations if assoc.author]
        detailed_authors = [
            AuthorDetail(
                author_id=assoc.author.author_id,
                name=assoc.author.name,
                affiliation=assoc.author.affiliation,
                orcid=assoc.author.orcid
            )
            for assoc in paper.author_associations if assoc.author
        ]

        versions_list = [
            PaperVersionDetail(
                version_number=v.version_number,
                title=v.title,
                abstract=v.abstract,
                diff_summary=v.diff_summary,
                pdf_url=v.pdf_url,
                published_at=v.published_at
            )
            for v in paper.versions
        ]

        return PaperDetailResponse(
            paper_id=paper.paper_id,
            title=paper.title,
            authors=authors_list,
            abstract=paper.abstract,
            published_at=paper.published_at,
            source=paper.source,
            version=paper.version,
            doi=paper.doi,
            primary_category=paper.primary_category,
            citation_count=paper.citation_count,
            authors_detailed=detailed_authors,
            versions=versions_list
        )

    async def list_papers(
        self,
        db: AsyncSession,
        page: int = 1,
        limit: int = 10,
        source: Optional[str] = None,
        category: Optional[str] = None,
        search: Optional[str] = None
    ) -> PaginatedPapersResponse:
        """Paginated list of papers with search/filter support."""
        filters = [Paper.published_at <= _max_published_cutoff()]
        if source:
            filters.append(Paper.source == source)
        if category:
            filters.append(Paper.primary_category == category)
        if search:
            pattern = f"%{search}%"
            filters.append(or_(Paper.title.ilike(pattern), Paper.abstract.ilike(pattern)))

        query = (
            select(Paper)
            .options(selectinload(Paper.author_associations).selectinload(PaperAuthor.author))
            .where(*filters)
        )

        # Count total
        count_query = select(func.count(Paper.id)).where(*filters)

        total_res = await db.execute(count_query)
        total = total_res.scalar() or 0

        offset = (page - 1) * limit
        query = query.order_by(desc(Paper.published_at)).offset(offset).limit(limit)

        result = await db.execute(query)
        papers = result.scalars().all()

        items = [self._to_contract(p) for p in papers]
        pages = (total + limit - 1) // limit if limit > 0 else 0

        return PaginatedPapersResponse(
            items=items,
            total=total,
            page=page,
            limit=limit,
            pages=pages
        )

    async def get_paper_by_id(self, db: AsyncSession, paper_id: str) -> Optional[PaperDetailResponse]:
        """Fetch full details and versions for a paper."""
        query = (
            select(Paper)
            .options(
                selectinload(Paper.author_associations).selectinload(PaperAuthor.author),
                selectinload(Paper.versions)
            )
            .where(Paper.paper_id == paper_id)
        )
        result = await db.execute(query)
        paper = result.scalars().first()
        if not paper:
            return None

        return self._to_detailed_response(paper)

    async def get_latest_papers(self, db: AsyncSession, limit: int = 10) -> List[PaperContract]:
        """Fetch newest research papers."""
        query = (
            select(Paper)
            .options(selectinload(Paper.author_associations).selectinload(PaperAuthor.author))
            .where(Paper.published_at <= _max_published_cutoff())
            .order_by(desc(Paper.published_at))
            .limit(limit)
        )
        result = await db.execute(query)
        papers = result.scalars().all()
        return [self._to_contract(p) for p in papers]

    async def get_paper_news(self, db: AsyncSession, paper_id: str) -> List[PaperNewsItem]:
        """Builds a transparent news-style summary from stored paper metadata."""
        paper = await self.get_paper_by_id(db, paper_id)
        if not paper:
            return []

        abstract = (paper.abstract or "Abstract not available.").strip()
        summary = abstract if len(abstract) <= 420 else abstract[:417].rsplit(" ", 1)[0] + "..."
        return [PaperNewsItem(
            headline=f"Research Brief: {paper.title[:80]}",
            summary=summary,
            significance_score=0.0,
            published_at=paper.published_at
        )]

    async def upsert_paper(
        self,
        db: AsyncSession,
        paper_id: str,
        title: str,
        abstract: Optional[str],
        published_at: datetime,
        source: str = "arxiv",
        authors_data: Optional[List[Dict[str, Any]]] = None,
        version: int = 1,
        doi: Optional[str] = None,
        primary_category: Optional[str] = None,
        pdf_url: Optional[str] = None,
        citation_count: int = 0,
        source_id: Optional[int] = None,
        diff_summary: Optional[str] = None,
    ) -> Paper:
        query = select(Paper).where(Paper.paper_id == paper_id)
        res = await db.execute(query)
        paper = res.scalars().first()

        if not paper:
            paper = Paper(
                paper_id=paper_id,
                title=title,
                abstract=abstract,
                published_at=published_at,
                source=source,
                source_id=source_id,
                version=version,
                doi=doi,
                primary_category=primary_category,
                citation_count=citation_count,
            )
            db.add(paper)
            await db.flush()

            # Record initial version
            v1 = PaperVersion(
                paper_id=paper.id,
                version_number=version,
                title=title,
                abstract=abstract,
                pdf_url=pdf_url,
                diff_summary=diff_summary,
                published_at=published_at
            )
            db.add(v1)
        else:
            # Keep the canonical row on the newest source revision while preserving history.
            if version >= (paper.version or 1):
                paper.title = title
                paper.abstract = abstract or paper.abstract
                paper.published_at = published_at
            paper.version = max(paper.version or 1, version)
            paper.doi = doi or paper.doi
            paper.primary_category = primary_category or paper.primary_category
            paper.citation_count = max(paper.citation_count or 0, citation_count or 0)
            if source_id and not paper.source_id:
                paper.source_id = source_id
            version_query = select(PaperVersion).where(
                PaperVersion.paper_id == paper.id,
                PaperVersion.version_number == version,
            )
            version_row = (await db.execute(version_query)).scalars().first()
            if not version_row:
                db.add(PaperVersion(
                    paper_id=paper.id,
                    version_number=version,
                    title=title,
                    abstract=abstract,
                    pdf_url=pdf_url,
                    diff_summary=diff_summary or f"Revision v{version} ingested",
                    published_at=published_at,
                ))
            elif pdf_url and not version_row.pdf_url:
                version_row.pdf_url = pdf_url

        if authors_data:
            for idx, a in enumerate(authors_data):
                name = a.get("name")
                if not name:
                    continue
                author_id = a.get("author_id") or name.lower().replace(" ", "_")
                a_query = select(Author).where(Author.author_id == author_id)
                a_res = await db.execute(a_query)
                author_obj = a_res.scalars().first()
                if not author_obj:
                    author_obj = Author(
                        author_id=author_id,
                        name=name,
                        affiliation=a.get("affiliation")
                    )
                    db.add(author_obj)
                    await db.flush()

                pa_query = select(PaperAuthor).where(
                    PaperAuthor.paper_id == paper.id,
                    PaperAuthor.author_id == author_obj.id
                )
                pa_res = await db.execute(pa_query)
                if not pa_res.scalars().first():
                    assoc = PaperAuthor(
                        paper_id=paper.id,
                        author_id=author_obj.id,
                        author_order=idx
                    )
                    db.add(assoc)

        await db.commit()
        return paper


paper_service = PaperService()
