"""Judge saved research runs: python -m evals --runs <sqlite-or-json>."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import statistics

from .judge import DIMENSIONS, MODEL, BASE_URL, judge_run, make_client

CASES = Path(__file__).with_name("cases.jsonl")
DEFAULT_RUNS = Path(__file__).resolve().parent.parent / "frontend" / ".data" / "research.sqlite3"


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_runs(path):
    if path.suffix.lower() in (".sqlite3", ".db"):
        with sqlite3.connect(path) as db:
            return [json.loads(row[0]) for row in db.execute("SELECT payload FROM runs")]
    value = json.loads(path.read_text(encoding="utf-8"))
    return value if isinstance(value, list) else value.get("runs", [value])


def validate_cases(cases):
    ids, topics = set(), set()
    for case in cases:
        if not isinstance(case, dict) or any(not isinstance(case.get(key), str) or not case[key].strip()
                                              for key in ("id", "topic", "criteria")):
            raise ValueError("Each case needs an ID, topic, and criteria")
        if case.get("split") not in ("development", "holdout"):
            raise ValueError(f"Invalid split for {case['id']}")
        topic = case["topic"].strip().casefold()
        if case["id"] in ids or topic in topics:
            raise ValueError(f"Duplicate case ID or topic: {case['id']}")
        ids.add(case["id"])
        topics.add(topic)
    return cases


def latest_runs(runs):
    latest = {}
    for run in runs:
        topic = str(run.get("topic") or "").strip().casefold()
        if topic and (topic not in latest or str(run.get("created_at") or "") > str(latest[topic].get("created_at") or "")):
            latest[topic] = run
    return latest


def snapshot_sources(run):
    return [{"id": source.get("id"), "url": source.get("url"), "title": source.get("title"),
             "content": source.get("content")}
            for source in (run.get("sources") or []) if source.get("status") == "read" and source.get("content")]


def snapshot_hash(sources):
    return hashlib.sha256(json.dumps(sources, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def freeze_snapshots(cases, latest, directory):
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for case in cases:
        run = latest.get(case["topic"].strip().casefold())
        if not run:
            continue
        sources = snapshot_sources(run)
        if not sources:
            continue
        record = {"case_id": case["id"], "sources": sources, "sha256": snapshot_hash(sources)}
        (directory / f"{case['id']}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written.append(case["id"])
    return written


def load_snapshot(directory, case_id):
    path = directory / f"{case_id}.json"
    if not path.is_file():
        raise ValueError(f"Missing source snapshot: {path}")
    record = json.loads(path.read_text(encoding="utf-8"))
    if record.get("case_id") != case_id or not isinstance(record.get("sources"), list):
        raise ValueError(f"Invalid source snapshot: {path}")
    if record.get("sha256") != snapshot_hash(record["sources"]):
        raise ValueError(f"Source snapshot hash mismatch: {path}")
    return record


def _fraction(numerator, denominator):
    return round(numerator / denominator, 4) if denominator else None


def validate_human_ratings(records, case_ids):
    by_key = {}
    for record in records:
        if not isinstance(record, dict) or record.get("case_id") not in case_ids or not isinstance(record.get("run_id"), str):
            raise ValueError("Human rating needs a known case ID and run ID")
        if not record["run_id"].strip() or not isinstance(record.get("reviewer"), str) or not record["reviewer"].strip():
            raise ValueError("Human rating needs a run ID and reviewer")
        for field in ("completeness", "correctness"):
            if type(record.get(field)) is not int or record[field] not in (0, 1, 2):
                raise ValueError(f"Human {field} must be 0, 1, or 2")
        key = (record["case_id"], record["run_id"])
        if key in by_key:
            raise ValueError(f"Duplicate human rating: {key}")
        by_key[key] = record
    return by_key


def score_run(case, run, *, sources=None, input_price=None, output_price=None):
    item = {"id": case["id"], "split": case["split"], "run_id": run.get("id") if run else None,
            "input_snapshot_sha256": run.get("input_snapshot_sha256") if run else None,
            "status": run.get("status") if run else "missing", "task_complete": False,
            "supported_claim_fraction": None, "citation_precision": None,
            "tool_calls": None, "invalid_tool_calls": None, "cost_per_report_usd": None,
            "tool_measurement": "missing",
            "snapshot_sha256": snapshot_hash(sources) if sources else None,
            "judge": {"status": "not_run"}, "human_rating": None}
    if not run:
        return item
    read_sources = sources if sources is not None else snapshot_sources(run)
    item["snapshot_sha256"] = snapshot_hash(read_sources) if read_sources else None
    item["task_complete"] = run.get("status") == "complete" and bool(run.get("report")) and bool(read_sources)
    verification = run.get("verification") or {}
    claims = verification.get("claims") or []
    if verification.get("status") == "complete" and claims:
        item["supported_claim_fraction"] = _fraction(sum(c.get("status") == "supported" for c in claims), len(claims))
        citations = [(claim, source_id) for claim in claims for source_id in (claim.get("citations") or [])]
        backed = sum(any(e.get("source_id") == source_id and e.get("stance") == "supports" for e in (claim.get("evidence") or []))
                     for claim, source_id in citations)
        item["citation_precision"] = _fraction(backed, len(citations))
    trace = run.get("trace") or {}
    for key in ("tool_calls", "invalid_tool_calls"):
        value = trace.get(key)
        item[key] = value if type(value) is int and value >= 0 else None
    if run.get("mode") == "agent" and run.get("input_snapshot_sha256"):
        item["tool_calls"] = None
        item["invalid_tool_calls"] = None
        item["tool_measurement"] = "source_tools_bypassed_for_replay"
    elif item["tool_calls"] is not None:
        item["tool_measurement"] = "observed"
    cost = trace.get("cost_usd", run.get("cost_usd"))
    item["cost_per_report_usd"] = cost if type(cost) in (float, int) and cost >= 0 else None
    prompt_tokens, completion_tokens = trace.get("prompt_tokens"), trace.get("completion_tokens")
    if (item["cost_per_report_usd"] is None and input_price is not None and output_price is not None
            and type(prompt_tokens) is int and type(completion_tokens) is int and prompt_tokens + completion_tokens > 0):
        item["cost_per_report_usd"] = round((prompt_tokens * input_price + completion_tokens * output_price) / 1_000_000, 6)
    return item


def summarize(items):
    scored = [item for item in items if item["status"] != "missing"]
    values = lambda key: [item[key] for item in items if item[key] is not None]
    measured_calls = [item for item in items if item["tool_calls"] is not None and item["invalid_tool_calls"] is not None]
    summary = {"cases": len(items), "runs_present": len(scored),
               "task_completion_rate": _fraction(sum(item["task_complete"] for item in items), len(items)),
               "supported_claim_fraction": statistics.mean(values("supported_claim_fraction")) if values("supported_claim_fraction") else None,
               "citation_precision": statistics.mean(values("citation_precision")) if values("citation_precision") else None,
               "median_tool_calls": statistics.median(values("tool_calls")) if values("tool_calls") else None,
               "invalid_tool_call_rate": _fraction(sum(item["invalid_tool_calls"] for item in measured_calls),
                                                    sum(item["tool_calls"] for item in measured_calls)),
               "median_cost_per_report_usd": statistics.median(values("cost_per_report_usd")) if values("cost_per_report_usd") else None,
               "judge_completed": sum(item["judge"]["status"] == "judged" for item in items),
               "human_reviewed": sum(item["human_rating"] is not None for item in items),
               "judge_verifier_disagreements": sum(
                   item["judge"]["status"] == "judged" and item["supported_claim_fraction"] is not None
                   and item["supported_claim_fraction"] < 0.8
                   and item["judge"]["verdict"]["scores"]["groundedness"] == 2 for item in items),
               }
    for dimension in ("completeness", "correctness"):
        human_scores = [item["human_rating"][dimension] for item in items if item["human_rating"] is not None]
        summary[f"human_{dimension}_mean_0_to_2"] = round(statistics.mean(human_scores), 3) if human_scores else None
        paired = [(item["human_rating"][dimension], item["judge"]["verdict"]["scores"][dimension])
                  for item in items if item["human_rating"] is not None and item["judge"]["status"] == "judged"
                  and item["judge"]["verdict"]["scores"][dimension] is not None]
        summary[f"judge_human_{dimension}_mean_absolute_gap"] = round(statistics.mean(abs(human - judged) for human, judged in paired), 3) if paired else None
    for dimension in DIMENSIONS:
        scores = [item["judge"]["verdict"]["scores"][dimension] for item in items if item["judge"]["status"] == "judged"
                  and item["judge"]["verdict"]["scores"][dimension] is not None]
        summary[f"judge_{dimension}_mean_0_to_2"] = round(statistics.mean(scores), 3) if scores else None
    return summary


def compare(current, baseline):
    if current["cases_sha256"] != baseline.get("cases_sha256"):
        raise ValueError("Baseline uses a different case set")
    old = {item["id"]: item for item in baseline["items"]}
    comparisons, incomparable = [], []
    for item in current["items"]:
        prior = old.get(item["id"])
        if not prior or item["judge"]["status"] != "judged" or prior.get("judge", {}).get("status") != "judged":
            continue
        if (not item["snapshot_sha256"] or item["snapshot_sha256"] != prior.get("snapshot_sha256")
                or item.get("input_snapshot_sha256") != item["snapshot_sha256"]
                or prior.get("input_snapshot_sha256") != prior.get("snapshot_sha256")):
            incomparable.append(item["id"])
            continue
        changes = {}
        for dimension in DIMENSIONS:
            before = prior["judge"]["verdict"]["scores"][dimension]
            after = item["judge"]["verdict"]["scores"][dimension]
            changes[dimension] = after - before if before is not None and after is not None else None
        metric_changes = {}
        for metric in ("task_complete", "supported_claim_fraction", "citation_precision", "tool_calls",
                       "invalid_tool_calls", "cost_per_report_usd"):
            before, after = prior.get(metric), item.get(metric)
            metric_changes[metric] = round(float(after) - float(before), 6) if before is not None and after is not None else None
        comparisons.append({"id": item["id"], "baseline_run_id": prior.get("run_id"),
                            "current_run_id": item["run_id"], "score_deltas": changes,
                            "metric_deltas": metric_changes})
    return {"comparable_cases": len(comparisons), "snapshot_mismatches": incomparable, "items": comparisons}


def evaluate(cases, runs, *, client=None, model=MODEL, snapshots=None, baseline=None,
             input_price=None, output_price=None, human_ratings=None, workers=1):
    cases = validate_cases(cases)
    ratings = validate_human_ratings(human_ratings or [], {case["id"] for case in cases})
    latest = latest_runs(runs)
    def evaluate_case(case):
        run = latest.get(case["topic"].strip().casefold())
        frozen = load_snapshot(snapshots, case["id"]) if snapshots and run else None
        if frozen and run.get("input_snapshot_sha256") and run["input_snapshot_sha256"] != frozen["sha256"]:
            raise ValueError(f"Run {run.get('id')} used a different source snapshot for {case['id']}")
        sources = frozen["sources"] if frozen else None
        item = score_run(case, run, sources=sources, input_price=input_price, output_price=output_price)
        if run:
            item["human_rating"] = ratings.get((case["id"], run.get("id")))
        if run and item["task_complete"]:
            if client is None:
                raise ValueError("Judge client is required for completed runs")
            judge_input_run = dict(run, sources=[dict(source, status="read") for source in sources]) if sources is not None else run
            try:
                item["judge"] = judge_run(case, judge_input_run, client=client, model=model)
            except Exception as error:
                item["judge"] = {"status": "error", "reason": f"{type(error).__name__}: {error}"}
        return item
    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            items = list(pool.map(evaluate_case, cases))
    else:
        items = [evaluate_case(case) for case in cases]
    result = {"evaluated_at": datetime.now(timezone.utc).isoformat(),
              "cases_sha256": hashlib.sha256(CASES.read_bytes()).hexdigest(), "judge_model": model,
              "overall": summarize(items),
              "by_split": {split: summarize([item for item in items if item["split"] == split]) for split in ("development", "holdout")},
              "items": items,
              "measurement_notes": ["LLM judge scores are estimates; human adjudication is needed for factual correctness.",
                                    "Citation precision counts validated claim-to-source links when verification data exists; it does not prove entailment.",
                                    "Agent cost is null unless a run records cost_usd or token usage and explicit pricing.",
                                    "Replay runs bypass search/read tools, so their tool-call metrics are unmeasured; use live saved runs for tool-call rates."]}
    if baseline is not None:
        result["comparison"] = compare(result, baseline)
    return result


def main():
    parser = argparse.ArgumentParser(description="Evaluate saved research reports with an independent LLM judge")
    parser.add_argument("--runs", type=Path, default=DEFAULT_RUNS)
    parser.add_argument("--output", type=Path, default=Path("evals/results/latest.json"))
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--base-url", default=BASE_URL)
    parser.add_argument("--api-key-env", default="NVIDIA_API_KEY", help="Environment variable for the judge provider key")
    parser.add_argument("--split", choices=("all", "development", "holdout"), default="all")
    parser.add_argument("--limit", type=int, help="Maximum cases to judge")
    parser.add_argument("--workers", type=int, default=1, help="Concurrent judge calls, from 1 to 4")
    parser.add_argument("--freeze-sources", type=Path, help="Write source snapshots from saved runs")
    parser.add_argument("--snapshots", type=Path, help="Use these frozen sources as judge evidence")
    parser.add_argument("--baseline", type=Path, help="Compare judge scores only with identical source snapshots")
    parser.add_argument("--human-ratings", type=Path, help="Human 0-2 completeness and correctness ratings in JSONL")
    parser.add_argument("--input-price-per-million", type=float, help="Agent input token price in USD per million")
    parser.add_argument("--output-price-per-million", type=float, help="Agent output token price in USD per million")
    args = parser.parse_args()
    if not args.runs.is_file():
        parser.error(f"Run data not found: {args.runs}")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    if not 1 <= args.workers <= 4:
        parser.error("--workers must be from 1 to 4")
    if (args.input_price_per_million is None) != (args.output_price_per_million is None):
        parser.error("Provide both input and output token prices")
    if any(value is not None and value < 0 for value in (args.input_price_per_million, args.output_price_per_million)):
        parser.error("Token prices must be nonnegative")
    try:
        cases = validate_cases(read_jsonl(CASES))
        selected = [case for case in cases if args.split == "all" or case["split"] == args.split]
        if args.limit:
            selected = selected[:args.limit]
        runs = load_runs(args.runs)
        latest = latest_runs(runs)
        if args.freeze_sources:
            written = freeze_snapshots(selected, latest, args.freeze_sources)
            print(f"Wrote {len(written)} source snapshots to {args.freeze_sources}")
        baseline = json.loads(args.baseline.read_text(encoding="utf-8")) if args.baseline else None
        human_ratings = read_jsonl(args.human_ratings) if args.human_ratings else []
        has_complete = any((run := latest.get(case["topic"].strip().casefold())) and run.get("status") == "complete"
                           and run.get("report") and (snapshot_sources(run) or args.snapshots) for case in selected)
        client = make_client(base_url=args.base_url, api_key_env=args.api_key_env) if has_complete else None
        result = evaluate(selected, runs, client=client, model=args.model, snapshots=args.snapshots, baseline=baseline,
                          input_price=args.input_price_per_million, output_price=args.output_price_per_million,
                          human_ratings=human_ratings, workers=args.workers)
    except (OSError, ValueError, json.JSONDecodeError, sqlite3.Error) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"overall": result["overall"], "by_split": result["by_split"],
                      "comparison": result.get("comparison"), "output": str(args.output)}, indent=2))
    if any(item["judge"]["status"] == "error" for item in result["items"]):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
