"""Check structured source and evidence contracts without provider calls."""

import json
from types import SimpleNamespace
import unittest

from research.pipeline import _parse_verification, _search_records, _tool_page_records
from research.tools import build_bounded_scrape_tool, _public_http_url

URL = "https://docs.python.org/3/library/asyncio.html"


class ResearchContractTests(unittest.TestCase):
    def test_search_sources_are_structured_and_deduplicated(self):
        message = SimpleNamespace(name="web_search", content=json.dumps({"sources": [
            {"title": "Asyncio", "url": URL, "snippet": "Python docs"},
            {"title": "Duplicate", "url": URL},
        ]}))
        records = _search_records([message])
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["id"], "source-1")
        self.assertEqual(records[0]["url"], URL)

    def test_tool_reads_require_a_matching_call_and_approved_url(self):
        messages = [
            SimpleNamespace(tool_calls=[{"id": "read-1", "name": "scrape_url", "args": {"url": URL}}]),
            SimpleNamespace(name="scrape_url", tool_call_id="read-1", content=json.dumps({"status": "read", "content": "Actual source text"})),
        ]
        self.assertEqual(_tool_page_records(messages, {URL: {"id": "source-1"}})[URL]["content"], "Actual source text")
        self.assertEqual(_tool_page_records(messages, {}), {})

    def test_reader_tool_rejects_unapproved_and_private_urls(self):
        tool = build_bounded_scrape_tool([URL])
        result = json.loads(tool.invoke({"url": "http://127.0.0.1/private"}))
        self.assertEqual(result["status"], "failed")
        self.assertFalse(_public_http_url("http://127.0.0.1/private"))

    def test_verifier_accepts_only_cited_exact_source_quotes(self):
        report = "Asyncio supports concurrency [source-1]."
        sources = [{"id": "source-1", "status": "read", "content": "Asyncio supports concurrency through coroutines."}]
        claim = {"claim": "Asyncio supports concurrency", "report_quote": report, "citations": ["source-1"], "status": "supported", "evidence": [{"source_id": "source-1", "stance": "supports", "quote": "Asyncio supports concurrency"}]}
        accepted = _parse_verification(json.dumps({"claims": [claim]}), report, sources)
        self.assertEqual(accepted["counts"]["supported"], 1)
        claim["evidence"][0]["quote"] = "A quote absent from the page"
        rejected = _parse_verification(json.dumps({"claims": [claim]}), report, sources)
        self.assertEqual(rejected["counts"]["unsupported"], 1)


if __name__ == "__main__":
    unittest.main()
