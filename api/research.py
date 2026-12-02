"""Vercel streaming adapter for the existing research pipeline."""

import hmac
from http.server import BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import sys
from threading import Lock
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from contextlib import contextmanager
from frontend.bridge import LLM_SECRET_ENVS, _database_url, byok_env_from_headers, delete_run, health, list_runs, missing_keys, now, process_event, redact, save_run
from frontend.bridge_worker import run as run_pipeline

run_lock = Lock()


def authorized(provided):
    expected = os.getenv("RESEARCH_ACCESS_KEY", "")
    return bool(expected) and hmac.compare_digest(provided.encode(), expected.encode())


def cloud_health(provided=""):
    result = health()
    result.update(mode="cloud", authentication_required=not authorized(provided))
    if not os.getenv("RESEARCH_ACCESS_KEY"):
        result["status"] = "configuration_required"
        result["missing"].append("RESEARCH_ACCESS_KEY")
    return result


def initial_run(topic):
    stages = ("plan", "search", "reader", "writer", "verifier", "synthesis", "critic")
    return {"id": uuid4().hex, "topic": topic, "status": "running", "created_at": now(), "finished_at": None, "sources": [], "pages_read": [], "report": "", "feedback": "", "verification": {"status": "pending", "summary": "Evidence check pending", "counts": {"supported": 0, "conflicting": 0, "unsupported": 0}, "claims": []}, "score": None, "word_count": 0, "error": None, "steps": {stage: {"status": "waiting"} for stage in stages}}


@contextmanager
def temporary_env(overrides):
    if not overrides:
        yield
        return
    previous = {key: os.environ.get(key) for key in overrides}
    try:
        for key, value in overrides.items():
            os.environ[key] = value
        yield
    finally:
        for key, old in previous.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old


def stream_run(topic, send, runner=None, env_overrides=None, persist=True):
    runner = runner or run_pipeline
    research = initial_run(topic)
    extra_secrets = list((env_overrides or {}).values())
    send(research)

    def consume(event):
        if event["type"] == "error":
            research["trace"] = research.get("trace") or {}
            research["trace"]["failure"] = {
                "type": event.get("error_type", "PipelineError"),
                "stage": next((name for name, step in research["steps"].items() if step["status"] == "running"), None),
            }
            research.update(status="failed", error=redact(event["message"], extra_secrets=extra_secrets))
        else:
            process_event(research, event)
        send(research)

    try:
        with temporary_env(env_overrides):
            runner(topic, consume)
        if research["status"] not in ("complete", "failed"):
            research.update(status="failed", error="The pipeline stopped before returning a result. Please retry.")
    except (BrokenPipeError, ConnectionResetError):
        raise
    except Exception as error:
        research.update(status="failed", error=redact(str(error), extra_secrets=extra_secrets))
    finally:
        if research["status"] == "failed":
            for step in research["steps"].values():
                if step["status"] == "running":
                    step.update(status="failed", finished_at=now())
        research["finished_at"] = now()
    if persist and _database_url():
        research["trace"] = research.get("trace") or {}
        research["trace"]["persistence"] = {"backend": "postgresql", "status": "saved"}
        try:
            save_run(research)
        except Exception as error:
            research["trace"]["persistence"] = {
                "backend": "postgresql", "status": "unavailable", "error_type": type(error).__name__,
            }
    send(research)


class handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def json_response(self, status, data):
        payload = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        query = parse_qs(urlsplit(self.path).query)
        if "health" in query or urlsplit(self.path).path.endswith("/health"):
            self.json_response(200, cloud_health(self.headers.get("X-Research-Key", "")))
        elif _database_url():
            if not authorized(self.headers.get("X-Research-Key", "")):
                self.json_response(401, {"detail": "Enter your deployment access code to list saved runs."})
                return
            try:
                runs = list_runs()
            except Exception:
                self.json_response(503, {"detail": "Saved history is temporarily unavailable. Check database connectivity and quota. Browser history remains available."})
                return
            self.json_response(200, runs)
        else:
            self.json_response(200, [])

    def do_POST(self):
        byok_env = byok_env_from_headers(self.headers)
        owner_access = authorized(self.headers.get("X-Research-Key", ""))
        complete_byok = bool(
            (byok_env.get("LLM_API_KEY") or byok_env.get("NVIDIA_API_KEY"))
            and (byok_env.get("TAVILY_API_KEY") or byok_env.get("FIRECRAWL_API_KEY"))
        )
        if not owner_access and not complete_byok:
            self.json_response(401, {"detail": "Add your model API key and a Tavily or Firecrawl key in API Keys (BYOK) to start research."})
            return
        if not owner_access:
            # Public BYOK must never fall back to deployment-owned services.
            isolated = {name: "" for name in (*LLM_SECRET_ENVS, "TAVILY_API_KEY", "FIRECRAWL_API_KEY", "DATABASE_URL", "PINECONE_API_KEY", "PINECONE_INDEX", "LLM_MODEL", "LLM_BASE_URL")}
            isolated["LLM_PROVIDER"] = "nvidia"
            byok_env = {**isolated, **byok_env}
        missing_cloud = missing_keys(byok_env)
        if missing_cloud:
            self.json_response(503, {"detail": "Configure these environment variables or provide BYOK keys: " + ", ".join(missing_cloud)})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                raise ValueError()
            topic = json.loads(self.rfile.read(length)).get("topic", "").strip()
            if not 3 <= len(topic) <= 1000:
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            self.json_response(422, {"detail": "Enter a topic between 3 and 1,000 characters."})
            return
        if not run_lock.acquire(blocking=False):
            self.json_response(409, {"detail": "Research is already running in this instance. Please try again shortly."})
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-store, no-transform")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()

            def send(research):
                self.wfile.write((json.dumps(research, ensure_ascii=True) + "\n").encode("utf-8"))
                self.wfile.flush()

            stream_run(topic, send, env_overrides=byok_env, persist=owner_access)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            run_lock.release()

    def do_DELETE(self):
        if not authorized(self.headers.get("X-Research-Key", "")):
            self.json_response(401, {"detail": "Enter your deployment access code to delete runs."})
            return
        run_id = urlsplit(self.path).path.removeprefix("/api/research/").strip()
        if not run_id:
            run_id = parse_qs(urlsplit(self.path).query).get("id", [""])[0].strip()
        if not run_id:
            self.json_response(404, {"detail": "Research run not found"})
            return
        if _database_url():
            try:
                deleted = delete_run(run_id)
            except Exception:
                self.json_response(503, {"detail": "Saved history is temporarily unavailable. The run was not deleted. Check database connectivity and quota."})
                return
            if not deleted:
                self.json_response(404, {"detail": "Research run not found"})
                return
        self.json_response(200, {"deleted": True, "id": run_id})
