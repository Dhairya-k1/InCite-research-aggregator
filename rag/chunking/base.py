from typing import List
from rag.models import Chunk, PaperMetadata


class BaseChunker:
    def chunk(self, text: str, metadata: PaperMetadata) -> List[Chunk]:
        raise NotImplementedError


class FixedSizeChunker(BaseChunker):
    """
    Baseline fixed-size chunking strategy.
    Splits text by character count with a defined overlap.
    """

    def __init__(self, chunk_size: int = 1000, overlap: int = 200):
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive")
        if overlap < 0 or overlap >= chunk_size:
            raise ValueError("overlap must be >= 0 and < chunk_size")
        self.chunk_size = chunk_size
        self.overlap = overlap

    def chunk(self, text: str, metadata: PaperMetadata) -> List[Chunk]:
        if not text or not text.strip():
            return []
        chunks = []
        start = 0
        text_length = len(text)
        index = 0
        step = self.chunk_size - self.overlap

        while start < text_length:
            end = start + self.chunk_size
            chunk_text = text[start:end].strip()
            if chunk_text:
                chunks.append(
                    Chunk(
                        chunk_id=f"{metadata.paper_id}_fixed_{index}",
                        paper_id=metadata.paper_id,
                        text=chunk_text,
                        chunk_index=index,
                        strategy="fixed-size",
                    )
                )
                index += 1
            if end >= text_length:
                break
            start += step

        return chunks
