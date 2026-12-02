"""Unit tests for PostgreSQL persistence and Pinecone vector store integration."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from frontend import bridge
from research import agents, tools, vector_store


class DatabaseAndVectorStoreTests(unittest.TestCase):
    def test_bridge_uses_sqlite_when_database_url_unset(self):
        with patch.dict(os.environ, {"DATABASE_URL": ""}):
            self.assertEqual(bridge._database_url(), "")
            self.assertEqual(bridge.health()["database"], "sqlite")

    def test_bridge_uses_postgresql_when_database_url_set(self):
        fake_conn = MagicMock()
        fake_conn.execute.return_value.fetchall.return_value = [('{"id": "r1"}',)]
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://user:pass@localhost/db"}), \
             patch.object(bridge, "psycopg") as mock_psycopg:
            mock_psycopg.connect.return_value = fake_conn
            runs = bridge.list_runs()
            self.assertEqual(runs, [{"id": "r1"}])
            self.assertEqual(bridge.health()["database"], "postgresql")
            mock_psycopg.connect.assert_called_once()
            fake_conn.close.assert_called_once()

    def test_redact_hides_database_and_pinecone_secrets(self):
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgresql://secret-user:secret-pass@host/db",
            "PINECONE_API_KEY": "pcsk_secret_key",
        }):
            cleaned = bridge.redact("Error connecting postgresql://secret-user:secret-pass@host/db with pcsk_secret_key")
            self.assertNotIn("secret-pass", cleaned)
            self.assertNotIn("pcsk_secret_key", cleaned)

    def test_vector_store_chunks_upserts_and_queries(self):
        fake_index = MagicMock()
        def keyword_only_upsert(*, namespace, records):
            self.assertEqual(namespace, vector_store.DEFAULT_NAMESPACE)
            self.assertTrue(records)
        fake_index.upsert_records.side_effect = keyword_only_upsert
        fake_index.search.return_value = {
            "result": {
                "hits": [{
                    "_id": "abc",
                    "_score": 0.91,
                    "fields": {"url": "https://docs.python.org/3/", "title": "Python Docs", "chunk_text": "Asyncio guide"},
                }]
            }
        }
        with patch.dict(os.environ, {"PINECONE_API_KEY": "pcsk_test", "PINECONE_INDEX": "Evidence-Driven-Research-Agent"}), \
             patch.object(vector_store, "ensure_index", return_value=fake_index):
            self.assertEqual(vector_store.index_name(), "evidence-driven-research-agent")
            count = vector_store.upsert_sources([
                {"id": "source-1", "url": "https://docs.python.org/3/", "title": "Python Docs", "status": "read", "content": "Asyncio guide " * 20},
                {"id": "source-2", "url": "https://docs.python.org/fail", "status": "failed", "content": ""},
            ])
            self.assertGreaterEqual(count, 1)
            fake_index.upsert_records.assert_called_once()
            hits = vector_store.query_evidence("asyncio")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["url"], "https://docs.python.org/3/")

    def test_byok_headers_missing_keys_and_redaction(self):
        headers = {"X-Llm-Provider": "openai", "X-Llm-Model": "gpt-4o", "X-Llm-Key": "sk-user-key", "X-Firecrawl-Key": "fc-user-key"}
        overrides = bridge.byok_env_from_headers(headers)
        self.assertEqual(overrides, {"LLM_PROVIDER": "openai", "LLM_MODEL": "gpt-4o", "LLM_API_KEY": "sk-user-key", "FIRECRAWL_API_KEY": "fc-user-key"})
        with patch.dict(os.environ, {"LLM_API_KEY": "", "NVIDIA_API_KEY": "", "OPENAI_API_KEY": "", "ANTHROPIC_API_KEY": "", "GEMINI_API_KEY": "", "OPENROUTER_API_KEY": "", "GROQ_API_KEY": "", "TAVILY_API_KEY": "", "FIRECRAWL_API_KEY": ""}):
            self.assertEqual(bridge.missing_keys(), ["LLM_API_KEY", "TAVILY_API_KEY"])
            self.assertEqual(bridge.missing_keys(overrides), [])
        cleaned = bridge.redact("Failed with sk-user-key and fc-user-key", extra_secrets=list(overrides.values()))
        self.assertNotIn("sk-user-key", cleaned)
        self.assertNotIn("fc-user-key", cleaned)

    def test_multi_provider_llm_resolution(self):
        cfg_claude = agents.resolve_llm_config({"LLM_PROVIDER": "anthropic", "LLM_API_KEY": "sk-ant-123"})
        self.assertEqual(cfg_claude["base_url"], "https://api.anthropic.com/v1")
        self.assertEqual(cfg_claude["model"], "claude-3-5-sonnet-latest")
        cfg_openai = agents.resolve_llm_config({"OPENAI_API_KEY": "sk-openai-123"})
        self.assertEqual(cfg_openai["provider"], "openai")
        self.assertEqual(cfg_openai["model"], "gpt-4o-mini")
        cfg_custom = agents.resolve_llm_config({"LLM_PROVIDER": "custom", "LLM_BASE_URL": "http://localhost:11434/v1", "LLM_MODEL": "qwen2.5", "LLM_API_KEY": "ollama"})
        self.assertEqual(cfg_custom["base_url"], "http://localhost:11434/v1")
        self.assertEqual(cfg_custom["model"], "qwen2.5")

    def test_firecrawl_scrape_and_search_fallback(self):
        fake_scrape_resp = MagicMock()
        fake_scrape_resp.json.return_value = {"data": {"markdown": "# Docs\nFirecrawl content"}}
        fake_search_resp = MagicMock()
        fake_search_resp.json.return_value = {"data": [{"url": "https://docs.python.org/3/", "title": "Python", "description": "Docs"}]}
        with patch.dict(os.environ, {"TAVILY_API_KEY": "", "FIRECRAWL_API_KEY": "fc-test"}), \
             patch.object(tools, "_public_http_url", return_value=True), \
             patch.object(tools, "_robots_allowed", return_value=True), \
             patch.object(tools.requests, "post", side_effect=[fake_search_resp, fake_scrape_resp]):
            search_out = tools._search("python asyncio", ("docs.python.org",))
            self.assertIn("https://docs.python.org/3/", search_out)
            page = tools._read_page("https://docs.python.org/3/")
            self.assertEqual(page["status"], "read")
            self.assertIn("Firecrawl content", page["content"])

    def test_delete_run_removes_from_sqlite(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmpdir, \
             patch.dict(os.environ, {"DATABASE_URL": ""}), \
             patch.object(bridge, "DATABASE", Path(tmpdir) / "test.sqlite3"):
            bridge.save_run({"id": "del-1", "created_at": "2026-12-01T00:00:00Z", "status": "complete", "topic": "Delete me"})
            self.assertIsNotNone(bridge.read_run("del-1"))
            self.assertTrue(bridge.delete_run("del-1"))
            self.assertIsNone(bridge.read_run("del-1"))
            self.assertFalse(bridge.delete_run("del-1"))


if __name__ == "__main__":
    unittest.main()
