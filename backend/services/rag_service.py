import os
import time
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.schemas import RAGResponse, RAGSource
from backend.services.retrieval_service import retrieval_service
from backend.costs import UsageEvent, cost_tracker


class RAGService:
    """RAG Chat service providing grounded answers with citations."""

    async def chat(
        self,
        db: AsyncSession,
        query: str,
        paper_id: Optional[str] = None,
    ) -> RAGResponse:
        started = time.perf_counter()
        retrieval = await retrieval_service.search(db, query, limit=6, paper_id=paper_id)
        evidence = retrieval["results"]
        retrieval_ms = retrieval.get("latency_ms", {}).get("total_ms", 0.0)

        if not evidence:
            return RAGResponse(
                answer="I could not find indexed evidence for this question. Ingest and process the relevant paper PDF first.",
                sources=[],
                latency_ms={
                    "retrieval_ms": retrieval_ms,
                    "llm_ms": 0.0,
                    "total_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )

        # Use Gemini when explicitly configured; otherwise provide a faithful
        # extractive answer so local development never fabricates citations.
        answer_text = self._extractive_answer(query, evidence)
        llm_ms = 0.0
        api_key = os.getenv("GEMINI_API_KEY")
        if api_key:
            t_llm = time.perf_counter()
            try:
                from google import genai
                from google.genai import types

                client = genai.Client(api_key=api_key)
                context = "\n\n".join(
                    f"[{i + 1}] {item['text']} (paper={item['paper_id']}, section={item.get('section')}, page={item.get('page')})"
                    for i, item in enumerate(evidence)
                )
                prompt = (
                    "Answer the research question using only the evidence below. "
                    "If the evidence is insufficient, say so. Do not invent facts or citations.\n\n"
                    f"Question: {query}\n\nEvidence:\n{context}"
                )
                response = client.models.generate_content(
                    model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
                    contents=prompt,
                    config=types.GenerateContentConfig(temperature=0.1),
                )
                if response.text:
                    answer_text = response.text.strip()
                usage = getattr(response, "usage_metadata", None)
                cost_tracker.record(
                    UsageEvent(
                        provider="gemini",
                        operation="chat",
                        input_tokens=int(getattr(usage, "prompt_token_count", 0) or 0) if usage else 0,
                        output_tokens=int(getattr(usage, "candidates_token_count", 0) or 0) if usage else 0,
                    )
                )
            except Exception:
                # Retrieval remains useful if an API quota/model is unavailable.
                pass
            llm_ms = round((time.perf_counter() - t_llm) * 1000, 2)

        sources = [
            RAGSource(
                paper_id=item["paper_id"],
                section=item.get("section"),
                page=item.get("page"),
                snippet=(item.get("text", "").replace("\n", " ").strip()[:220] or None),
            )
            for item in evidence
        ]
        return RAGResponse(
            answer=answer_text,
            sources=sources,
            latency_ms={
                "retrieval_ms": retrieval_ms,
                "llm_ms": llm_ms,
                "total_ms": round((time.perf_counter() - started) * 1000, 2),
            },
        )

    @staticmethod
    def _extractive_answer(query: str, evidence: list[dict]) -> str:
        snippets = []
        for item in evidence[:3]:
            text = item["text"].replace("\n", " ").strip()
            snippets.append(text[:500] + ("..." if len(text) > 500 else ""))
        return "Based on the indexed evidence: " + " ".join(snippets)


rag_service = RAGService()
