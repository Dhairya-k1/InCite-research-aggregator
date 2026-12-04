"""Run reproducible retrieval evaluation experiments and optionally seed DB chunks."""
import asyncio
from datetime import datetime
import json
from pathlib import Path
import re

from rag.chunking.base import FixedSizeChunker
from rag.chunking.section_aware import SectionAwareChunker
from rag.evaluation.runner import EvaluationCase, evaluate_retriever
from rag.models import Chunk, PaperMetadata
from rag.retrieval.keyword_search import KeywordSearchIndex
from rag.retrieval.reranker import Reranker

CORPUS_PATH = Path(__file__).resolve().parents[1] / "data" / "evaluation" / "corpus.json"
BENCHMARK_PATH = Path(__file__).resolve().parents[1] / "data" / "evaluation" / "benchmark.json"
BENCHMARK_V2_PATH = Path(__file__).resolve().parents[1] / "data" / "evaluation" / "benchmark_v2.json"


def _load_data(split: str = "all") -> tuple[list[dict], list[dict]]:
    if split not in {"dev", "test", "all"}:
        raise ValueError("split must be 'dev', 'test', or 'all'")

    corpus = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    benchmark_path = BENCHMARK_V2_PATH if BENCHMARK_V2_PATH.exists() else BENCHMARK_PATH
    benchmark = json.loads(benchmark_path.read_text(encoding="utf-8"))
    if split != "all":
        if any(item.get("split") not in {"dev", "test"} for item in benchmark):
            raise ValueError(f"{benchmark_path.name} does not contain split labels")
        benchmark = [item for item in benchmark if item["split"] == split]
    return corpus, benchmark


def _chunk_source_offsets(text: str, chunks: list[Chunk]) -> dict[str, tuple[int, int]]:
    normalized_chars: list[str] = []
    source_positions: list[int] = []
    for word in re.finditer(r"\S+", text):
        if normalized_chars:
            normalized_chars.append(" ")
            source_positions.append(word.start())
        for position in range(word.start(), word.end()):
            normalized_chars.append(text[position])
            source_positions.append(position)

    normalized_source = "".join(normalized_chars)
    offsets: dict[str, tuple[int, int]] = {}
    search_from = 0
    for chunk in chunks:
        normalized_chunk = " ".join(chunk.text.split())
        match_start = normalized_source.find(normalized_chunk, search_from)
        if not normalized_chunk or match_start < 0:
            raise ValueError(f"Unable to map chunk {chunk.chunk_id!r} to source text")
        match_end = match_start + len(normalized_chunk)
        offsets[chunk.chunk_id] = (
            source_positions[match_start],
            source_positions[match_end - 1] + 1,
        )
        search_from = match_start + 1
    return offsets


def _build_chunks_with_offsets(
    corpus: list[dict], strategy: str
) -> tuple[list[Chunk], dict[str, tuple[int, int]]]:
    chunker = (
        FixedSizeChunker(chunk_size=350, overlap=70)
        if strategy == "fixed-size"
        else SectionAwareChunker(max_chunk_size=1500, overlap=200)
    )
    all_chunks: list[Chunk] = []
    chunk_offsets: dict[str, tuple[int, int]] = {}
    for paper in corpus:
        meta = PaperMetadata(
            paper_id=paper["paper_id"],
            title=paper["title"],
            authors=paper.get("authors", []),
            source=paper.get("source", "arxiv"),
            version=paper.get("version", 1),
        )
        chunks = chunker.chunk(paper["text"], meta)
        for idx, chunk in enumerate(chunks):
            chunk.page = (idx // 2) + 1
        chunk_offsets.update(_chunk_source_offsets(paper["text"], chunks))
        all_chunks.extend(chunks)
    return all_chunks, chunk_offsets


def _build_chunks(corpus: list[dict], strategy: str) -> list[Chunk]:
    return _build_chunks_with_offsets(corpus, strategy)[0]


def _ground_truth_cases(
    chunks: list[Chunk],
    benchmark: list[dict],
    chunk_offsets: dict[str, tuple[int, int]] | None = None,
) -> list[EvaluationCase]:
    cases: list[EvaluationCase] = []
    for item in benchmark:
        annotation = item.get("span_annotation")
        if annotation:
            if chunk_offsets is None:
                raise ValueError("Chunk source offsets are required for span annotations")
            span_start = annotation["start_char"]
            span_end = annotation["end_char"]
            if span_start < 0 or span_end <= span_start:
                raise ValueError(f"Invalid evidence span for query {item.get('id', item['query'])!r}")
            relevant = {
                chunk.chunk_id
                for chunk in chunks
                if chunk.paper_id == annotation["paper_id"]
                and chunk.chunk_id in chunk_offsets
                and chunk_offsets[chunk.chunk_id][0] < span_end
                and span_start < chunk_offsets[chunk.chunk_id][1]
            }
        else:
            phrase = item["evidence_phrase"].lower()
            relevant = {
                chunk.chunk_id
                for chunk in chunks
                if chunk.paper_id == item["paper_id"] and phrase in chunk.text.lower()
            }
        cases.append(
            EvaluationCase(
                query=item["query"],
                relevant_chunk_ids=relevant,
                category=item.get("category", "general"),
            )
        )
    return cases


def run_all_experiments(split: str = "all") -> dict:
    corpus, benchmark = _load_data(split)

    fixed_chunks, fixed_offsets = _build_chunks_with_offsets(corpus, "fixed-size")
    section_chunks, section_offsets = _build_chunks_with_offsets(corpus, "section-aware")

    fixed_index = KeywordSearchIndex()
    fixed_index.build_index(fixed_chunks)

    section_index = KeywordSearchIndex()
    section_index.build_index(section_chunks)

    reranker = Reranker()

    fixed_cases = _ground_truth_cases(fixed_chunks, benchmark, fixed_offsets)
    section_cases = _ground_truth_cases(section_chunks, benchmark, section_offsets)

    k_values = (1, 3, 5, 10)
    baseline = evaluate_retriever(
        fixed_cases, lambda q: fixed_index.search(q, limit=10), k_values=k_values
    )
    exp1 = evaluate_retriever(
        section_cases, lambda q: section_index.search(q, limit=10), k_values=k_values
    )
    exp2 = evaluate_retriever(
        section_cases,
        lambda q: reranker.rerank(q, section_index.search(q, limit=15), top_n=10),
        k_values=k_values,
    )

    return {
        "split": split,
        "corpus_papers": len(corpus),
        "benchmark_queries": len(benchmark),
        "chunk_counts": {
            "fixed_size": len(fixed_chunks),
            "section_aware": len(section_chunks),
        },
        "experiments": {
            "baseline_fixed_size_bm25": baseline,
            "exp1_section_aware_bm25": exp1,
            "exp2_section_aware_bm25_rerank": exp2,
        },
    }


async def seed_corpus_to_db() -> dict:
    """Persist corpus papers and section-aware + fixed-size chunks into the database."""
    from backend.database.connection import AsyncSessionLocal, init_db
    from backend.services.paper_service import paper_service
    from rag.processing import persist_chunks

    await init_db()
    corpus, _ = _load_data()
    section_chunks = _build_chunks(corpus, "section-aware")
    fixed_chunks = _build_chunks(corpus, "fixed-size")

    async with AsyncSessionLocal() as db:
        for paper in corpus:
            published = datetime.fromisoformat(paper["published_at"].replace("Z", "+00:00"))
            await paper_service.upsert_paper(
                db=db,
                paper_id=paper["paper_id"],
                title=paper["title"],
                abstract=paper["text"].split("\n\n", 1)[0].replace("Abstract\n", ""),
                published_at=published,
                source=paper.get("source", "arxiv"),
                authors_data=[{"name": name} for name in paper.get("authors", [])],
                version=paper.get("version", 1),
                doi=paper.get("doi"),
                primary_category=paper.get("primary_category"),
            )
        saved_sec = await persist_chunks(db, section_chunks)
        saved_fix = await persist_chunks(db, fixed_chunks)
    return {"papers": len(corpus), "section_chunks_saved": saved_sec, "fixed_chunks_saved": saved_fix}


if __name__ == "__main__":
    seed_stats = asyncio.run(seed_corpus_to_db())
    print("Seeded DB:", json.dumps(seed_stats))
    report = run_all_experiments()
    compact = {
        name: {
            "summary": data["summary"],
            "latency": data["latency"],
            "failures_summary": data["failures_summary"],
        }
        for name, data in report["experiments"].items()
    }
    print(json.dumps(compact, indent=2))
