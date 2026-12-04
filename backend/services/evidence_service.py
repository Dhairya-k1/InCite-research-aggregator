from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.models import DocumentChunk
from rag.models import Chunk
from rag.retrieval.keyword_search import KeywordSearchIndex


class EvidenceService:
    async def search(
        self,
        db: AsyncSession,
        query: str,
        limit: int = 8,
        paper_id: str | None = None,
        strategy: str | None = None,
    ) -> list[dict]:
        statement = select(DocumentChunk)
        if paper_id:
            statement = statement.where(DocumentChunk.paper_id == paper_id)
        if strategy:
            statement = statement.where(DocumentChunk.strategy == strategy)
        rows = (await db.execute(statement)).scalars().all()
        if not rows:
            return []

        chunks = [
            Chunk(
                chunk_id=row.chunk_id,
                paper_id=row.paper_id,
                text=row.text,
                chunk_index=row.chunk_index,
                section=row.section,
                page=row.page,
                strategy=row.strategy,
            )
            for row in rows
        ]
        index = KeywordSearchIndex()
        index.build_index(chunks)
        bm25_hits = index.search(query, limit=limit)

        results = []
        for hit in bm25_hits:
            payload = hit["payload"]
            results.append(
                {
                    "chunk_id": payload["chunk_id"],
                    "paper_id": payload["paper_id"],
                    "text": payload["text"],
                    "section": payload.get("section"),
                    "page": payload.get("page"),
                    "strategy": payload.get("strategy"),
                    "score": round(hit["score"], 4),
                }
            )
        return results


evidence_service = EvidenceService()
