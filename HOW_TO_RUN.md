# How to Run InCite

This guide covers running **InCite** via Docker Compose (recommended) or locally for development, as well as running tests and retrieval benchmarks.

---

## 1. Environment Configuration

Copy `.env.example` to `.env` in the project root:

```bash
cp .env.example .env
```

Available environment variables:

| Variable | Default | Description |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite+aiosqlite:///./research_platform.db` | Database connection URL (Docker Compose overrides this with MySQL). |
| `GEMINI_API_KEY` | *(empty)* | Optional. Enables Gemini embeddings, Qdrant vector indexing, and LLM-generated RAG answers. Without it, the app uses BM25 + lexical reranking and extractive grounded answers. |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model used for RAG generation. |
| `QDRANT_URL` | `http://127.0.0.1:6333` | Qdrant vector database URL (Docker Compose sets `http://qdrant:6333`). |

---

## Option A: Run Everything with Docker Compose (Recommended)

Docker Compose starts **Frontend (Nginx + React)**, **API (FastAPI)**, **MySQL 8.4**, and **Qdrant**.

```bash
docker compose up --build
```

Once running:
- **Frontend UI:** http://localhost:3000
- **FastAPI Swagger Docs:** http://localhost:8000/docs
- **Health Check:** http://localhost:8000/health
- **Qdrant Dashboard:** http://localhost:6333/dashboard

To stop the stack:

```bash
docker compose down
```

---

## Option B: Run Locally (Without Docker)

### 1. Start the Backend (FastAPI)

Install Python dependencies:

```bash
pip install -r requirements.txt
```

Start the API server (uses local `research_platform.db` SQLite database by default):

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

- **API:** http://127.0.0.1:8000
- **Interactive API Docs:** http://127.0.0.1:8000/docs

### 2. Start the Frontend (Vite + React)

In a separate terminal:

```bash
cd frontend
npm install
npm run dev
```

- **Frontend UI:** http://localhost:5173

---

## 3. Running Retrieval Evaluation Benchmarks

To run the multi-strategy retrieval evaluation (`Fixed-size + BM25`, `Section-aware + BM25`, and `Section-aware + BM25 + Reranking`) on the labeled dataset in `rag/data/evaluation/benchmark.json`:

```bash
python -m rag.evaluation.run_experiments
```

You can also trigger the benchmark from the API (`GET /evaluation/benchmark`) or from the **Evaluation** tab in the web UI.

---

## 4. Running Tests

Run the full test suite from the project root (configured via `pytest.ini`):

```bash
pytest -v
```

---

## 5. Key API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Service health status |
| `GET` | `/metrics` | Request counts, P50/P95 API latency, and token/cost usage |
| `GET` | `/papers` | Paginated paper feed (`search`, `source`, `category` filters) |
| `GET` | `/papers/{id}` | Full paper details, authors, and version history |
| `GET` | `/papers/{id}/news` | Research brief highlights for a paper |
| `POST` | `/ingestion/{source}?query=...` | Ingest live papers from `arxiv` or `openalex` with deduplication |
| `POST` | `/jobs/process/{paper_id}` | Queue PDF download, chunking, and indexing job |
| `GET` | `/jobs/{job_id}` | Check background job status |
| `GET` | `/retrieve/search?query=...` | Hybrid retrieval + reranking with stage latency |
| `POST` | `/chat` | Grounded RAG Q&A with evidence citations and latency |
| `GET` | `/evaluation/benchmark` | Run the saved retrieval evaluation benchmark |
