import json
from pathlib import Path

import rag.evaluation.run_experiments as experiments
from rag.evaluation.metrics import ndcg_at_k, recall_at_k
from rag.evaluation.run_experiments import _ground_truth_cases, run_all_experiments
from rag.evaluation.runner import EvaluationCase, classify_failure, evaluate_retriever
from rag.models import Chunk


def test_retrieval_metrics():
    retrieved = ["wrong", "right"]
    assert recall_at_k(retrieved, {"right"}, 2) == 1.0
    assert ndcg_at_k(["right"], {"right"}, 1) == 1.0


def test_benchmark_runner_returns_summary_latency_and_failures():
    cases = [
        EvaluationCase("q1", {"b"}),
        EvaluationCase("q2", {"missing"}),
    ]
    report = evaluate_retriever(
        cases,
        lambda _: [{"chunk_id": "a"}, {"chunk_id": "b"}],
        (1, 2),
    )
    assert report["cases"] == 2
    assert report["summary"]["recall@2"] == 0.5
    assert "p50_ms" in report["latency"]
    assert report["failures_summary"]["no_relevant_chunk_retrieved"] == 1
    assert classify_failure(["a", "b"], {"b"}, top_k=1) == "ranking_miss"


def test_saved_benchmark_experiments_execute():
    report = run_all_experiments()
    assert report["corpus_papers"] == 5
    assert report["benchmark_queries"] == 15
    exp1 = report["experiments"]["exp1_section_aware_bm25"]
    assert exp1["summary"]["recall@5"] == 1.0


def test_v2_span_annotations_match_corpus_text():
    evaluation_data = Path(__file__).resolve().parents[1] / "rag" / "data" / "evaluation"
    corpus = json.loads((evaluation_data / "corpus.json").read_text(encoding="utf-8"))
    benchmark = json.loads((evaluation_data / "benchmark_v2.json").read_text(encoding="utf-8"))
    papers = {paper["paper_id"]: paper["text"] for paper in corpus}

    for item in benchmark:
        annotation = item["span_annotation"]
        assert annotation["paper_id"] == item["paper_id"]
        assert papers[annotation["paper_id"]][annotation["start_char"]:annotation["end_char"]] == annotation["matched_text"], item["id"]


def test_benchmark_split_filtering():
    assert run_all_experiments("dev")["benchmark_queries"] == 6
    assert run_all_experiments("test")["benchmark_queries"] == 9


def test_legacy_benchmark_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr(experiments, "BENCHMARK_V2_PATH", tmp_path / "missing.json")

    _, benchmark = experiments._load_data()

    assert len(benchmark) == 15
    assert all("split" not in item for item in benchmark)


def test_span_labels_use_strategy_specific_chunk_offsets():
    benchmark = [{
        "id": "q1",
        "query": "find evidence",
        "paper_id": "paper-1",
        "evidence_phrase": "evidence",
        "span_annotation": {
            "paper_id": "paper-1",
            "start_char": 5,
            "end_char": 10,
        },
    }]
    fixed_chunks = [
        Chunk(chunk_id="fixed-hit", paper_id="paper-1", text="fixed", chunk_index=0, strategy="fixed-size"),
        Chunk(chunk_id="fixed-boundary", paper_id="paper-1", text="boundary", chunk_index=1, strategy="fixed-size"),
    ]
    section_chunks = [
        Chunk(chunk_id="section-before", paper_id="paper-1", text="before", chunk_index=0, strategy="section-aware"),
        Chunk(chunk_id="section-hit", paper_id="paper-1", text="hit", chunk_index=1, strategy="section-aware"),
    ]

    fixed_case = _ground_truth_cases(fixed_chunks, benchmark, {
        "fixed-hit": (0, 7),
        "fixed-boundary": (10, 15),
    })[0]
    section_case = _ground_truth_cases(section_chunks, benchmark, {
        "section-before": (0, 5),
        "section-hit": (4, 11),
    })[0]

    assert fixed_case.relevant_chunk_ids == {"fixed-hit"}
    assert section_case.relevant_chunk_ids == {"section-hit"}
