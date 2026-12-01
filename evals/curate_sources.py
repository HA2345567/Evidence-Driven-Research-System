"""Curate a 40-80 page corpus while keeping five relevant sources per case."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from .__main__ import CASES, load_snapshot, read_jsonl, snapshot_hash, validate_cases
from .collect_sources import OFF_TOPIC

SHARED = {
    "https://arxiv.org/html/2605.06635v1": (2, 5, 7, 10, 11, 12, 17, 20, 21, 22),
    "https://arxiv.org/html/2601.08012v1": (3, 8, 9, 19, 22),
    "https://microsoft.github.io/Microsoft-AI-Decision-Framework/docs/implementation-patterns.html": (4, 6, 13, 16, 21, 23),
    "https://arxiv.org/html/2601.07711v1": (1, 14, 23),
    "https://arxiv.org/html/2601.07264v1": (8, 12, 20, 24),
}
STOP = {"the", "and", "for", "from", "with", "into", "when", "what", "how", "should", "can", "does", "its", "agent", "agents", "research", "source", "sources", "evidence", "technical", "report"}


def words(text):
    return {word for word in re.findall(r"[a-z]{4,}", str(text).lower()) if word not in STOP}


def relevance(case, source):
    return len(words(case["topic"] + " " + case["criteria"]) & words(source.get("title", "")))


def canonical_url(url):
    return re.sub(r"v\d+$", "", url) if "arxiv.org/" in url else url


def curate(directory, manifest):
    cases = validate_cases(read_jsonl(CASES))
    snapshots = {case["id"]: load_snapshot(directory, case["id"]) for case in cases}
    by_url = {source["url"]: source for snapshot in snapshots.values() for source in snapshot["sources"]
              if not OFF_TOPIC.search(str(source.get("title", "")))}
    if any(url not in by_url for url in SHARED):
        raise ValueError("A shared source is missing from collected snapshots")
    candidates = {}
    for case in cases:
        case_id = case["id"]
        sources = {source["url"]: source for source in snapshots[case_id]["sources"]
                   if source["url"] in by_url}
        case_number = int(case_id.split("-")[-1])
        for url, case_numbers in SHARED.items():
            if case_number in case_numbers:
                sources.setdefault(url, by_url[url])
        deduplicated = {}
        for url, source in sorted(sources.items(), key=lambda entry: (entry[0] not in SHARED, -relevance(case, entry[1]), entry[0])):
            deduplicated.setdefault(canonical_url(url), source)
        candidates[case_id] = {source["url"]: source for source in deduplicated.values()}
        if len(candidates[case_id]) < 5:
            raise ValueError(f"Fewer than five distinct documents for {case_id}")
    frequency = Counter(url for sources in candidates.values() for url in sources)
    active = set(frequency)
    ordering = sorted(active, key=lambda url: (frequency[url],
                                                sum(relevance(case, candidates[case["id"]][url])
                                                    for case in cases if url in candidates[case["id"]]), url))
    for url in ordering:
        if all(len(set(sources) & (active - {url})) >= 5 for sources in candidates.values()):
            active.remove(url)
    if not 40 <= len(active) <= 80:
        raise ValueError(f"Curated corpus has {len(active)} pages, outside the 40-80 target")
    curated = {}
    for case in cases:
        available = [source for url, source in candidates[case["id"]].items() if url in active]
        available.sort(key=lambda source: (-relevance(case, source), -frequency[source["url"]], source["url"]))
        selected = []
        for index, source in enumerate(available[:8], 1):
            selected.append({**source, "id": f"source-{index}"})
        if len(selected) < 5:
            raise ValueError(f"Fewer than five curated sources for {case['id']}")
        curated[case["id"]] = {"case_id": case["id"], "status": "ready", "sources": selected,
                               "sha256": snapshot_hash(selected)}
    for case_id, record in curated.items():
        (directory / f"{case_id}.json").write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    manifest.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for url in sorted(active):
        source = by_url[url]
        lines.append(json.dumps({"url": url, "title": source.get("title"), "read_at": source.get("read_at"),
                                 "content_sha256": hashlib.sha256(source["content"].encode("utf-8")).hexdigest()}, ensure_ascii=False))
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"cases": len(curated), "unique_pages": len(active),
            "pages_per_case": {case_id: len(record["sources"]) for case_id, record in curated.items()}}


def main():
    parser = argparse.ArgumentParser(description="Curate the collected source corpus to 40-80 pages")
    parser.add_argument("--snapshots", type=Path, default=Path("evals/snapshots"))
    parser.add_argument("--manifest", type=Path, default=Path("evals/source_manifest.jsonl"))
    args = parser.parse_args()
    print(json.dumps(curate(args.snapshots, args.manifest), indent=2))


if __name__ == "__main__":
    main()
