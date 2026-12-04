# InCite – Research Aggregator

InCite is a research discovery platform with a retrieval-augmented generation (RAG) pipeline for working with research papers. It ingests papers, extracts and indexes their content, and lets users search for relevant information or ask questions with supporting evidence.

The retrieval side is also set up for experiments: different chunking and retrieval strategies can be compared using a labeled benchmark, with quality and latency measured separately.

## What it does

- Ingests research papers from sources such as arXiv and OpenAlex.
- Extracts text from paper PDFs while keeping page information.
- Splits documents into fixed-size or section-aware chunks.
- Creates embeddings and stores vectors in Qdrant.
- Supports semantic and keyword-based retrieval, hybrid search, and reranking.
- Generates answers grounded in retrieved paper content.
- Returns evidence that can be traced back to a paper, section, and page.
- Evaluates retrieval with Recall@K, nDCG@K, and latency measurements.

## How the RAG pipeline works

```text
Research paper PDF
        |
        v
PDF parsing (PyMuPDF)
        |
        v
Text cleaning and normalization
        |
        v
Chunking
  - Fixed-size
  - Section-aware
        |
        v
Embeddings
        |
        v
Qdrant vector store
        |
        v
User query
        |
        v
Retrieval
  - Semantic / vector search
  - Keyword search (BM25)
  - Score fusion
  - Reranking
        |
        v
Relevant paper chunks
        |
        v
Context construction and Gemini
        |
        v
Grounded answer with evidence/citations
```

The generation step is intended to use the retrieved material as its source. If the available context does not support an answer, the system should not make one up.

## Technology

| Area | Technology |
| --- | --- |
| Backend API | Python, FastAPI |
| Frontend | React, Vite, Nginx |
| PDF processing | PyMuPDF |
| Embeddings | Sentence Transformers / Gemini embeddings |
| Vector database | Qdrant |
| Keyword retrieval | BM25 / MySQL Full-Text Search |
| Reranking | Cross-encoder or compatible reranker |
| LLM | Google Gemini API |
| Database | SQLite for the local default; MySQL in Docker Compose |
| Evaluation and tests | Python, pytest |
| Deployment | Docker Compose |

## Getting started

### Requirements

For the Docker setup, install Docker and Docker Compose.

For a local setup, you will need Python and Node.js/npm.

### 1. Configure environment variables

From the project root, create your local environment file:

```bash
cp .env.example .env
```

The application reads the following variables:

| Variable | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite+aiosqlite:///./research_platform.db` | Database connection string. Docker Compose overrides this to use MySQL. |
| `GEMINI_API_KEY` | Empty | Optional. Enables Gemini embeddings, Qdrant vector indexing, and LLM-generated RAG answers. Without it, the app uses BM25 with lexical reranking and extractive grounded answers. |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model used for RAG generation. |
| `QDRANT_URL` | `http://127.0.0.1:6333` | Qdrant URL. Docker Compose uses `http://qdrant:6333`. |

Add your Gemini API key to `.env` if you want to use the Gemini-backed features.

### 2. Run with Docker Compose

This is the recommended way to start the full application. From the project root, run:

```bash
docker compose up --build
```

Docker Compose starts the frontend (Nginx + React), FastAPI backend, MySQL 8.4, and Qdrant.

Once the services are up, open:

| Service | URL |
| --- | --- |
| Frontend | http://localhost:3000 |
| API | http://localhost:8000 |
| Swagger API docs | http://localhost:8000/docs |
| Health check | http://localhost:8000/health |
| Qdrant dashboard | http://localhost:6333/dashboard |

To stop the services:

```bash
docker compose down
```

### 3. Run locally without Docker

If you prefer to run the backend and frontend separately, use two terminals.

**Backend**

Install the Python dependencies from the project root:

```bash
pip install -r requirements.txt
```

Start the FastAPI server:

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

The local setup uses `research_platform.db` (SQLite) by default. The API and interactive docs are available at:

- API: http://127.0.0.1:8000
- Swagger docs: http://127.0.0.1:8000/docs

**Frontend**

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Vite serves the frontend at http://localhost:5173.

## Project layout

The RAG-related code is organized under `rag/`:

```text
rag/
├── data/
│   ├── papers/
│   └── evaluation/
├── ingestion/
│   └── pdf_parser.py
├── chunking/
│   ├── fixed_size.py
│   └── section_aware.py
├── embeddings/
│   └── embedder.py
├── retrieval/
│   ├── qdrant_store.py
│   ├── semantic.py
│   ├── hybrid.py
│   └── reranker.py
├── generation/
│   └── rag.py
├── evaluation/
│   ├── dataset.py
│   ├── metrics.py
│   └── evaluate.py
├── experiments/
├── config.py
├── requirements.txt
└── README.md
```

## Retrieval and document processing

### PDF parsing

PDF text is extracted with PyMuPDF. Page numbers are kept with the extracted text so that later search results and generated answers can point back to the source.

A page-level extraction result has this general shape:

```python
[
    {"page": 1, "text": "Abstract ..."},
    {"page": 2, "text": "1 Introduction ..."}
]
```

### Chunking strategies

Two approaches are used in the retrieval experiments:

**Fixed-size chunking** is the baseline. The documented example uses 500-token chunks with a 100-token overlap.

**Section-aware chunking** tries to keep the structure of a research paper intact, including sections such as Abstract, Introduction, Related Work, Methodology, Experiments, Results, and Conclusion.

Chunks retain metadata such as:

```json
{
  "chunk_id": "paper001_chunk_017",
  "paper_id": "paper001",
  "text": "...",
  "page": 5,
  "section": "Methodology",
  "chunk_strategy": "section_aware"
}
```

Paper title, authors, arXiv ID, DOI, and publication date can also be associated with a chunk where available.

### Retrieval flow

The system supports several retrieval configurations:

1. **Semantic retrieval:** embed the query and search the vector store.
2. **Hybrid retrieval:** combine vector search with keyword search, then fuse the results.
3. **Hybrid retrieval with reranking:** rerank the candidate set to improve the ordering of the most relevant chunks.

The experiments are designed to show whether each added stage improves retrieval quality enough to justify its latency.

### Answer generation

For RAG answers, the retrieved chunks are assembled into context and passed to Gemini. Answers should remain grounded in that context and include enough source information to trace claims to the relevant paper, section, and page.

## Evaluation

The labeled benchmark is stored at:

```text
rag/data/evaluation/benchmark.json
```

The evaluation corpus is stored at:

```text
rag/data/evaluation/corpus.json
```

Run the retrieval experiments from the project root:

```bash
python -m rag.evaluation.run_experiments
```

The same benchmark can also be triggered through `GET /evaluation/benchmark` or from the **Evaluation** tab in the web interface.

The metrics include:

- **Recall@K:** the proportion of known relevant chunks found in the top K results.
- **nDCG@K:** how well the results are ordered, giving more credit when relevant chunks appear near the top.
- **P50 and P95 latency:** typical and slower-end request latency.

### Recorded benchmark results

The results below are from the 15-query labeled benchmark and the 5-paper evaluation corpus, using `python -m rag.evaluation.run_experiments`.

| System | Retrieval | Recall@5 | Recall@10 | nDCG@5 | nDCG@10 | P50 latency | P95 latency |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | Fixed-size + BM25 | 0.9778 | 1.0000 | 0.8490 | 0.8602 | 0.115 ms | 2.088 ms |
| Experiment 1 | Section-aware + BM25 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.045 ms | 0.061 ms |
| Experiment 2 | Section-aware + BM25 + reranking | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.204 ms | 0.255 ms |

These are the recorded results for that benchmark run, not a guarantee of performance on other datasets or machines. When `GEMINI_API_KEY` and `QDRANT_URL` are configured, `/retrieve/search` uses hybrid retrieval (Qdrant dense search + BM25 reciprocal rank fusion) followed by cross-encoder reranking.

### Failure analysis and latency

Retrieval failures can be investigated by stage, including:

- PDF extraction problems or missing source information
- Chunk boundaries that split useful context
- Semantic or keyword search misses
- Hybrid score-fusion issues
- Reranking errors
- Incorrect ground-truth labels

The system also tracks important stages such as PDF fetching and parsing, chunking, embedding, indexing, query embedding, retrieval, reranking, and LLM generation. This helps separate retrieval performance from generation performance.

## Tests

Run the test suite from the project root:

```bash
pytest -v
```

The test configuration is defined in `pytest.ini`.

## API endpoints

The main endpoints are:

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Service health status |
| `GET` | `/metrics` | Request counts, P50/P95 API latency, and token/cost usage |
| `GET` | `/papers` | Paginated paper feed with `search`, `source`, and `category` filters |
| `GET` | `/papers/{id}` | Paper details, authors, and version history |
| `GET` | `/papers/{id}/news` | Research brief highlights for a paper |
| `POST` | `/ingestion/{source}?query=...` | Ingest papers from `arxiv` or `openalex`, with deduplication |
| `POST` | `/jobs/process/{paper_id}` | Queue PDF download, chunking, and indexing |
| `GET` | `/jobs/{job_id}` | Check background job status |
| `GET` | `/retrieve/search?query=...` | Hybrid retrieval and reranking, including stage latency |
| `POST` | `/chat` | Grounded RAG Q&A with evidence citations and latency |
| `GET` | `/evaluation/benchmark` | Run the saved retrieval evaluation benchmark |

## Current implementation status

The project notes mark the following areas as completed:

- RAG module architecture
- Fixed-size and section-aware chunking
- Embeddings and Qdrant integration
- Semantic and hybrid retrieval
- Reranking and RAG generation
- Page-level metadata and PDF parser design
- Multi-stage deduplication and version resolution
- Labeled evaluation dataset
- Recall@K and nDCG@K evaluation
- Failure analysis categories
- P50/P95 latency measurement

## A note on the experiments

The retrieval work is being built around a simple rule: keep a baseline, measure each change, and compare the results. Retrieval quality should be evaluated independently of answer generation, and every answer should be traceable through its retrieved chunk to the original paper.

For reproducibility, record the embedding model, chunk size and overlap, top-K setting, retrieval strategy, reranker, dataset version, evaluation scores, and latency for each run.
