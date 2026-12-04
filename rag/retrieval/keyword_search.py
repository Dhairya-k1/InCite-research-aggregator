from collections import Counter
import math
import re
from typing import List, Dict, Any

try:
    from rank_bm25 import BM25Okapi as _ExternalBM25
except ImportError:  # pragma: no cover - fallback when optional package isn't installed
    _ExternalBM25 = None

from rag.models import Chunk


class _PurePythonBM25:
    """Lightweight BM25Okapi fallback when rank_bm25 is unavailable."""

    def __init__(self, corpus: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.corpus_size = len(corpus)
        self.doc_freqs = [Counter(doc) for doc in corpus]
        self.doc_lens = [len(doc) for doc in corpus]
        self.avgdl = sum(self.doc_lens) / self.corpus_size if self.corpus_size else 1.0
        df: Counter[str] = Counter()
        for freq in self.doc_freqs:
            for term in freq:
                df[term] += 1
        self.idf = {
            term: math.log((self.corpus_size - n + 0.5) / (n + 0.5) + 1.0)
            for term, n in df.items()
        }

    def get_scores(self, query_tokens: list[str]) -> list[float]:
        scores = []
        for freq, dl in zip(self.doc_freqs, self.doc_lens):
            score = 0.0
            for term in query_tokens:
                if term not in freq:
                    continue
                tf = freq[term]
                idf = self.idf.get(term, 0.0)
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / max(self.avgdl, 1e-9)))
                score += idf * (tf * (self.k1 + 1.0)) / max(denom, 1e-9)
            scores.append(score)
        return scores


class KeywordSearchIndex:
    """BM25-based keyword retrieval index for exact term matching."""

    def __init__(self):
        self.bm25 = None
        self.chunks: List[Chunk] = []

    def _tokenize(self, text: str) -> List[str]:
        """Simple lowercase word tokenization."""
        return re.findall(r'\w+', text.lower())

    def build_index(self, chunks: List[Chunk]):
        """Builds or rebuilds the BM25 index from a list of chunks."""
        self.chunks = chunks
        if not chunks:
            self.bm25 = None
            return
        tokenized_corpus = [self._tokenize(chunk.text) for chunk in chunks]
        bm25_cls = _ExternalBM25 if _ExternalBM25 is not None else _PurePythonBM25
        self.bm25 = bm25_cls(tokenized_corpus)

    def search(self, query: str, limit: int = 20) -> List[Dict[str, Any]]:
        """Performs lexical search and returns ranked chunk results."""
        if not self.bm25 or not self.chunks:
            return []

        tokenized_query = self._tokenize(query)
        query_terms = set(tokenized_query)
        scores = self.bm25.get_scores(tokenized_query)

        top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:limit]

        results = []
        for idx in top_indices:
            doc_terms = set(self._tokenize(self.chunks[idx].text))
            has_match = bool(query_terms & doc_terms)
            if scores[idx] > 0 or (len(self.chunks) <= 2 and has_match):
                results.append({
                    "score": float(scores[idx]),
                    "payload": self.chunks[idx].model_dump()
                })
        return results
