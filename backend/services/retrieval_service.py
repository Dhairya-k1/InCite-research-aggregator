import time
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession

from backend.services.evidence_service import evidence_service


class RetrievalService:
    @staticmethod
    def fuse(lexical: list[dict], semantic: list[dict], limit: int, rrf_k: int = 60) -> list[dict]:
        scores: dict[str, float] = {}
        payloads: dict[str, dict] = {}
        for rank, item in enumerate(lexical, 1):
            key = item.get("chunk_id") or item.get("payload", {}).get("chunk_id")
            if not key:
                continue
            scores[key] = scores.get(key, 0) + 1 / (rrf_k + rank)
            payloads[key] = item if "text" in item else item.get("payload", {})
        for rank, item in enumerate(semantic, 1):
            payload = item.get("payload", item)
            key = payload.get("chunk_id")
            if not key:
                continue
            scores[key] = scores.get(key, 0) + 1 / (rrf_k + rank)
            payloads[key] = payload
        return [
            dict(payloads[key], rrf_score=round(scores[key], 6))
            for key in sorted(scores, key=scores.get, reverse=True)[:limit]
        ]

    async def search(
        self,
        db: AsyncSession,
        query: str,
        limit: int = 8,
        paper_id: Optional[str] = None,
        strategy: Optional[str] = None,
    ) -> dict:
        t0 = time.perf_counter()

        t_lex = time.perf_counter()
        lexical = await evidence_service.search(
            db, query, limit=limit * 2, paper_id=paper_id, strategy=strategy
        )
        lexical_ms = round((time.perf_counter() - t_lex) * 1000, 2)

        t_sem = time.perf_counter()
        semantic: list[dict] = []
        semantic_error = None
        try:
            from rag.retrieval.qdrant_client import VectorDatabase
            raw_semantic = VectorDatabase().search(query, limit=limit * 2, strategy=strategy)
            if paper_id:
                semantic = [
                    item for item in raw_semantic
                    if item.get("payload", {}).get("paper_id") == paper_id
                ]
            else:
                semantic = raw_semantic
        except Exception as exc:
            semantic_error = str(exc)
        semantic_ms = round((time.perf_counter() - t_sem) * 1000, 2)

        candidates = self.fuse(lexical, semantic, limit * 3)

        t_rerank = time.perf_counter()
        from rag.retrieval.reranker import Reranker
        reranked = Reranker().rerank(query, candidates, top_n=limit)
        rerank_ms = round((time.perf_counter() - t_rerank) * 1000, 2)

        results = sorted(reranked, key=lambda item: item.get("rerank_score", 0), reverse=True)
        total_ms = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "query": query,
            "mode": "hybrid-reranked" if semantic else "lexical-bm25-reranked",
            "results": results,
            "semantic_error": semantic_error,
            "latency_ms": {
                "lexical_ms": lexical_ms,
                "semantic_ms": semantic_ms,
                "rerank_ms": rerank_ms,
                "total_ms": total_ms,
            },
        }


retrieval_service = RetrievalService()
