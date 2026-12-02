<div align="center">
  <img src="frontend/public/favicon.svg" alt="ResearchGPT compass logo" width="104" height="104" />
  <h1>ResearchGPT</h1>
  <p><strong>Evidence-driven research with multi-agent search, source reading, and claim verification.</strong></p>
  <p>A React workspace backed by a bounded Python research pipeline.</p>
</div>

[Quick start](#quick-start) · [Architecture](#architecture) · [Evidence verification](#evidence-verification) · [Configuration](#configuration) · [Deployment](#deployment) · [Tests and evaluation](#tests-and-evaluation)

## Overview

ResearchGPT takes a technical question through planning, web search, page reading, report writing, evidence checking, revision, and critique. The workspace brings reports, citations, retrieved sources, evidence findings, and execution details into one place.

The implementation has **two tool-using agents and five model chains**, organized into **seven sequential stages**. The agents search and read. The chains plan, write, verify, revise, and critique. Each run produces structured state that the local bridge persists or the cloud adapter streams to the browser.

Research is scoped to an approved domain list. The default subject is AI agent systems. Adjust the subject and source configuration for another research area.

## Features

| Feature | Behavior |
| --- | --- |
| Research composer | Enter a question, choose a starter prompt, and configure a provider or custom model. |
| Research history | Reopen reports, start a new brief, and delete completed or failed runs. |
| Stage visibility | Expand the workflow to inspect stage status, durations, subquestions, and tool activity. |
| Cited reports | Open numbered inline citations to reveal the matching source. |
| Source inspection | Inspect domains, titles, excerpts, read results, and original links in a desktop side rail or folding mobile section. |
| Evidence review | Inspect supported, conflicting, and unsupported claims with validated quotes when available. |
| Report actions | Copy a report, research the question again, or export the report, evidence findings, and critic feedback as Markdown. |
| Execution details | Inspect agent timing, tool inputs and outputs, available token usage, and critic scores. |
| Bring your own keys | Configure model and search credentials for the current browser tab. |
| Storage integrations | Use SQLite locally, PostgreSQL through psycopg when configured, and optional Pinecone indexing. |
| Two runtime paths | Run a local bridge with polling or deploy a Vercel function that streams run snapshots. |

## Quick start

The project targets **Python 3.12**, as specified in `.python-version`. The frontend uses **Bun**, with version `1.4.2` declared in `frontend/package.json`. These commands use Windows PowerShell and [uv](https://docs.astral.sh/uv/) for Python environment management.

### 1. Install Python dependencies

Run from the repository root.

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
```

Reuse an existing compatible `.venv` by running only the install command. On macOS or Linux, use `.venv/bin/python` for the Python executable. The frontend launcher detects the platform-specific environment path.

### 2. Configure model and search credentials

Create `.env` in the repository root with your own credentials. This minimal configuration uses the NVIDIA model preset and Tavily search.

```dotenv
LLM_PROVIDER=nvidia
NVIDIA_API_KEY=your_nvidia_api_key
TAVILY_API_KEY=your_tavily_api_key
```

The NVIDIA preset in the code uses `nvidia/nemotron-3.5-lightning-30b-a3b` through `https://integrate.api.nvidia.com/v1`. Environment variables and the browser's API Keys dialog can override provider and model selection.

Treat credentials as private. This README uses placeholders in all setup examples.

### 3. Start the application

```powershell
cd frontend
bun install
bun run dev
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173).

The launcher starts Vite on port **5173** and the Python bridge on port **8000**. Vite forwards `/api` requests to the bridge. Press **Ctrl+C** in the launcher's terminal to stop both services.

The launcher expects the repository's `.venv` and installed frontend dependencies.

### 4. Explore a research brief

1. Enter a topic between 3 and 1,000 characters.
2. Select **Start research**.
3. Expand the workflow to follow planning, search, reading, and review.
4. Read the **Report**, **Evidence**, **Review**, and **Sources** tabs.
5. Open citations and original source pages to inspect the evidence.
6. Copy or export the result.

For example, ask “How should a research agent handle conflicting credible sources and outdated documentation?”

**Ctrl+K** focuses the composer. **Enter** submits the question and **Shift+Enter** adds a line. An active local research job prevents another submission through the bridge.

## Architecture

### System architecture

```mermaid
flowchart TB
    UI["React research workspace"]
    UI -->|"Local JSON requests and polling"| VITE["Vite proxy"]
    VITE --> BRIDGE["Python HTTP bridge"]
    BRIDGE -->|"Worker subprocess"| WORKER["Pipeline worker adapter"]
    BRIDGE <-->|"Run state and checkpoints"| SQL[("SQLite or PostgreSQL")]

    UI -->|"Cloud request with BYOK headers"| CLOUD["Vercel Python function"]
    CLOUD -->|"In-request execution"| WORKER
    CLOUD -->|"NDJSON run snapshots"| UI
    CLOUD -->|"Completed run, when configured"| PG[("PostgreSQL")]
    UI <-->|"Cloud history and partial snapshots"| BROWSER[("Browser localStorage")]

    WORKER --> PIPELINE["Research pipeline"]
    PIPELINE --> MODELS["Configured OpenAI-compatible model endpoint"]
    PIPELINE --> SEARCH["Tavily or Firecrawl search"]
    PIPELINE --> PAGES["Approved public source pages"]
    PIPELINE -.->|"Optional evidence indexing"| VECTOR[("Pinecone")]
```

| Layer | Responsibility | Main files |
| --- | --- | --- |
| Workspace | Composer, history, model settings, evidence panels, citations, and responsive layout | `frontend/src/App.jsx`, `frontend/src/components/` |
| Client state | Requests, local polling, cloud stream decoding, credential headers, and browser history | `frontend/src/useResearch.js` |
| Local service | Validation, worker execution, saved runs, process management, and recovery scheduling | `frontend/bridge.py` |
| Worker adapter | Converts pipeline stage messages, checkpoints, results, and failures into events | `frontend/bridge_worker.py` |
| Cloud service | Access-code checks, streamed snapshots, environment overrides, and optional PostgreSQL persistence | `api/research.py` |
| Orchestration | Stage order, budgets, source replay, evidence validation, revision, and usage tracing | `research/pipeline.py` |
| Model layer | Provider presets, tool-using agents, prompts, and model chains | `research/agents.py` |
| Tool layer | Bounded search, public-URL checks, robots policy, scraping, extraction, and read limits | `research/tools.py` |
| Vector integration | Source chunking, optional Pinecone indexing, and an evidence-query helper | `research/vector_store.py` |
| Evaluation | Frozen-source replay, baseline comparison, judge scoring, and optional human ratings | `evals/` |

Local runs execute in a worker subprocess. Cloud runs execute inside the HTTP request through the same worker adapter. The cloud stream carries complete run snapshots at stage and checkpoint boundaries. The report arrives as pipeline output.

The Python bridge creates the `runs` table and stores serialized payloads directly. The Prisma schema describes the PostgreSQL table mapping. Python persistence uses psycopg.

Pinecone indexes successfully read source chunks when configured. `query_evidence()` exposes retrieval over indexed chunks. The main report pipeline builds its model context from the current run's source records.

### Research workflow

```mermaid
flowchart LR
    TOPIC["Question"] --> PLAN["Plan"]
    PLAN --> SEARCH["Search"]
    SEARCH --> READ["Read pages"]
    READ --> WRITE["Write report"]
    WRITE --> VERIFY["Verify claims"]
    VERIFY --> DECIDE{"Flagged claims and revision budget?"}
    DECIDE -->|"Yes, at most two revisions"| REVISE["Synthesize revision"]
    REVISE --> VERIFY
    DECIDE -->|"Finish review"| CRITIC["Critique"]
    CRITIC --> RESULT["Report, evidence, sources, trace"]
```

| Stage | Implementation | Output |
| --- | --- | --- |
| Plan | Model chain with typed validation and a fallback plan | Up to four subquestions and two search queries |
| Search | Agent using bounded `web_search` | Structured source records with stable IDs |
| Read | Agent using `scrape_url`, with bounded fallback reads | Excerpts, read status, errors, and reader output |
| Write | Model chain using the plan and source context | Markdown report with `[source-N]` citations |
| Verify | Model chain followed by quote and citation checks | Claim statuses, accepted evidence quotes, and counts |
| Synthesize | Model chain revising flagged claims, followed by verification | At most two evidence-driven revisions |
| Critique | Model chain reviewing the final report | Feedback and a requested score out of 10 |

A run stores `plan`, `sources`, `search_results`, `scraped_content`, `report`, `verification`, `feedback`, `trace`, and stage/timestamp metadata. A run can finish with claims requiring review.

## Evidence verification

The backend selects report passages and assigns numeric indices to source excerpts. The verifier returns an assessment and evidence indices for each selected passage. The backend resolves the original report and source text before performing provenance checks.

- A claim needs a report passage that matches after whitespace and case normalization.
- Citations must occur in that passage and resolve to a successfully read source.
- Evidence quotes must match text in the cited source after normalization.
- Accepted supporting evidence produces **supported**.
- Accepted supporting and contradictory evidence from different sources produces **conflicting**.
- A checked claim without accepted supporting evidence produces **unsupported**.
- An unusable response, failed request, missing read sources, or absence of matching claims produces **unavailable**.

The backend selects at most **eight report passages**, prioritizing cited findings, with a **6,000-token verifier output budget**. An unavailable result receives one additional attempt using at most **four passages**. Evidence selections must use existing indices from sources cited in the target passage. Unknown, duplicate, missing, or uncited selections remain unavailable. Quotes are resolved from server-owned excerpts. The model supplies the entailment assessment. Earlier quote-based responses still pass through strict text validation for compatibility.

These checks cover the selected claims. The model still judges whether a matching quote supports the claim, and source excerpts can omit relevant context. Inspect the source pages and evidence findings when accuracy matters. The critic score is a model review signal.

### Research boundaries

| Boundary | Current limit or behavior |
| --- | --- |
| Search calls | At most two queries per live run |
| Search results | At most five results per query |
| Read budget | At most eight approved pages |
| Source scope | Configured public host allowlist, including subdomains |
| Reader URLs | Exact URLs approved from search results |
| Page response | Up to 1,000,000 bytes |
| Extracted page text | Up to 6,000 characters per page |
| Model source context | Up to the first 3,000 characters of each source record |
| Fetching | Public-address checks, robots checks, timeouts, and bounded same-host redirects |
| Model budget | `RESEARCH_MAX_TOTAL_TOKENS`, default 100,000, checked between model operations |
| Revision budget | At most two synthesis cycles |

The default source hosts are `docs.langchain.com`, `platform.openai.com`, `microsoft.github.io`, `docs.crewai.com`, `arxiv.org`, `docs.python.org`, `learn.microsoft.com`, `docs.anthropic.com`, and `docs.llamaindex.ai`.

## Configuration

### Models and search

| Variable | Purpose |
| --- | --- |
| `LLM_PROVIDER` | Provider preset, such as `nvidia`, `openai`, `gemini`, `openrouter`, `groq`, or `custom` |
| `LLM_API_KEY` | Generic model key, with precedence over preset-specific keys |
| `LLM_MODEL` | Model override |
| `LLM_BASE_URL` | OpenAI-compatible endpoint override |
| `NVIDIA_API_KEY` | NVIDIA preset credential |
| `OPENAI_API_KEY` | OpenAI preset credential |
| `ANTHROPIC_API_KEY` | Credential recognized by the Anthropic preset |
| `GEMINI_API_KEY` | Google Gemini preset credential |
| `OPENROUTER_API_KEY` | OpenRouter preset credential |
| `GROQ_API_KEY` | Groq preset credential |
| `TAVILY_API_KEY` | Search through Tavily |
| `FIRECRAWL_API_KEY` | Optional scraping service and search provider when Tavily is absent |
| `RESEARCH_ALLOWED_DOMAINS` | Comma-separated source hosts overriding the default allowlist |
| `RESEARCH_SUBJECT_DOMAIN` | Planning subject, default `AI agent systems` |
| `RESEARCH_MAX_TOTAL_TOKENS` | Per-run model token budget |

All model clients currently use `ChatOpenAI`. The selected endpoint must support its OpenAI-compatible request format. Native provider protocols, including Anthropic's Messages API, require an adapter or compatible gateway.

For a custom endpoint, use an explicit provider, model, key, and base URL.

```dotenv
LLM_PROVIDER=custom
LLM_MODEL=your_model_name
LLM_API_KEY=your_model_api_key
LLM_BASE_URL=https://your-model-gateway.example/v1
TAVILY_API_KEY=your_tavily_api_key
```

### Storage and hosting

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL URL. The local bridge falls back to `frontend/.data/research.sqlite3` when absent. |
| `RESEARCH_ACCESS_KEY` | Optional owner API credential for deployment-owned services and shared saved history; public BYOK does not require it |
| `BRIDGE_HOST` | Local bridge bind address, default `127.0.0.1` |
| `BRIDGE_PORT` | Bridge port, default `8000` |
| `PINECONE_API_KEY` | Optional Pinecone credential |
| `PINECONE_INDEX` | Optional index name, normalized to lowercase |
| `PINECONE_CLOUD` | Index creation cloud, default `aws` |
| `PINECONE_REGION` | Index creation region, default `us-east-1` |
| `PINECONE_EMBED_MODEL` | Integrated embedding model, default `llama-text-embed-v2` |

Pinecone indexing can create the configured index when it does not already exist. Indexing failures are recorded as zero indexed chunks and the report pipeline continues.

Changing the bridge port also requires updating the proxy targets in `frontend/vite.config.js`.

### Browser credentials

The **API Keys (BYOK)** dialog accepts a provider, optional model name, model API key, search key, and optional custom endpoint. The app retains these values in the tab's `sessionStorage` and sends them to the backend in request headers. They are forwarded to the configured services for the requested run.

Public BYOK users can start research with their model key and a Tavily or Firecrawl key, without a deployment unlock form. These runs use browser-local history; deployment-owned model/search credentials, PostgreSQL persistence, and Pinecone indexing are disabled for unauthenticated BYOK requests. Owner API requests can still use `X-Research-Key` for deployment-owned services and shared saved history. Cloud history and reports use `localStorage`. Provider credentials are excluded from stored run payloads by the normal request path.

## Local and cloud behavior

| Behavior | Local bridge | Vercel function |
| --- | --- | --- |
| Research request | `202` JSON response, then polling | `200` NDJSON stream |
| Execution | Worker subprocess | Pipeline adapter runs during the HTTP request |
| History | Up to 100 runs returned from SQLite or PostgreSQL | UI retains up to 30 browser-local runs. The API can persist completed runs to PostgreSQL. |
| Progress | Selected run polled every 1.5 seconds | Streamed run snapshots |
| Connection refresh | Every 5 seconds | Health refresh uses cloud mode metadata |
| Access control | Local loopback service | Shared `RESEARCH_ACCESS_KEY` checked by the function |
| Concurrency | One bridge worker and an active-run guard | One run per function instance lock |
| Closing the page | Local worker can continue | Keep the page open to receive the result |
| Recovery | Checkpoint scheduling for interrupted runs with read sources | Partial browser runs are marked failed after reload |

The local worker loads checkpoints from the configured SQLite or PostgreSQL store and preserves source IDs during replay. The cloud UI reads browser-local history even when the API saves completed runs to PostgreSQL. Cloud snapshots expose persistence failures in `trace.persistence`.

Cloud execution is bounded by the configured **300-second function duration** and a **295-second client timeout**.

## API

### Local endpoints

| Method | Endpoint | Result |
| --- | --- | --- |
| `GET` | `/api/health` | Configuration presence, database mode, vector-store mode, and BYOK support |
| `POST` | `/api/research` | Validate a topic and queue a run |
| `GET` | `/api/research` | List saved runs |
| `GET` | `/api/research/{id}` | Read a saved run |
| `DELETE` | `/api/research/{id}` | Delete a completed or failed run |

A create request uses the following body.

```json
{
  "topic": "How should research agents handle conflicting sources?"
}
```

The local API responds with `422` for invalid topics, `409` for an existing active run or deletion of an active run, and `503` for missing configuration.

### Cloud endpoints

The cloud adapter exposes `/api/research`. The `/api/health` rewrite points to its health handler. Cloud research requests accept complete BYOK credentials without `X-Research-Key`. Requests using deployment-owned services, listing shared PostgreSQL history, or deleting stored runs require the owner credential in `X-Research-Key`.

Cloud `POST` returns `application/x-ndjson`. Each line is a JSON run snapshot. Cloud `GET` can list PostgreSQL runs when a database is configured and the request is authorized. Cloud deletion also accepts an `id` query parameter. The frontend maintains browser-local history for display.

Optional BYOK headers are `X-Llm-Provider`, `X-Llm-Model`, `X-Llm-Base-Url`, `X-Llm-Key`, `X-Tavily-Key`, and `X-Firecrawl-Key`.

## Deployment

### Frontend build and preview

```powershell
cd frontend
bun run build
bun run preview
```

The output is `frontend/dist/`. For a local interactive preview, run the bridge in a separate terminal so the preview's `/api` proxy can reach port 8000.

### Vercel

`vercel.json` installs and builds the frontend, serves `frontend/dist/`, and deploys `api/research.py`.

Set model and search credentials and `RESEARCH_ACCESS_KEY` in the Vercel project environment. Add `DATABASE_URL` and Pinecone settings if you want those integrations. Deploy from the repository root using your linked Vercel project.

```powershell
bunx vercel deploy
```

Check the preview deployment's health and complete a research run before publishing to production. The [deployment guide](docs/DEPLOYMENT.md) contains additional Vercel setup details.

### Docker backend

The Dockerfile packages the Python bridge. Serve the frontend separately.

```powershell
docker build -t researchgpt-api .
docker run -d -i --name researchgpt-api --env-file .env -p 127.0.0.1:8000:8000 --mount source=researchgpt-data,target=/app/frontend/.data researchgpt-api
```

The `-i` option keeps stdin open for the bridge's parent-process shutdown listener. The named volume retains SQLite data. To connect the frontend development server to this container, run `bun run dev:ui` in `frontend/`.

## Commands

| Command | Directory | Purpose |
| --- | --- | --- |
| `bun install` | `frontend/` | Install frontend dependencies |
| `bun run dev` | `frontend/` | Start Vite and the bridge |
| `bun run dev:ui` | `frontend/` | Start Vite with a separately managed bridge |
| `bun run build` | `frontend/` | Build frontend assets |
| `bun run preview` | `frontend/` | Serve the built frontend with the local API proxy |
| `bun run db:push` | `frontend/` | Apply the Prisma PostgreSQL schema |
| `.\.venv\Scripts\python.exe -B frontend/bridge.py` | Repository root | Run the bridge in an interactive terminal |
| `.\.venv\Scripts\python.exe -B -m research.pipeline` | Repository root | Run research from the terminal |
| `.\.venv\Scripts\python.exe -B -m unittest discover -s frontend/tests -v` | Repository root | Run implementation tests |
| `.\.venv\Scripts\python.exe -B -m unittest discover -s evals -t . -q` | Repository root | Run evaluation implementation tests |

The bridge's default binding is loopback. Its local endpoints are intended for access from the same computer.

## Tests and evaluation

### Implementation checks

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s frontend/tests -v
.\.venv\Scripts\python.exe -B -m unittest discover -s evals -t . -q
```

Tests exercise source boundaries, reader failures, prompt-injection handling, claim validation, malformed verifier JSON, retry behavior, checkpoint replay, cloud streaming, storage, and credential handling. Mocked provider behavior covers execution contracts. Research quality needs evaluation against actual evidence.

### Research quality evaluation

The evaluation set contains **24 briefs**, split into **12 development** and **12 holdout** cases. The tooling compares the staged agent with a one-shot baseline using the same frozen source pages.

```powershell
.\.venv\Scripts\python.exe -B -m evals.collect_sources
.\.venv\Scripts\python.exe -B -m evals.curate_sources
.\.venv\Scripts\python.exe -B -m evals.run_suite --mode one-shot --output evals/results/baseline-runs.json
.\.venv\Scripts\python.exe -B -m evals.run_suite --mode agent --output evals/results/agent-runs.json
.\.venv\Scripts\python.exe -B -m evals --runs evals/results/baseline-runs.json --snapshots evals/snapshots --output evals/results/baseline.json
.\.venv\Scripts\python.exe -B -m evals --runs evals/results/agent-runs.json --snapshots evals/snapshots --baseline evals/results/baseline.json --output evals/results/current.json
```

These commands fetch pages or invoke configured providers. Judge dimensions include correctness, groundedness, citation quality, completeness, and uncertainty, with abstention when evidence is insufficient.

Frozen-source replay skips live search and reading. Live tool-call metrics should come from actual research runs. Cost figures require recorded usage and applicable model prices. See the [evaluation guide](evals/README.md) for snapshots, human ratings, and scoring.

## Repository map

```text
multi-agent-system/
|-- research/
|   |-- agents.py                 Providers, agents, and model chains
|   |-- tools.py                  Search and bounded source reading
|   |-- pipeline.py               Orchestration and verification
|   |-- vector_store.py           Optional Pinecone integration
|   |-- uiarc-ai/                 Public UI design references
|-- frontend/
|   |-- src/
|   |   |-- App.jsx               Workspace and report views
|   |   |-- useResearch.js        Polling and cloud stream state
|   |   |-- components/           Branding, workflow, sources, and timing
|   |   |-- styles.css            Base styles
|   |   |-- workspace.css         Responsive workspace layout
|   |-- public/                   Compass logo and favicon SVGs
|   |-- bridge.py                 Local HTTP API and persistence
|   |-- bridge_worker.py          Pipeline event adapter
|   |-- dev.js                    Frontend and bridge launcher
|   |-- vite.config.js            Development and preview proxy
|   |-- tests/                    Implementation tests
|   |-- .data/                    Local SQLite history
|-- api/research.py               Vercel streaming API
|-- prisma/schema.prisma          PostgreSQL table mapping
|-- evals/                        Briefs, replay, and judge
|-- docs/                         Architecture and deployment guides
|-- requirements.txt              Python dependencies
|-- .python-version               Python 3.12
|-- Dockerfile                    Python backend image
|-- vercel.json                   Build and function configuration
|-- README.md
```

## Troubleshooting

| Symptom | Check |
| --- | --- |
| UI cannot reach the service | Start `bun run dev` and confirm ports 5173 and 8000 are available. A Vite-only server needs a separate bridge. |
| Launcher cannot find Python | Create the root `.venv` and install `requirements.txt`. |
| Configuration required | Supply a model credential and Tavily or Firecrawl credentials. Restart the backend after changing its environment. |
| Private workspace stays locked | Configure `RESEARCH_ACCESS_KEY` on the deployment and enter that code in the browser. |
| No source pages were read | Inspect source errors and the approved domain list. A successful read is required before writing starts. |
| Claims remain unverified | Inspect the summary. Invalid JSON, provider errors, or unmatched report passages can leave verification unavailable after retry. |
| Claims are unsupported | Inspect report passages and source pages. Exact supporting quotes may be absent from the retrieved excerpts. |
| Run says Needs review | Check unsupported/conflicting claims, verification availability, sources, and the critic score. |
| Cloud run stops near five minutes | The client and function have execution limits. Retry with a narrower topic. Partial snapshots remain in browser history. |
| History differs between browsers | Cloud UI history is stored in each browser's local storage. |
| PostgreSQL checkpoint resume fails | Check database connectivity and account quotas. The worker uses the same configured database as the bridge. |
| Pinecone records zero chunks | Check credentials, index settings, and service availability. Report generation can continue after indexing fails. |
| Model provider rejects requests | Verify the model and the endpoint's OpenAI-compatible protocol support. |

## Implementation limits

- The source allowlist and excerpt limits shape report coverage. Context beyond the retained excerpts may be missing.
- Public pages can block extraction. JavaScript-heavy pages may require Firecrawl. The basic HTML reader does not extract arbitrary binary documents.
- Quote matching checks provenance. Model judgments about entailment, contradictions, and completeness still need review.
- Stage completion describes execution. A completed report can contain unsupported claims or an unavailable evidence check.
- Local authentication and user accounts are outside the current bridge implementation. Cloud access uses one shared deployment code.
- Cloud execution and locks are scoped to function instances. Durable distributed job scheduling needs additional infrastructure.
- URL validation checks DNS and public addresses before fetching. Connection-time address pinning remains a consideration for deployments exposed to hostile DNS.
- The repository currently has no root license file. Add a license before distributing the project under specific reuse terms.

Further implementation details are available in the [architecture guide](docs/ARCHITECTURE.md), [frontend guide](frontend/README.md), and [evaluation guide](evals/README.md).
