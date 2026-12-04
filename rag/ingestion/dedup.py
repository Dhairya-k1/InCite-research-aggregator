"""Multi-stage deduplication and false-merge prevention for research papers."""
from dataclasses import dataclass
from difflib import SequenceMatcher
import re
from typing import Any, Optional, Sequence

from rag.ingestion.normalize import CanonicalPaper, normalize_title


def normalize_doi(doi: Optional[str]) -> Optional[str]:
    if not doi:
        return None
    cleaned = doi.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "https://dx.doi.org/", "doi:"):
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix):]
    return cleaned.strip("/") or None


def author_last_names(authors: Sequence[Any]) -> set[str]:
    names: set[str] = set()
    for author in authors or []:
        if isinstance(author, dict):
            raw = author.get("name", "")
        elif hasattr(author, "name"):
            raw = getattr(author, "name", "")
        else:
            raw = str(author or "")
        tokens = re.findall(r"[a-z]+", raw.lower())
        if tokens:
            names.add(tokens[-1])
    return names


def title_similarity(title_a: str, title_b: str) -> float:
    norm_a = normalize_title(title_a)
    norm_b = normalize_title(title_b)
    if not norm_a or not norm_b:
        return 0.0
    return SequenceMatcher(None, norm_a, norm_b).ratio()


@dataclass(slots=True)
class DedupMatch:
    paper: Any
    reason: str
    confidence: float


def find_duplicate(
    record: CanonicalPaper,
    candidates: Sequence[Any],
    fuzzy_threshold: float = 0.88,
) -> Optional[DedupMatch]:
    """
    Multi-stage duplicate detection:
      1. Exact paper_id match
      2. Normalized DOI match
      3. Exact normalized title match
      4. Fuzzy title match with author-overlap guard to prevent false merges
    """
    rec_doi = normalize_doi(record.doi)
    rec_norm_title = normalize_title(record.title)
    rec_authors = author_last_names(record.authors)

    # Stage 1: Exact canonical paper_id
    for cand in candidates:
        if cand.paper_id == record.paper_id:
            return DedupMatch(paper=cand, reason="exact_id", confidence=1.0)

    # Stage 2: Exact normalized DOI
    if rec_doi:
        for cand in candidates:
            cand_doi = normalize_doi(getattr(cand, "doi", None))
            if cand_doi and cand_doi == rec_doi:
                return DedupMatch(paper=cand, reason="doi_match", confidence=0.99)

    # Stage 3: Exact normalized title
    if rec_norm_title:
        for cand in candidates:
            if normalize_title(cand.title) == rec_norm_title:
                return DedupMatch(paper=cand, reason="exact_normalized_title", confidence=0.95)

    # Stage 4: Fuzzy title + author overlap guard
    best_match: Optional[DedupMatch] = None
    for cand in candidates:
        sim = title_similarity(record.title, cand.title)
        if sim < fuzzy_threshold:
            continue
        cand_authors = author_last_names(
            [assoc.author for assoc in getattr(cand, "author_associations", []) if getattr(assoc, "author", None)]
        )
        if rec_authors and cand_authors:
            if not (rec_authors & cand_authors):
                # High title similarity but zero author overlap -> avoid false merge.
                continue
        elif sim < 0.95:
            # Without author metadata, require near-exact title match.
            continue

        if best_match is None or sim > best_match.confidence:
            best_match = DedupMatch(paper=cand, reason="fuzzy_title_author", confidence=round(sim, 4))

    return best_match
