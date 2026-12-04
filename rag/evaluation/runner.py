from dataclasses import dataclass
from statistics import mean
import time
from typing import Callable, Optional

from rag.evaluation.metrics import evaluate_case


@dataclass(slots=True)
class EvaluationCase:
    query: str
    relevant_chunk_ids: set[str]
    category: str = "general"


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(len(ordered) * p))
    return round(ordered[idx], 3)


def classify_failure(retrieved_ids: list[str], relevant_ids: set[str], top_k: int = 5) -> Optional[str]:
    if not relevant_ids:
        return "incorrect_ground_truth_label"
    top_slice = set(retrieved_ids[:top_k])
    hits = top_slice & relevant_ids
    if not hits:
        if set(retrieved_ids) & relevant_ids:
            return "ranking_miss"
        return "no_relevant_chunk_retrieved"
    if len(hits) < len(relevant_ids):
        return "partial_recall"
    return None


def evaluate_retriever(
    cases: list[EvaluationCase],
    retrieve: Callable[[str], list[dict]],
    k_values: tuple[int, ...] = (1, 3, 5, 10),
) -> dict:
    """Run a labeled benchmark without inventing scores or hiding failures."""
    rows = []
    latencies_ms: list[float] = []
    failure_counts: dict[str, int] = {}
    primary_k = max(k_values) if k_values else 5

    for case in cases:
        t0 = time.perf_counter()
        results = retrieve(case.query)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 3)
        latencies_ms.append(elapsed_ms)

        ids = [item.get("chunk_id") or item.get("payload", {}).get("chunk_id") for item in results]
        ids = [item_id for item_id in ids if item_id]
        failure = classify_failure(ids, case.relevant_chunk_ids, top_k=primary_k)
        if failure:
            failure_counts[failure] = failure_counts.get(failure, 0) + 1

        rows.append(
            {
                "query": case.query,
                "category": case.category,
                "relevant": sorted(case.relevant_chunk_ids),
                "retrieved": ids,
                "latency_ms": elapsed_ms,
                "failure_category": failure,
                "metrics": evaluate_case(ids, case.relevant_chunk_ids, k_values),
            }
        )

    summary = {}
    for metric in (f"recall@{k}" for k in k_values):
        summary[metric] = round(mean(row["metrics"][metric] for row in rows), 4) if rows else 0.0
    for metric in (f"ndcg@{k}" for k in k_values):
        summary[metric] = round(mean(row["metrics"][metric] for row in rows), 4) if rows else 0.0

    latency = {
        "mean_ms": round(mean(latencies_ms), 3) if latencies_ms else 0.0,
        "p50_ms": _percentile(latencies_ms, 0.50),
        "p95_ms": _percentile(latencies_ms, 0.95),
    }

    return {
        "cases": len(rows),
        "summary": summary,
        "latency": latency,
        "failures_summary": failure_counts,
        "details": rows,
    }
