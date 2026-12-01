# LLM-as-judge evaluation

This folder evaluates saved Fieldnote research reports. [cases.jsonl](cases.jsonl) has 12 development and 12 holdout questions about evidence-driven research agents. Each case has explicit answer criteria. The judge reads the report and fetched source excerpts, then returns a 0–2 rubric score with a rationale for **correctness, groundedness, citation quality, completeness, and uncertainty**. It must abstain with `null` when the excerpts cannot establish a score. The judge is independent of the writer prompt, though the default model is currently the same provider; use `--model` to select a separate compatible model.

Collect approved public pages, run the agent and a one-shot baseline on identical frozen inputs, then judge both:

```powershell
.\.venv\Scripts\python.exe -B -m evals.collect_sources
.\.venv\Scripts\python.exe -B -m evals.curate_sources
.\.venv\Scripts\python.exe -B -m evals.run_suite --mode one-shot --output evals/results/baseline-runs.json
.\.venv\Scripts\python.exe -B -m evals.run_suite --mode agent --output evals/results/agent-runs.json
.\.venv\Scripts\python.exe -B -m evals --runs evals/results/baseline-runs.json --snapshots evals/snapshots --output evals/results/baseline.json
.\.venv\Scripts\python.exe -B -m evals --runs evals/results/agent-runs.json --snapshots evals/snapshots --baseline evals/results/baseline.json --output evals/results/current.json
```

You can also run the case topics through the app first, then evaluate saved runs:

```powershell
.\.venv\Scripts\python.exe -B -m evals --runs frontend/.data/research.sqlite3 --output evals/results/latest.json
```

The default judge uses `NVIDIA_API_KEY` from `.env` and the NVIDIA OpenAI-compatible API. Use `--model`, `--base-url`, and `--api-key-env` to select a separate compatible judge model and key. A model call is made for each completed matching run with a report and fetched source excerpts. `--limit 1` can check one case first. A JSON file containing a run, a list of runs, or `{ "runs": [...] }` also works with `--runs`. Model calls can incur charges; the command prints a compact summary and saves per-case rationales in the output JSON.

## What the report measures

| Measure | Source |
| --- | --- |
| Completeness and correctness | LLM judge 0–2 rubric with rationale; optional human ratings use the same rubric. |
| Supported-claim fraction | Share of verifier claims marked supported, when verification data exists. |
| Citation precision | Share of verifier claim citations linked to supporting evidence; this is a structural proxy. |
| Task completion | Completed saved run with a report and fetched source. Missing cases count as incomplete. |
| Invalid tool calls | Saved `trace.invalid_tool_calls / trace.tool_calls`, when recorded. |
| Median tool calls | Median over saved runs with tool-call traces. |
| Cost per report | Saved `trace.cost_usd` or `cost_usd`, or captured input/output token counts with prices supplied by you; otherwise `null`. Judge token usage is saved separately. |

The report separates development and holdout results. A metric stays `null` when the input needed to measure it is absent. Do not treat a judge score as a verified human rating. For agent cost, pass both `--input-price-per-million` and `--output-price-per-million` with the price for your actual model. New runs capture token counts when the provider exposes them; older runs may lack them.

Frozen-source agent runs skip search and read tools, so their tool-call and invalid-call metrics are intentionally unmeasured. Use the app's live saved runs to measure those. Agent model cost during replay excludes search and fetch service charges.

## Human rubric

The judge applies a 0–2 rubric for completeness and correctness. For a human check, use the same scale: `0` = materially wrong or missing, `1` = partly correct or incomplete, `2` = complete and correct within the supplied evidence. A reviewer should inspect the saved report and source excerpts and record a short explanation. Copy [human_ratings.template.jsonl](human_ratings.template.jsonl), replace the example ID with a real case/run pair, and pass `--human-ratings evals/human_ratings.jsonl`. Ratings are tied to a run ID so a later run cannot inherit an old review.

## Comparable source evidence

Freeze fetched pages from saved runs:

```powershell
.\.venv\Scripts\python.exe -B -m evals --freeze-sources evals/snapshots
```

To judge two agent versions against the **same source excerpts**, pass the same snapshot directory to both runs:

```powershell
.\.venv\Scripts\python.exe -B -m evals --runs old-runs.json --snapshots evals/snapshots --output evals/results/baseline.json
.\.venv\Scripts\python.exe -B -m evals --runs new-runs.json --snapshots evals/snapshots --baseline evals/results/baseline.json --output evals/results/current.json
```

Snapshot files include content hashes and are checked before judging. `evals.run_suite` replays these pages into the agent without live search or fetching; the one-shot baseline receives the same pages. The comparison refuses to pair judge scores when hashes differ. Snapshot collection marks briefs with fewer than five fetched pages as incomplete.

`evals.curate_sources` writes [source_manifest.jsonl](source_manifest.jsonl) with URLs, read times, and excerpt hashes. It keeps five or six selected pages per brief and checks that the shared corpus contains 40–80 unique pages. The full excerpts remain in the local ignored `evals/snapshots/` directory; copy that directory with the run reports when sharing a benchmark.

Run implementation tests with `.\.venv\Scripts\python.exe -B -m unittest discover -s evals -t . -q`.
