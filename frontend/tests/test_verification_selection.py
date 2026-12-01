"""Evidence selections resolve to server-owned text and fail closed on bad IDs."""

import json
import unittest
from unittest.mock import patch

from research.pipeline import _parse_indexed_verification, _verification_inputs, run_research_pipeline


class VerificationSelectionTests(unittest.TestCase):
    def setUp(self):
        self.report = 'Asyncio provides concurrency [source-1].'
        self.sources = [{"id": "source-1", "status": "read",
                         "content": 'The documentation says “asyncio provides concurrency through coroutines.”'}]
        self.claims, self.evidence = _verification_inputs(self.report, self.sources, 4)

    def parse(self, items):
        return _parse_indexed_verification(json.dumps({"claims": items}), self.report,
                                           self.sources, self.claims, self.evidence)

    def selection(self, status="supported", evidence_id=1):
        return {"claim_index": 1, "status": status,
                "evidence": [{"evidence_id": evidence_id, "stance": "supports"}]}

    def test_resolves_original_unicode_text_and_ignores_generated_quotes(self):
        item = self.selection()
        item["quote"] = 'Invented quotation'
        item["report_quote"] = 'A paraphrase absent from the report'
        item["evidence"][0]["quote"] = 'Another invented quotation'
        result = self.parse([item])
        self.assertEqual(result["counts"]["supported"], 1)
        self.assertEqual(result["claims"][0]["claim"], self.report)
        self.assertEqual(result["claims"][0]["evidence"][0]["quote"], self.sources[0]["content"])

    def test_unknown_evidence_reference_is_unavailable(self):
        result = self.parse([self.selection(evidence_id=999)])
        self.assertEqual(result["reason"], "invalid_selection")
        self.assertEqual(result["claims"], [])

    def test_missing_duplicate_and_unknown_claim_indices_are_rejected(self):
        for items in ([], [self.selection(), self.selection()], [{**self.selection(), "claim_index": 999}]):
            with self.subTest(items=items):
                self.assertEqual(self.parse(items)["status"], "unavailable")

    def test_evidence_from_an_uncited_source_is_rejected(self):
        self.sources.append({"id": "source-2", "status": "read", "content": 'A different source describes a different result.'})
        self.claims, self.evidence = _verification_inputs(self.report, self.sources, 4)
        wrong_id = next(item["evidence_id"] for item in self.evidence if item["source_id"] == 'source-2')
        self.assertEqual(self.parse([self.selection(evidence_id=wrong_id)])["status"], "unavailable")

    def test_uncited_report_passage_cannot_acquire_a_source(self):
        self.report = 'Asyncio provides concurrency.'
        self.claims, self.evidence = _verification_inputs(self.report, self.sources, 4)
        self.assertEqual(self.parse([self.selection()])["status"], "unavailable")
        result = self.parse([{"claim_index": 1, "status": "unsupported", "evidence": []}])
        self.assertEqual(result["counts"]["unsupported"], 1)

    def test_partial_support_does_not_upgrade_an_unsupported_assessment(self):
        result = self.parse([self.selection(status="unsupported")])
        self.assertEqual(result["counts"]["supported"], 0)
        self.assertEqual(result["counts"]["unsupported"], 1)

    def test_failed_sources_and_code_are_excluded(self):
        self.sources.append({"id": "source-2", "status": "failed", "content": 'A failed source has no usable evidence.'})
        claims, evidence = _verification_inputs('# Heading\n\n```python\nprint("fake claim")\n```\n\n' + self.report, self.sources, 4)
        self.assertEqual(len(claims), 1)
        self.assertEqual({item["source_id"] for item in evidence}, {'source-1'})

    def test_heading_without_a_blank_line_keeps_its_report_text(self):
        claims, _ = _verification_inputs('## Findings\n' + self.report, self.sources, 4)
        self.assertEqual([item["text"] for item in claims], [self.report])

    def test_zero_passages_cannot_be_marked_complete(self):
        result = _parse_indexed_verification('{"claims": []}', self.report, self.sources, [], self.evidence)
        self.assertEqual(result["status"], 'unavailable')

    def test_adjacent_headings_do_not_join_distinct_report_passages(self):
        second = 'A second factual assertion [source-1].'
        claims, _ = _verification_inputs(self.report + '\n## Next\n' + second, self.sources, 4)
        self.assertEqual([item["text"] for item in claims], [self.report, second])

    def test_pipeline_resolves_indexed_verifier_results_through_normal_entry(self):
        source = {**self.sources[0], "url": 'https://docs.python.org/3/library/asyncio.html', "title": 'Docs'}
        resumed = {"plan": {"subquestions": ['What does asyncio provide?'], "search_queries": ['asyncio']},
                   "sources": [source], "report": self.report}
        with patch('research.pipeline.verifier_chain') as verifier, \
             patch('research.pipeline.critic_chain') as critic:
            verifier.invoke.return_value = json.dumps({"claims": [self.selection()]})
            critic.invoke.return_value = 'Score: 8/10'
            result = run_research_pipeline('What does asyncio provide?', resume_state=resumed, quiet=True)
        self.assertEqual(result["verification"]["counts"]["supported"], 1)
        self.assertEqual(result["verification"]["scope"], 'selected_report_passages')
        model_input = verifier.invoke.call_args.args[0]
        self.assertEqual(json.loads(model_input["claims"])[0]["text"], self.report)
        self.assertEqual(json.loads(model_input["evidence"])[0]["source_id"], 'source-1')

    def test_conflicting_requires_two_cited_sources(self):
        self.report = 'Two sources disagree on concurrency [source-1] [source-2].'
        self.sources.append({"id": "source-2", "status": "read", "content": 'This source contradicts the stated concurrency claim.'})
        self.claims, self.evidence = _verification_inputs(self.report, self.sources, 4)
        selections = [{"evidence_id": item["evidence_id"], "stance": 'supports' if item["source_id"] == 'source-1' else 'contradicts'} for item in self.evidence]
        result = self.parse([{"claim_index": 1, "status": "conflicting", "evidence": selections}])
        self.assertEqual(result["counts"]["conflicting"], 1)


if __name__ == '__main__':
    unittest.main()
