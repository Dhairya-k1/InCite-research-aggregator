from pathlib import Path
import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.database.connection import get_db
from backend.services.evidence_service import evidence_service
from rag.evaluation.runner import EvaluationCase, evaluate_retriever

router = APIRouter(prefix="/evaluation", tags=["Evaluation"])

BENCHMARK_PATH = Path("rag/data/evaluation/benchmark.json")


class ComparisonRequest(BaseModel):
    cases: list[dict] = Field(..., min_length=1)
    k: int = Field(5, ge=1, le=50)


@router.get("/benchmark")
async def run_saved_benchmark():
    """Runs the saved multi-strategy retrieval benchmark on the labeled evaluation corpus."""
    if not BENCHMARK_PATH.exists():
        raise HTTPException(status_code=404, detail="Benchmark dataset not found")
    from rag.evaluation.run_experiments import run_all_experiments

    return run_all_experiments()


@router.post("/compare-chunking")
async def compare_chunking(request: ComparisonRequest, db: AsyncSession = Depends(get_db)):
    try:
        cases = [EvaluationCase(item["query"], set(item["relevant_chunk_ids"])) for item in request.cases]
        outputs = {}
        for strategy in ("fixed-size", "section-aware"):
            retrieved = {}
            for case in cases:
                retrieved[case.query] = await evidence_service.search(db, case.query, request.k, strategy=strategy)
            report = evaluate_retriever(cases, lambda query, values=retrieved: values[query], (request.k,))
            outputs[strategy] = report
        return {"experiment": "fixed-size-vs-section-aware", "results": outputs}
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Invalid evaluation dataset: {exc}") from exc
