"""Collect bounded, approved public pages for reproducible research cases."""

import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from research.tools import _read_page, _search, allowed_source_domains

from .__main__ import CASES, read_jsonl, snapshot_hash, validate_cases

OFF_TOPIC = re.compile(
    r"clinical trials|SMT solver|prediction markets|tropical cyclones|visual token pruning|"
    r"android to openharmony|windows 365|semantic search at linkedin|math.*RL teach|"
    r"conditional memory via scalable lookup|python statement execution",
    re.IGNORECASE,
)


def collect_case(case, cache_dir, domains, *, min_sources=5, max_sources=8):
    queries = [case["topic"], f"{case['topic']} documentation",
               f"AI research agent {case['criteria']}", "research agent evidence citations tool use evaluation"]
    candidates = []
    seen = set()
    for query in queries:
        for record in json.loads(_search(query, domains)).get("sources", []):
            if OFF_TOPIC.search(str(record.get("title", ""))):
                continue
            parts = urlsplit(record["url"])
            if parts.hostname == "arxiv.org" and parts.path.startswith("/search"):
                continue
            canonical = re.sub(r"v\d+$", "", parts.path) if parts.hostname == "arxiv.org" else record["url"]
            if canonical not in seen:
                seen.add(canonical)
                candidates.append(record)
    sources = []
    cache_dir.mkdir(parents=True, exist_ok=True)
    for record in candidates:
        if len(sources) >= max_sources:
            break
        path = cache_dir / (hashlib.sha256(record["url"].encode("utf-8")).hexdigest() + ".json")
        if path.is_file():
            page = json.loads(path.read_text(encoding="utf-8"))
        else:
            try:
                page = _read_page(record["url"])
            except Exception as error:
                page = {"status": "failed", "error": f"{type(error).__name__}: {str(error)[:180]}"}
            if page.get("status") == "read":
                path.write_text(json.dumps(page, ensure_ascii=False) + "\n", encoding="utf-8")
        if page.get("status") == "read" and page.get("content"):
            sources.append({"id": f"source-{len(sources) + 1}", "url": record["url"],
                            "title": record.get("title"), "content": page["content"],
                            "retrieved_at": record.get("retrieved_at"), "read_at": page.get("read_at")})
    return {"case_id": case["id"], "status": "ready" if len(sources) >= min_sources else "insufficient_sources",
            "sources": sources, "sha256": snapshot_hash(sources)}


def main():
    parser = argparse.ArgumentParser(description="Collect 5-8 approved source pages per research case")
    parser.add_argument("--output", type=Path, default=Path("evals/snapshots"))
    parser.add_argument("--cache", type=Path, default=Path("evals/source_cache"))
    parser.add_argument("--limit", type=int)
    parser.add_argument("--case-id", help="Collect only one case ID")
    parser.add_argument("--only-incomplete", action="store_true", help="Reuse ready snapshot files")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    cases = validate_cases(read_jsonl(CASES))
    if args.case_id:
        cases = [case for case in cases if case["id"] == args.case_id]
        if not cases:
            parser.error("Unknown case ID")
    elif args.limit:
        cases = cases[:args.limit]
    domains = allowed_source_domains()
    args.output.mkdir(parents=True, exist_ok=True)
    incomplete = []
    unique_urls = set()
    for case in cases:
        existing = args.output / f"{case['id']}.json"
        if args.only_incomplete and existing.is_file():
            record = json.loads(existing.read_text(encoding="utf-8"))
            if record.get("status") == "ready" and record.get("sha256") == snapshot_hash(record.get("sources", [])):
                unique_urls.update(source["url"] for source in record["sources"])
                print(f"{case['id']}: reused ({len(record['sources'])} pages)", flush=True)
                continue
        try:
            snapshot = collect_case(case, args.cache, domains)
        except Exception as error:
            print(f"{case['id']}: failed: {type(error).__name__}: {str(error)[:180]}", flush=True)
            incomplete.append(case["id"])
            continue
        (args.output / f"{case['id']}.json").write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        unique_urls.update(source["url"] for source in snapshot["sources"])
        print(f"{case['id']}: {snapshot['status']} ({len(snapshot['sources'])} pages)", flush=True)
        if snapshot["status"] != "ready":
            incomplete.append(case["id"])
    print(json.dumps({"cases": len(cases), "unique_pages": len(unique_urls), "incomplete": incomplete}))
    if incomplete:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
