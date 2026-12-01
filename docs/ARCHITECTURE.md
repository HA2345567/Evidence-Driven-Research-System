# Fieldnote architecture

This guide describes the implemented system as of **October 26, 2026**. It separates the React workspace and connection adapter from the existing Python research code. Suggested improvements are identified at the end; they are not implemented by this documentation change.

![System overview](assets/architecture.svg)

[Open the vector diagram](assets/architecture.svg) · [Download the PNG](assets/architecture.png)

## 1. System boundaries

| Boundary | Components | Responsibility |
| :--- | :--- | :--- |
| Browser | React, `App.jsx`, `useResearch.js` | Topic entry, history selection, polling, inline report/review/source tabs, export. |
| Local development server | Vite, `vite.config.js` | Serve the UI and proxy `/api` requests to port 8000. |
| Frontend connection adapter | `bridge.py` | Validate requests, admit one active run, start a worker, persist state, expose local HTTP endpoints. |
| Worker process | `bridge_worker.py` | Call the existing pipeline and translate observed console messages and returned state into JSON-line events. |
| Research package | `research/pipeline.py`, `research/agents.py`, `research/tools.py` | Define orchestration, prompts, model calls, web search, and extraction behavior. |
| External services | NVIDIA, Tavily, source websites | Generate model responses, return search results, and serve page content. |
| Local persistence | `frontend/.data/research.sqlite3` | Store run state and outputs for reopening in the UI. |

The adapter does not monkeypatch the research package. Model selection and prompts live in `research/agents.py`; tool behavior lives in `research/tools.py`; execution order lives in `research/pipeline.py`.

## 2. Component graph

```mermaid
flowchart TB
    subgraph Browser[Browser]
        App[React workspace]
        Hook[useResearch state and API requests]
        App --> Hook
    end
    subgraph Frontend[Frontend connection layer]
        Proxy[Vite /api proxy :5173]
        API[ThreadingHTTPServer :8000]
        Executor[Single background executor]
        Worker[Isolated Python worker]
        Database[(Local SQLite history)]
        Proxy --> API
        API --> Executor --> Worker
        API <--> Database
    end
    subgraph Existing[Existing Python project]
        Pipeline[run_research_pipeline]
        Search[Search agent]
        Reader[Reader agent]
        Writer[Writer chain]
        Verifier[Evidence verifier]
        Synthesis[Bounded report revision]
        Critic[Critic chain]
        Pipeline --> Search --> Reader --> Writer --> Verifier --> Synthesis --> Critic
    end
    Hook --> Proxy
    Worker -->|Import and invoke| Pipeline
    Worker -->|JSON-line observations| Executor
    Executor -->|Persist progress and outputs| Database
    Search -->|web_search| Tavily[Tavily API]
    Reader -->|scrape_url| Pages[Source websites]
    Search -. Model calls .-> NVIDIA[NVIDIA API]
    Reader -. Model calls .-> NVIDIA
    Writer -. Model calls .-> NVIDIA
    Verifier -. Model calls .-> NVIDIA
    Synthesis -. Model calls .-> NVIDIA
    Critic -. Model calls .-> NVIDIA
```

The graph expresses a sequential research workflow. The agents do not execute in parallel. The HTTP server can answer UI requests while the single background executor waits for the worker.

## 3. Request and execution sequence

```mermaid
sequenceDiagram
    actor User
    participant UI as React app
    participant API as Local bridge
    participant DB as SQLite
    participant Worker as Worker process
    participant Pipeline as Existing pipeline

    User->>UI: Enter topic and start research
    UI->>API: POST /api/research
    API->>API: Validate topic, configuration, active run
    API->>DB: Save queued run
    API-->>UI: 202 + run ID
    API->>Worker: Spawn with topic argument and empty stdin
    Worker-->>API: ready event
    Worker->>Pipeline: run_research_pipeline(topic)
    loop Search, reader, writer, verifier, synthesis, critic
        Pipeline-->>Worker: Existing console stage/output messages
        Worker-->>API: stage or output event
        API->>DB: Save latest state
        UI->>API: GET /api/research/{id}
        API->>DB: Read saved state
        API-->>UI: Status and available output
    end
    Pipeline-->>Worker: Research state with sources and verification
    Worker-->>API: result event
    API->>DB: Save final state and finished timestamp
    UI->>API: GET /api/research/{id}
    API-->>UI: Completed run
    UI-->>User: Report, source links, critic review
```

### Worker startup

The worker receives the topic as a process argument. Its stdin is connected to `subprocess.DEVNULL`; stdout carries JSON-line events, and stderr goes to a temporary error file.

The independent stdin is deliberate. The bridge reads its own input pipe for launcher shutdown messages. Inheriting that same pipe previously blocked Windows Python during standard-stream initialization. The adapter now isolates the worker's input and emits a `ready` event before importing the original pipeline.

The worker uses Python's `-B` option to avoid writing bytecode while loading the existing project.

## 4. Pipeline contract

The original entry point is:

```python
run_research_pipeline(topic: str) -> dict
```

The dictionary contains:

| Field | Produced by | Used by |
| :--- | :--- | :--- |
| `search_results` | Search agent's final message plus structured search source records | Reader, writer, frontend source display. |
| `scraped_content` | Reader agent's final message plus successful page excerpts and URLs | Agent-output disclosure. |
| `report` | Writer chain | Critic, report viewer, Markdown export. |
| `feedback` | Critic chain | Review viewer and score extraction. |
| `sources` | Search records enriched with successful page excerpts and read status | Bridge persistence and source status display. |
| `verification` | Verifier output checked against report text and exact source quotes, including bounded revision cycles | Evidence tab, export, and quality status. |

### Important constraints

- Search is capped at two queries per run and exposes up to five results per call, including each result's title, URL, a short snippet, and retrieval timestamp. The tool returns these as structured JSON records.
- The search agent's final answer is free-form text. The pipeline also retains the actual `web_search` tool messages and extracts their explicit URL records. A run fails if no usable source URLs are returned by the tool.
- The reader receives explicit source URLs followed by the search results. The previous 800-character truncation has been removed.
- The reader receives a per-run `scrape_url` tool restricted to exact URLs returned by search. It may try another approved source after a failed request; duplicate reads are cached and total page reads are capped at eight.
- The fetcher allows only public HTTP(S) destinations, blocks credentials and unusual ports, validates every redirect, rejects cross-domain redirects, and allows at most three redirects. Requests have connect/read timeouts of 3/8 seconds, a 1 MB response limit, and a 6,000-character extracted-text limit.
- The writer requests an introduction, at least three key findings, a conclusion, and inline citations to the source IDs.
- The verifier asks for report passages, citation IDs, evidence quotes, and supported/conflicting/unsupported labels. The pipeline validates that passages exist in the report, cited IDs appear in those passages, and quotes occur in retrieved source text. Labels without valid quotes are downgraded to unsupported. This model-assisted check cannot guarantee entailment.
- Synthesis revises flagged claims at most twice, preserving supported claims and citations, qualifying unsupported claims, and describing conflicting evidence. The final revised report is checked again before critique.
- The critic requests a score out of ten, strengths, areas to improve, and a one-line verdict.

Reader success is checked against tool messages rather than the final summary alone. This establishes that page content was returned, but does not certify its factual accuracy or quality.

## 5. Observation protocol

The worker observes the pipeline's existing print calls and sends one JSON object per stdout line:

| Event | Meaning | Bridge action |
| :--- | :--- | :--- |
| `ready` | Worker script initialized. | Record `worker_started_at`. |
| `stage` | A known stage-start message was printed. | Mark earlier stages complete; start the observed stage. |
| `output` | A known stage-output print was observed. | Persist text and derive display metadata. |
| `result` | The original pipeline returned its state. | Persist final fields and mark execution complete. |
| `error` | The worker caught an exception. | Record the error, mark the run failed, and mark any running stage failed. |

This is an adapter to a console-oriented pipeline, not a native pipeline event API. Renaming its printed stage or output markers can break intermediate progress display. The final returned dictionary is still needed to populate final output.

Importing `research/tools.py` does not start a search; the Tavily client is created on the first explicit search call.

## 6. Run lifecycle and persistence

```mermaid
stateDiagram-v2
    [*] --> queued: Valid request accepted
    queued --> running: Background execution begins
    running --> complete: Pipeline returns its state
    running --> failed: Exception or worker failure
    queued --> failed: Bridge restarts
    running --> failed: Bridge restarts
    complete --> [*]
    failed --> [*]
```

**`complete` describes execution, not research quality.** The evidence tab exposes claim-check results, but source interpretation still needs human review.

The SQLite `runs` table stores the run ID, creation time, and a JSON payload. That payload contains the topic, stage timestamps, execution status, original outputs, derived source links, score, word count, and any error. State is saved as events arrive, so earlier observed outputs can survive a later failure.

Recent-history queries return at most 100 runs. Startup recovery uses that same recent-run listing to mark unfinished runs as failed. A retry creates a new run; there is no stage-level resume operation.

The browser saves the selected run ID in local storage when available. Provider credentials and full research history are not stored there.

## 7. HTTP and frontend contracts

| Endpoint | Success | Relevant errors |
| :--- | :--- | :--- |
| `GET /api/health` | `200`; status, missing variable names, model name | `ready` indicates configuration presence, not a successful provider request. |
| `POST /api/research` | `202`; new queued run | `422` for an invalid topic, `409` for another active run, `503` for missing keys. |
| `GET /api/research` | `200`; recent run summaries | No pagination beyond the current 100-run limit. |
| `GET /api/research/{id}` | `200`; saved run detail | `404` if the run does not exist. |

Selected-run polling runs every 1.5 seconds and stops after a terminal status. Connection and history refresh every 5 seconds. Changing the selected run aborts its prior fetch context. The default frontend request timeout is 15 seconds; that HTTP timeout does not cancel research running in the worker.

Structured source records and validated claim checks are persisted with each completed run. The verifier output remains a model judgment and does not provide a human-reviewed or benchmarked quality guarantee.

## 8. Configuration and local boundaries

- The bridge binds to `127.0.0.1:8000`; Vite serves the UI at `127.0.0.1:5173`.
- The bridge and existing Python code load the project root `.env`.
- All six model stages use `NVIDIA_API_KEY`; Tavily uses `TAVILY_API_KEY`.
- The current model name is read from the literal model configuration in `research/agents.py` without importing that module for health checks.
- Provider keys are not returned in the API. Known configured key values are removed from error messages before display.
- Search queries go to Tavily. Model prompts and research context go to NVIDIA. Scraping requests go to source websites.
- There is no login, tenancy model, distributed queue, or production deployment boundary in the current local adapter.

## 9. Verification boundaries

`frontend/tests/test_bridge.py` covers HTTP validation and configuration handling, credential redaction, persistent results, restart recovery, pipeline event compatibility, exception propagation, and actual subprocess startup with an independent input stream. `frontend/tests/test_reader_pipeline.py` covers preserving tool URLs, late URLs and parentheses in URLs, rejecting failed or absent reader tool results, HTTP errors, and Unicode extraction.

The checks execute the original pipeline with substituted external components and use temporary storage. They establish adapter compatibility; they do not assert the factual quality of live model output or the availability of external services.

## 10. Proposed next architecture improvements

The source-record and claim-verification foundations are implemented. These are the remaining design recommendations.

| Priority | Improvement | Benefit |
| :--- | :--- | :--- |
| First | Complete the 24-case agent, baseline, and judge runs and collect human ratings. | Measures quality against the frozen 65-page corpus. |
| Next | Replace console stage detection with typed progress events. | Keeps the adapter independent of print formatting. |
| Later | Extend checkpoint recovery to cloud jobs and failures before a page is read. | Avoids repeating more completed work after interruptions. |
| If deployment expands | Pin validated DNS addresses, then add authentication, durable job ownership, and a queue. | Tightens fetch isolation and supports multiple users or machines. |

The approved reader fix now preserves actual tool URLs and checks successful page reads. A typed source-record contract and explicit evidence/quality status would further improve the current text-based interface.
