import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace

from .__main__ import CASES, compare, evaluate, freeze_snapshots, latest_runs, load_snapshot, read_jsonl, score_run, validate_cases, validate_human_ratings
from .judge import DIMENSIONS, judge_run, validate_verdict


CASE = {"id": "test-01", "split": "development", "topic": "How does an agent cite evidence?", "criteria": "Explain citations."}


def sample_run():
    return {"id": "run-1", "topic": CASE["topic"], "status": "complete", "created_at": "2026-12-01T00:00:00Z",
            "report": "Citations link claims to pages [source-1].",
            "sources": [{"id": "source-1", "url": "https://example.org/docs", "title": "Docs", "status": "read",
                         "content": "Citations link claims to pages."}],
            "verification": {"status": "complete", "claims": [{"status": "supported", "citations": ["source-1"],
                              "evidence": [{"source_id": "source-1", "stance": "supports"}]}]},
            "trace": {"tool_calls": 4, "invalid_tool_calls": 1, "cost_usd": 0.03}}


class FakeClient:
    def __init__(self, verdict):
        self.verdict = verdict
        self.calls = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(self.verdict)))],
                               usage=SimpleNamespace(prompt_tokens=100, completion_tokens=50))


def verdict(score=2):
    return {"scores": {key: score for key in DIMENSIONS},
            "rationale": {key: "The supplied excerpt supports the report." for key in DIMENSIONS}, "flags": []}


class JudgeTests(unittest.TestCase):
    def test_cases_are_project_relevant_and_unique(self):
        cases = validate_cases(read_jsonl(CASES))
        self.assertEqual(len(cases), 24)
        self.assertEqual(sum(case["split"] == "holdout" for case in cases), 12)
        self.assertEqual({case["split"] for case in cases}, {"development", "holdout"})

    def test_judge_receives_untrusted_material_as_user_data_and_scores_all_dimensions(self):
        client = FakeClient(verdict())
        result = judge_run(CASE, sample_run(), client=client)
        self.assertEqual(result["status"], "judged")
        self.assertEqual(result["usage"]["prompt_tokens"], 100)
        self.assertEqual(client.calls[0]["messages"][0]["role"], "system")
        payload = json.loads(client.calls[0]["messages"][1]["content"])
        self.assertEqual(payload["sources"][0]["id"], "source-1")
        self.assertEqual(result["verdict"]["scores"]["correctness"], 2)

    def test_malformed_verdict_is_rejected(self):
        bad = verdict()
        bad["scores"]["correctness"] = 7
        with self.assertRaisesRegex(ValueError, "Invalid judge score"):
            validate_verdict(bad)

    def test_metrics_and_missing_cases(self):
        run = sample_run()
        scored = score_run(CASE, run)
        self.assertTrue(scored["task_complete"])
        self.assertEqual(scored["supported_claim_fraction"], 1)
        self.assertEqual(scored["citation_precision"], 1)
        self.assertEqual(scored["cost_per_report_usd"], 0.03)
        client = FakeClient(verdict())
        result = evaluate([CASE, {"id": "test-02", "split": "holdout", "topic": "Missing", "criteria": "Answer."}], [run], client=client)
        self.assertEqual(result["overall"]["task_completion_rate"], 0.5)
        self.assertEqual(result["overall"]["invalid_tool_call_rate"], 0.25)
        self.assertEqual(result["overall"]["median_tool_calls"], 4)
        self.assertEqual(len(client.calls), 1)

    def test_token_pricing_and_human_rubric(self):
        run = sample_run()
        run["trace"].pop("cost_usd")
        run["trace"].update(prompt_tokens=1000, completion_tokens=500)
        self.assertEqual(score_run(CASE, run, input_price=1, output_price=2)["cost_per_report_usd"], 0.002)
        rating = {"case_id": CASE["id"], "run_id": run["id"], "reviewer": "A",
                  "completeness": 2, "correctness": 1, "notes": "Partly supported"}
        result = evaluate([CASE], [run], client=FakeClient(verdict()), human_ratings=[rating])
        self.assertEqual(result["overall"]["human_correctness_mean_0_to_2"], 1)
        self.assertEqual(result["overall"]["human_reviewed"], 1)
        self.assertEqual(result["overall"]["judge_human_correctness_mean_absolute_gap"], 1)
        with self.assertRaisesRegex(ValueError, "Duplicate human rating"):
            validate_human_ratings([rating, rating], {CASE["id"]})

    def test_snapshots_are_verified_and_comparison_requires_same_hash(self):
        run = sample_run()
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            self.assertEqual(freeze_snapshots([CASE], latest_runs([run]), path), ["test-01"])
            snapshot = load_snapshot(path, "test-01")
            self.assertEqual(len(snapshot["sources"]), 1)
            run["input_snapshot_sha256"] = snapshot["sha256"]
            client = FakeClient(verdict())
            baseline = evaluate([CASE], [run], client=client, snapshots=path)
            current = evaluate([CASE], [dict(run, id="run-2")], client=client, snapshots=path)
            self.assertEqual(compare(current, baseline)["comparable_cases"], 1)
            current["items"][0]["snapshot_sha256"] = "different"
            self.assertEqual(compare(current, baseline)["snapshot_mismatches"], ["test-01"])
            (path / "test-01.json").write_text(json.dumps(dict(snapshot, sources=[])), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                load_snapshot(path, "test-01")


if __name__ == "__main__":
    unittest.main()
