import { useEffect, useState } from "react";
import "./App.css";

const API_URL =
    import.meta.env.VITE_API_URL ||
    (typeof window !== "undefined" && window.location.port === "3000"
        ? "/api"
        : "http://127.0.0.1:8000");

function App() {
    // ==================================================
    // NAVIGATION & PREFERENCE STATE
    // ==================================================
    const [activeTab, setActiveTab] = useState("feed"); // "feed" | "evaluation"
    const [preferences, setPreferences] = useState(null);
    const [field, setField] = useState("");
    const [interests, setInterests] = useState("");
    const [goal, setGoal] = useState("");

    // ==================================================
    // PAPER FEED STATE
    // ==================================================
    const [papers, setPapers] = useState([]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const [searchValue, setSearchValue] = useState("");

    // ==================================================
    // TOPIC DISCOVERY STATE
    // ==================================================
    const [discoverQuery, setDiscoverQuery] = useState("");
    const [discoverStatus, setDiscoverStatus] = useState("");
    const [discovering, setDiscovering] = useState(false);

    // ==================================================
    // PAPER DETAILS & CHAT STATE
    // ==================================================
    const [selectedPaper, setSelectedPaper] = useState(null);
    const [paperNews, setPaperNews] = useState([]);
    const [processJob, setProcessJob] = useState(null);
    const [chatQuery, setChatQuery] = useState("");
    const [chatAnswer, setChatAnswer] = useState(null);
    const [chatLoading, setChatLoading] = useState(false);

    // ==================================================
    // EVALUATION & METRICS STATE
    // ==================================================
    const [metricsData, setMetricsData] = useState(null);
    const [benchmarkData, setBenchmarkData] = useState(null);
    const [evalLoading, setEvalLoading] = useState(false);

    const mapPaper = (paper) => ({
        ...paper,
        id: paper.paper_id,
        publicationDate: paper.published_at ? paper.published_at.slice(0, 10) : "Unknown",
        citationCount: paper.citation_count ?? 0,
        authors: paper.authors || [],
    });

    const fetchPapers = async (searchTerm = "") => {
        try {
            setLoading(true);
            setError("");
            const params = new URLSearchParams({ limit: "50" });
            if (searchTerm && searchTerm.trim()) {
                params.set("search", searchTerm.trim());
            }
            const response = await fetch(`${API_URL}/papers?${params.toString()}`);
            if (!response.ok) {
                throw new Error("Failed to fetch research papers");
            }
            const data = await response.json();
            setPapers((data.items || []).map(mapPaper));
        } catch (err) {
            console.error(err);
            setError("Unable to load research papers. Make sure the backend is running.");
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        const saved = localStorage.getItem("incitePreferences");
        if (saved) {
            const parsed = JSON.parse(saved);
            setPreferences(parsed);
            setField(parsed.field || "");
            setInterests(parsed.interests || "");
            setGoal(parsed.goal || "");
            fetchPapers("");
            window.history.replaceState({ view: "feed" }, "", window.location.pathname);
        }
    }, []);

    useEffect(() => {
        const handleBrowserBack = () => {
            setSelectedPaper(null);
            setChatAnswer(null);
            setProcessJob(null);
        };
        window.addEventListener("popstate", handleBrowserBack);
        return () => window.removeEventListener("popstate", handleBrowserBack);
    }, []);

    const savePreferences = (event) => {
        event.preventDefault();
        if (!field.trim() || !interests.trim() || !goal.trim()) {
            setError("Please complete all three fields.");
            return;
        }
        const newPreferences = {
            field: field.trim(),
            interests: interests.trim(),
            goal: goal.trim(),
        };
        localStorage.setItem("incitePreferences", JSON.stringify(newPreferences));
        setPreferences(newPreferences);
        setError("");
        setActiveTab("feed");
        fetchPapers(newPreferences.interests);
    };

    const changePreferences = () => {
        setPreferences(null);
        setSelectedPaper(null);
        setPapers([]);
        setActiveTab("feed");
    };

    const handleSearch = (event) => {
        event.preventDefault();
        fetchPapers(searchValue);
    };

    const handleDiscover = async (event) => {
        event.preventDefault();
        const topic = discoverQuery.trim();
        if (!topic) return;
        setDiscovering(true);
        setDiscoverStatus("");
        try {
            const params = new URLSearchParams({ query: topic, limit: "10" });
            const res = await fetch(`${API_URL}/ingestion/discover?${params.toString()}`, {
                method: "POST",
            });
            const data = await res.json();
            if (!res.ok) {
                throw new Error(data.detail || "Discovery failed");
            }
            const errorNote = Object.keys(data.source_errors || {}).length
                ? ` (${Object.entries(data.source_errors)
                      .map(([src, msg]) => `${src} unavailable: ${msg}`)
                      .join("; ")})`
                : "";
            setDiscoverStatus(
                `"${data.query}" · ${data.created} new, ${data.updated} updated, ` +
                    `${data.duplicates} duplicates across arXiv & OpenAlex ` +
                    `(${data.duration_ms} ms)${errorNote}`
            );
            if (data.created === 0 && data.updated === 0 && data.duplicates > 0) {
                setDiscoverStatus(
                    `"${data.query}" · these recent papers are already in your library` +
                        ` (${data.duplicates} duplicates, ${data.duration_ms} ms)`
                );
            }
            fetchPapers("");
        } catch (err) {
            setDiscoverStatus(`Discovery error: ${err.message}`);
        } finally {
            setDiscovering(false);
        }
    };

    const openPaperDetails = async (paper) => {
        window.history.pushState({ view: "paper", paperId: paper.id }, "", window.location.pathname);
        setSelectedPaper(paper);
        setChatAnswer(null);
        setChatQuery("");
        setProcessJob(null);
        setPaperNews([]);

        try {
            const [detailRes, newsRes] = await Promise.all([
                fetch(`${API_URL}/papers/${encodeURIComponent(paper.id)}`),
                fetch(`${API_URL}/papers/${encodeURIComponent(paper.id)}/news`),
            ]);
            if (detailRes.ok) {
                const detail = await detailRes.json();
                setSelectedPaper(mapPaper(detail));
            }
            if (newsRes.ok) {
                setPaperNews(await newsRes.json());
            }
        } catch (err) {
            console.error("Failed to load paper details:", err);
        }
    };

    const triggerProcessingJob = async () => {
        if (!selectedPaper) return;
        setProcessJob({ status: "queued" });
        try {
            const res = await fetch(`${API_URL}/jobs/process/${encodeURIComponent(selectedPaper.id)}`, {
                method: "POST",
            });
            const data = await res.json();
            setProcessJob(data);
            if (data.job_id && (data.status === "queued" || data.status === "running")) {
                const poll = setInterval(async () => {
                    const statusRes = await fetch(`${API_URL}/jobs/${data.job_id}`);
                    if (!statusRes.ok) {
                        clearInterval(poll);
                        return;
                    }
                    const jobState = await statusRes.json();
                    setProcessJob(jobState);
                    if (jobState.status === "completed" || jobState.status === "failed") {
                        clearInterval(poll);
                    }
                }, 1500);
            }
        } catch (err) {
            setProcessJob({ status: "failed", error: err.message });
        }
    };

    const askPaper = async (event) => {
        event.preventDefault();
        if (!chatQuery.trim() || !selectedPaper) return;
        setChatLoading(true);
        try {
            const response = await fetch(`${API_URL}/chat`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ query: chatQuery, paper_id: selectedPaper.id }),
            });
            if (!response.ok) throw new Error("Chat request failed");
            setChatAnswer(await response.json());
        } catch {
            setChatAnswer({
                answer: "Unable to reach the research assistant. Make sure the API is running.",
                sources: [],
            });
        } finally {
            setChatLoading(false);
        }
    };

    const loadEvaluationView = async () => {
        setActiveTab("evaluation");
        setSelectedPaper(null);
        try {
            const res = await fetch(`${API_URL}/metrics`);
            if (res.ok) {
                setMetricsData(await res.json());
            }
        } catch (err) {
            console.error("Failed to fetch metrics:", err);
        }
    };

    const runBenchmark = async () => {
        setEvalLoading(true);
        try {
            const res = await fetch(`${API_URL}/evaluation/benchmark`);
            if (res.ok) {
                setBenchmarkData(await res.json());
            }
            const mRes = await fetch(`${API_URL}/metrics`);
            if (mRes.ok) {
                setMetricsData(await mRes.json());
            }
        } catch (err) {
            console.error("Failed to run benchmark:", err);
        } finally {
            setEvalLoading(false);
        }
    };

    // ==================================================
    // PAPER DETAILS VIEW
    // ==================================================
    if (selectedPaper) {
        const latestVersion = selectedPaper.versions?.[selectedPaper.versions.length - 1];
        const pdfUrl = latestVersion?.pdf_url;

        return (
            <div className="app">
                <nav className="navbar">
                    <div
                        className="logo"
                        onClick={() => {
                            setSelectedPaper(null);
                            setActiveTab("feed");
                        }}
                    >
                        InCite
                    </div>
                    <div className="nav-links">
                        <span
                            onClick={() => {
                                setSelectedPaper(null);
                                setActiveTab("feed");
                            }}
                        >
                            Research
                        </span>
                        <span onClick={loadEvaluationView}>Evaluation</span>
                        <span onClick={changePreferences}>Preferences</span>
                    </div>
                </nav>

                <main className="paper-details">
                    <button className="back-button" onClick={() => window.history.back()}>
                        ← Back to Research
                    </button>

                    <div className="paper-source">
                        {selectedPaper.source} · v{selectedPaper.version || 1}
                        {selectedPaper.primary_category ? ` · ${selectedPaper.primary_category}` : ""}
                    </div>

                    <h1>{selectedPaper.title}</h1>

                    <div className="paper-meta">
                        <strong>Authors:</strong>{" "}
                        <span>{selectedPaper.authors?.join(", ") || "Unknown"}</span>
                    </div>
                    <div className="paper-meta">
                        <strong>Published:</strong> <span>{selectedPaper.publicationDate}</span>
                    </div>
                    <div className="paper-meta">
                        <strong>Citations:</strong>{" "}
                        <span>{selectedPaper.citationCount ?? "Not available"}</span>
                    </div>
                    {selectedPaper.doi && (
                        <div className="paper-meta">
                            <strong>DOI:</strong> <span>{selectedPaper.doi}</span>
                        </div>
                    )}

                    <section>
                        <h2>Abstract</h2>
                        <p>{selectedPaper.abstract || "Abstract not available."}</p>
                    </section>

                    {paperNews.length > 0 && (
                        <section className="detail-card">
                            <h2>Research Brief</h2>
                            {paperNews.map((item, idx) => (
                                <div key={idx}>
                                    <strong>{item.headline}</strong>
                                    <p style={{ marginTop: "6px", color: "#4b5563" }}>{item.summary}</p>
                                </div>
                            ))}
                        </section>
                    )}

                    {selectedPaper.versions?.length > 0 && (
                        <section className="detail-card">
                            <h2>Version History</h2>
                            {selectedPaper.versions.map((v) => (
                                <div className="version-item" key={v.version_number}>
                                    <span>
                                        <strong>v{v.version_number}</strong>{" "}
                                        {v.diff_summary ? `— ${v.diff_summary}` : ""}
                                    </span>
                                    <span>{v.published_at ? v.published_at.slice(0, 10) : ""}</span>
                                </div>
                            ))}
                        </section>
                    )}

                    <section>
                        <h2>PDF & Indexing</h2>
                        <div className="paper-actions" style={{ display: "flex", gap: "12px", flexWrap: "wrap" }}>
                            {pdfUrl && (
                                <a href={pdfUrl} target="_blank" rel="noreferrer" className="secondary-button">
                                    Open PDF
                                </a>
                            )}
                            <button className="action-btn" onClick={triggerProcessingJob}>
                                Process & Index PDF
                            </button>
                        </div>
                        {processJob && (
                            <p style={{ marginTop: "10px", fontSize: "13px", color: "#374151" }}>
                                Job status: <strong>{processJob.status}</strong>
                                {processJob.result?.chunks !== undefined
                                    ? ` · ${processJob.result.chunks} chunks extracted`
                                    : ""}
                                {processJob.error ? ` · ${processJob.error}` : ""}
                            </p>
                        )}
                    </section>

                    <section className="chat-section">
                        <h2>Chat About This Paper</h2>
                        <p>Ask a question and get an answer grounded in this paper&apos;s indexed evidence.</p>
                        <form className="search-form" onSubmit={askPaper}>
                            <input
                                value={chatQuery}
                                onChange={(event) => setChatQuery(event.target.value)}
                                placeholder="What is the main contribution?"
                            />
                            <button type="submit" disabled={chatLoading}>
                                {chatLoading ? "Thinking..." : "Ask"}
                            </button>
                        </form>
                        {chatAnswer && (
                            <div className="chat-answer">
                                <p>{chatAnswer.answer}</p>
                                {chatAnswer.latency_ms && (
                                    <p style={{ fontSize: "12px", color: "#6b7280", marginTop: "8px" }}>
                                        Latency: {chatAnswer.latency_ms.total_ms} ms (retrieval{" "}
                                        {chatAnswer.latency_ms.retrieval_ms} ms, LLM{" "}
                                        {chatAnswer.latency_ms.llm_ms} ms)
                                    </p>
                                )}
                                {chatAnswer.sources?.length > 0 && (
                                    <div className="chat-sources">
                                        {chatAnswer.sources.map((source, index) => (
                                            <div className="source-chip" key={`${source.paper_id}-${index}`}>
                                                <strong>
                                                    Evidence {index + 1}
                                                    {source.section ? ` · ${source.section}` : ""}
                                                    {source.page ? ` · p.${source.page}` : ""}
                                                </strong>
                                                {source.snippet && (
                                                    <div className="source-snippet">&ldquo;{source.snippet}&rdquo;</div>
                                                )}
                                            </div>
                                        ))}
                                    </div>
                                )}
                            </div>
                        )}
                    </section>
                </main>
            </div>
        );
    }

    // ==================================================
    // EVALUATION & METRICS VIEW
    // ==================================================
    if (preferences && activeTab === "evaluation") {
        const experiments = benchmarkData?.experiments || {};
        return (
            <div className="app">
                <nav className="navbar">
                    <div className="logo" onClick={() => setActiveTab("feed")}>
                        InCite
                    </div>
                    <div className="nav-links">
                        <span onClick={() => setActiveTab("feed")}>Research</span>
                        <span style={{ color: "#4f46e5", fontWeight: 700 }}>Evaluation</span>
                        <span onClick={changePreferences}>Preferences</span>
                    </div>
                </nav>

                <main className="research-container">
                    <div className="results-header">
                        <div>
                            <h2>Retrieval Evaluation & System Metrics</h2>
                            <p>Measure Recall@K, nDCG@K, failure categories, and P50/P95 latency.</p>
                        </div>
                        <button className="action-btn" onClick={runBenchmark} disabled={evalLoading}>
                            {evalLoading ? "Running..." : "Run Retrieval Benchmark"}
                        </button>
                    </div>

                    {metricsData && (
                        <div className="metrics-grid">
                            <div className="metric-box">
                                <div className="label">Total API Requests</div>
                                <div className="value">{metricsData.requests}</div>
                            </div>
                            <div className="metric-box">
                                <div className="label">P50 API Latency</div>
                                <div className="value">{metricsData.p50_ms} ms</div>
                            </div>
                            <div className="metric-box">
                                <div className="label">P95 API Latency</div>
                                <div className="value">{metricsData.p95_ms} ms</div>
                            </div>
                            <div className="metric-box">
                                <div className="label">LLM Tokens Used</div>
                                <div className="value">
                                    {(metricsData.usage?.input_tokens || 0) +
                                        (metricsData.usage?.output_tokens || 0)}
                                </div>
                            </div>
                        </div>
                    )}

                    {benchmarkData && (
                        <>
                            <p style={{ color: "#4b5563", fontSize: "14px" }}>
                                Corpus: <strong>{benchmarkData.corpus_papers}</strong> papers · Queries:{" "}
                                <strong>{benchmarkData.benchmark_queries}</strong> · Fixed-size chunks:{" "}
                                <strong>{benchmarkData.chunk_counts?.fixed_size}</strong> · Section-aware chunks:{" "}
                                <strong>{benchmarkData.chunk_counts?.section_aware}</strong>
                            </p>
                            <table className="eval-table">
                                <thead>
                                    <tr>
                                        <th>Experiment</th>
                                        <th>Recall@5</th>
                                        <th>Recall@10</th>
                                        <th>nDCG@5</th>
                                        <th>nDCG@10</th>
                                        <th>P50 (ms)</th>
                                        <th>P95 (ms)</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {Object.entries(experiments).map(([name, report]) => (
                                        <tr key={name}>
                                            <td>
                                                <strong>{name}</strong>
                                            </td>
                                            <td>{report.summary["recall@5"]}</td>
                                            <td>{report.summary["recall@10"]}</td>
                                            <td>{report.summary["ndcg@5"]}</td>
                                            <td>{report.summary["ndcg@10"]}</td>
                                            <td>{report.latency?.p50_ms}</td>
                                            <td>{report.latency?.p95_ms}</td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </>
                    )}
                </main>
            </div>
        );
    }

    // ==================================================
    // ONBOARDING / PREFERENCES SCREEN
    // ==================================================
    if (!preferences) {
        return (
            <div className="app">
                <nav className="navbar">
                    <div className="logo">InCite</div>
                </nav>

                <div className="onboarding-page">
                    <div className="onboarding-card">
                        <div className="onboarding-label">PERSONALIZE YOUR RESEARCH</div>
                        <h1>Welcome to InCite</h1>
                        <p className="onboarding-subtitle">
                            Tell InCite what you want to research. We&apos;ll use your preferences to find
                            the latest research papers from OpenAlex and arXiv.
                        </p>

                        <form onSubmit={savePreferences} className="onboarding-form">
                            <div className="form-group">
                                <label>1. Research Field</label>
                                <input
                                    type="text"
                                    value={field}
                                    onChange={(e) => setField(e.target.value)}
                                    placeholder="e.g. Artificial Intelligence, Medicine, Robotics"
                                />
                            </div>
                            <div className="form-group">
                                <label>2. Specific Interests</label>
                                <input
                                    type="text"
                                    value={interests}
                                    onChange={(e) => setInterests(e.target.value)}
                                    placeholder="e.g. Transformers, Attention, RAG"
                                />
                            </div>
                            <div className="form-group">
                                <label>3. Your Research Goal</label>
                                <textarea
                                    value={goal}
                                    onChange={(e) => setGoal(e.target.value)}
                                    placeholder="e.g. I want to learn about the latest techniques, research trends and important developments."
                                    rows="5"
                                />
                            </div>
                            {error && <p className="form-error">{error}</p>}
                            <button type="submit" className="onboarding-submit">
                                Discover My Research →
                            </button>
                        </form>
                    </div>
                </div>
            </div>
        );
    }

    // ==================================================
    // MAIN RESEARCH FEED
    // ==================================================
    return (
        <div className="app">
            <nav className="navbar">
                <div className="logo">InCite</div>
                <div className="nav-links">
                    <span style={{ color: "#4f46e5", fontWeight: 700 }}>Research</span>
                    <span onClick={loadEvaluationView}>Evaluation</span>
                    <span onClick={changePreferences}>Preferences</span>
                </div>
            </nav>

            <section className="research-hero">
                <div>
                    <div className="personalized-label">YOUR PERSONALIZED FEED</div>
                    <h1>
                        Latest Research
                        <br />
                        For You.
                    </h1>
                    <p>
                        Latest papers in <strong>{field}</strong> based on your interests in{" "}
                        <strong>{interests}</strong>
                    </p>
                </div>

                <form className="search-form" onSubmit={handleSearch}>
                    <input
                        type="text"
                        value={searchValue}
                        onChange={(event) => setSearchValue(event.target.value)}
                        placeholder="Search indexed papers..."
                    />
                    <button type="submit">Search</button>
                </form>
            </section>

            <main className="research-container">
                <div className="preference-summary">
                    <div>
                        <strong>Your research goal</strong>
                        <p>{goal}</p>
                    </div>
                    <div style={{ display: "flex", gap: "10px" }}>
                        <button onClick={() => fetchPapers("")}>Show All Papers</button>
                        <button onClick={changePreferences}>Change Preferences</button>
                    </div>
                </div>

                <form className="ingest-bar" onSubmit={handleDiscover}>
                    <div className="discover-label">🔎 Discover recent papers</div>
                    <input
                        type="text"
                        value={discoverQuery}
                        onChange={(e) => setDiscoverQuery(e.target.value)}
                        placeholder="Enter any topic — e.g. speculative decoding, RAG, graph neural networks..."
                    />
                    <button type="submit" disabled={discovering}>
                        {discovering ? "Searching arXiv & OpenAlex..." : "Find Papers"}
                    </button>
                    {discoverStatus && <div className="ingest-status">{discoverStatus}</div>}
                </form>

                <div className="results-header">
                    <div>
                        <h2>Latest Research</h2>
                        <p>
                            Indexed &amp; deduplicated papers from <strong>arXiv &amp; OpenAlex</strong>
                        </p>
                    </div>
                    {!loading && !error && <div className="result-count">{papers.length} papers</div>}
                </div>

                {loading && (
                    <div className="status-message">
                        <div className="loader"></div>
                        <p>Finding the latest research for you...</p>
                    </div>
                )}

                {!loading && error && (
                    <div className="error-message">
                        <h3>Something went wrong</h3>
                        <p>{error}</p>
                    </div>
                )}

                {!loading && !error && papers.length === 0 && (
                    <div className="status-message">
                        <h3>No matching papers found</h3>
                        <p>Search any topic above to pull the latest papers from arXiv &amp; OpenAlex.</p>
                    </div>
                )}

                {!loading && !error && papers.length > 0 && (
                    <div className="papers-grid">
                        {papers.map((paper) => (
                            <article className="paper-card" key={paper.id}>
                                <div className="card-top">
                                    <span className="source-badge">{paper.source}</span>
                                    <span className="year">{paper.publicationDate}</span>
                                </div>
                                <h3>{paper.title}</h3>
                                <p className="authors">
                                    {paper.authors?.join(", ") || "Unknown authors"}
                                </p>
                                <p className="abstract">
                                    {paper.abstract
                                        ? paper.abstract.length > 250
                                            ? paper.abstract.substring(0, 250) + "..."
                                            : paper.abstract
                                        : "Abstract not available."}
                                </p>
                                <div className="card-bottom">
                                    <div className="citation">
                                        Version: v{paper.version || 1}
                                    </div>
                                    <button onClick={() => openPaperDetails(paper)}>
                                        Read Paper →
                                    </button>
                                </div>
                            </article>
                        ))}
                    </div>
                )}
            </main>

            <footer>
                <p>InCite — AI Powered Research Aggregator</p>
                <p>Personalized using OpenAlex &amp; arXiv</p>
            </footer>
        </div>
    );
}

export default App;
