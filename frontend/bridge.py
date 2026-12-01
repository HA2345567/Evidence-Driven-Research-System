"""Frontend-only HTTP bridge to the project's unchanged Python pipeline.

Uses the standard library plus python-dotenv, already required by the project.
"""

import ast
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import sys
import tempfile
from threading import Lock, Thread
from urllib.parse import urlsplit
from uuid import uuid4

from dotenv import load_dotenv

try:
    import psycopg
except ImportError:
    psycopg = None

FRONTEND = Path(__file__).resolve().parent
ROOT = FRONTEND.parent
DATABASE = FRONTEND / ".data" / "research.sqlite3"
STAGES = ("plan", "search", "reader", "writer", "verifier", "synthesis", "critic")
load_dotenv(ROOT / ".env")
executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="research-bridge")
run_lock = Lock()
active_process = None


def now():
    return datetime.now(timezone.utc).isoformat()


def _database_url():
    url = os.getenv("DATABASE_URL", "").strip()
    return url if url.startswith(("postgres://", "postgresql://")) else ""


@contextmanager
def connection():
    url = _database_url()
    if url:
        if psycopg is None:
            raise RuntimeError("psycopg is required when DATABASE_URL is configured")
        db = psycopg.connect(url, connect_timeout=15)
        try:
            with db.transaction():
                db.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
            yield db, "postgresql"
        finally:
            db.close()
        return

    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATABASE, timeout=15)
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL)")
            yield db, "sqlite"
    finally:
        db.close()


def save_run(run):
    with connection() as (db, kind):
        if kind == "postgresql":
            with db.transaction():
                db.execute(
                    "INSERT INTO runs (id, created_at, payload) VALUES (%s, %s, %s) "
                    "ON CONFLICT (id) DO UPDATE SET created_at = EXCLUDED.created_at, payload = EXCLUDED.payload",
                    (run["id"], run["created_at"], json.dumps(run)),
                )
        else:
            db.execute("INSERT OR REPLACE INTO runs VALUES (?, ?, ?)", (run["id"], run["created_at"], json.dumps(run)))


def read_run(run_id):
    with connection() as (db, kind):
        query = "SELECT payload FROM runs WHERE id = %s" if kind == "postgresql" else "SELECT payload FROM runs WHERE id = ?"
        row = db.execute(query, (run_id,)).fetchone()
    return json.loads(row[0]) if row else None


def list_runs():
    with connection() as (db, kind):
        rows = db.execute("SELECT payload FROM runs ORDER BY created_at DESC LIMIT 100").fetchall()
    return [json.loads(row[0]) for row in rows]


def delete_run(run_id):
    with connection() as (db, kind):
        query = "DELETE FROM runs WHERE id = %s" if kind == "postgresql" else "DELETE FROM runs WHERE id = ?"
        if kind == "postgresql":
            with db.transaction():
                cur = db.execute(query, (run_id,))
                return cur.rowcount > 0
        cur = db.execute(query, (run_id,))
        return cur.rowcount > 0


def model_name():
    try:
        from research.agents import resolve_llm_config
        return resolve_llm_config().get("model") or "Configured in agents.py"
    except Exception:
        return "Configured in agents.py"


LLM_SECRET_ENVS = (
    "LLM_API_KEY",
    "NVIDIA_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "OPENROUTER_API_KEY",
    "GROQ_API_KEY",
)


def byok_env_from_headers(headers):
    mapping = (
        ("X-Llm-Provider", "LLM_PROVIDER"),
        ("X-Llm-Model", "LLM_MODEL"),
        ("X-Llm-Base-Url", "LLM_BASE_URL"),
        ("X-Llm-Key", "LLM_API_KEY"),
        ("X-Nvidia-Key", "NVIDIA_API_KEY"),
        ("X-Tavily-Key", "TAVILY_API_KEY"),
        ("X-Firecrawl-Key", "FIRECRAWL_API_KEY"),
    )
    overrides = {}
    for header, env_name in mapping:
        value = (headers.get(header) or "").strip() if headers else ""
        if value:
            overrides[env_name] = value
    return overrides


def missing_keys(env_overrides=None):
    env = {**os.environ, **(env_overrides or {})}
    missing = []
    if not any(env.get(name) for name in LLM_SECRET_ENVS):
        missing.append("LLM_API_KEY")
    if not env.get("TAVILY_API_KEY") and not env.get("FIRECRAWL_API_KEY"):
        missing.append("TAVILY_API_KEY")
    return missing


def health():
    missing = missing_keys()
    return {
        "status": "ready" if not missing else "configuration_required",
        "missing": missing,
        "model": model_name(),
        "database": "postgresql" if _database_url() else "sqlite",
        "vector_store": "pinecone" if (os.getenv("PINECONE_API_KEY") and os.getenv("PINECONE_INDEX")) else "none",
        "byok_supported": True,
    }


def redact(message, extra_secrets=()):
    for name in (*LLM_SECRET_ENVS, "TAVILY_API_KEY", "FIRECRAWL_API_KEY", "DATABASE_URL", "PINECONE_API_KEY"):
        secret = os.getenv(name)
        if secret:
            message = message.replace(secret, "[redacted]")
    for secret in extra_secrets or ():
        if secret:
            message = message.replace(secret, "[redacted]")
    if "ResourceExhausted" in message or "Service Unavailable" in message:
        return "NVIDIA is temporarily at capacity. Please wait a moment and retry this research."
    return message[:1200]


def update_outputs(run, outputs):
    if isinstance(outputs.get("plan"), dict):
        run["plan"] = outputs["plan"]
    for key in ("search_results", "scraped_content", "report", "feedback"):
        if key in outputs:
            run[key] = outputs[key] if isinstance(outputs[key], str) else str(outputs[key])
    if isinstance(outputs.get("verification"), dict):
        run["verification"] = outputs["verification"]
    if isinstance(outputs.get("trace"), dict):
        run["trace"] = outputs["trace"]
    structured_sources = outputs.get("sources")
    if isinstance(structured_sources, list):
        run["sources"] = [
            {key: source[key] for key in ("id", "title", "url", "snippet", "retrieved_at", "status", "read_at", "read_url", "content", "error") if key in source}
            for source in structured_sources if isinstance(source, dict) and source.get("url")
        ]
        run["pages_read"] = [source["url"] for source in run["sources"] if source.get("status") == "read"]
    else:
        text = run.get("search_results", "") + "\n" + run.get("report", "")
        titles = {url.rstrip(".,;:!?)]}*`"): title for title, url in re.findall(r"\[([^\]]+)\]\((https?://[^\s]+)\)", text)}
        sources = []
        seen = set()
        for match in re.finditer(r"https?://[^\s<>\"']+", text):
            url = match.group().rstrip(".,;:!?)]}*`")
            try:
                hostname = urlsplit(url).hostname
            except ValueError:
                continue
            if not hostname or url in seen:
                continue
            seen.add(url)
            sources.append({"url": url, "title": titles.get(url, hostname.removeprefix("www.")), "snippet": ""})
        run["sources"] = sources
    run["word_count"] = len(run.get("report", "").split())
    score = re.search(r"Score\s*:\s*(\d+(?:\.\d+)?)\s*/\s*10", run.get("feedback", "").replace("**", ""), re.IGNORECASE)
    run["score"] = float(score.group(1)) if score and 0 <= float(score.group(1)) <= 10 else None


def process_event(run, event):
    if event["type"] == "ready":
        run["worker_started_at"] = now()
    elif event["type"] == "stage" and event.get("stage") in STAGES:
        stage = event["stage"]
        for prior in STAGES[:STAGES.index(stage)]:
            run["steps"][prior].update(status="complete", finished_at=run["steps"][prior].get("finished_at", now()))
        run["steps"][stage].update(status="running", started_at=now())
    elif event["type"] == "checkpoint":
        update_outputs(run, event["data"])
        run["checkpoint_stage"] = event.get("stage")
    elif event["type"] in ("output", "result"):
        update_outputs(run, event["data"])
        if event["type"] == "result":
            run["status"] = "complete"
            for step in run["steps"].values():
                step.update(status="complete", finished_at=step.get("finished_at", now()))
    elif event["type"] == "error":
        run["trace"] = run.get("trace") or {}
        run["trace"]["failure"] = {
            "type": event.get("error_type", "PipelineError"),
            "stage": next((name for name, step in run["steps"].items() if step["status"] == "running"), None),
        }
        raise RuntimeError(event["message"])


def spawn_worker(topic, errors, run_id=None, env_overrides=None):
    # The bridge reads its own stdin to receive shutdown messages. Inheriting
    # that pipe can block Windows Python's stdio initialization before main.
    command = [sys.executable, "-B", str(FRONTEND / "bridge_worker.py"), topic]
    if run_id:
        command.append(run_id)
    env = {**os.environ, **(env_overrides or {}), "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors, text=True, encoding="utf-8", errors="replace", env=env)


def execute_run(run_id, env_overrides=None):
    global active_process
    run = read_run(run_id)
    run["status"] = "running"
    save_run(run)
    extra_secrets = list((env_overrides or {}).values())
    try:
        with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as errors:
            process = spawn_worker(run["topic"], errors, run_id, env_overrides=env_overrides)
            active_process = process
            try:
                for line in process.stdout:
                    process_event(run, json.loads(line))
                    save_run(run)
                code = process.wait()
                if code != 0 or run["status"] != "complete":
                    errors.seek(0)
                    raise RuntimeError(errors.read()[-1200:] or "The pipeline stopped before returning a result. Please retry.")
            finally:
                if process.poll() is None:
                    process.terminate()
                process.stdout.close()
                process.wait()
    except Exception as error:
        run.update(status="failed", error=redact(str(error), extra_secrets=extra_secrets))
        for step in run["steps"].values():
            if step["status"] == "running":
                step.update(status="failed", finished_at=now())
    finally:
        active_process = None
        run["finished_at"] = now()
        save_run(run)


def create_run(topic, env_overrides=None):
    with run_lock:
        if any(run["status"] in ("queued", "running") for run in list_runs()):
            return 409, {"detail": "Research is already running. Open it from your history."}
        run = {"id": uuid4().hex, "topic": topic, "status": "queued", "created_at": now(), "finished_at": None, "sources": [], "pages_read": [], "report": "", "feedback": "", "verification": {"status": "pending", "summary": "Evidence check pending", "counts": {"supported": 0, "conflicting": 0, "unsupported": 0}, "claims": []}, "score": None, "word_count": 0, "error": None, "steps": {stage: {"status": "waiting"} for stage in STAGES}}
        save_run(run)
        executor.submit(execute_run, run["id"], env_overrides)
        return 202, run


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, status, body):
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/health":
            self.respond(200, health())
        elif path == "/api/research":
            self.respond(200, [{key: run.get(key) for key in ("id", "topic", "status", "created_at", "finished_at", "score", "word_count")} for run in list_runs()])
        elif path.startswith("/api/research/"):
            run = read_run(path.removeprefix("/api/research/"))
            self.respond(200 if run else 404, run or {"detail": "Research run not found"})
        else:
            self.respond(404, {"detail": "Endpoint not found"})

    def do_POST(self):
        if urlsplit(self.path).path != "/api/research":
            self.respond(404, {"detail": "Endpoint not found"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8192:
                raise ValueError()
            body = json.loads(self.rfile.read(size))
            topic = body.get("topic", "").strip()
            if not 3 <= len(topic) <= 1000:
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            self.respond(422, {"detail": "Enter a research topic between 3 and 1,000 characters."})
            return
        byok_env = byok_env_from_headers(self.headers)
        missing = missing_keys(byok_env)
        if missing:
            self.respond(503, {"detail": "Add these keys to the project .env or enter them in API Keys (BYOK): " + ", ".join(missing)})
            return
        self.respond(*create_run(topic, env_overrides=byok_env))

    def do_DELETE(self):
        path = urlsplit(self.path).path
        if not path.startswith("/api/research/"):
            self.respond(404, {"detail": "Endpoint not found"})
            return
        run_id = path.removeprefix("/api/research/").strip()
        if not run_id:
            self.respond(404, {"detail": "Research run not found"})
            return
        run = read_run(run_id)
        if not run:
            self.respond(404, {"detail": "Research run not found"})
            return
        if run.get("status") in ("queued", "running"):
            self.respond(409, {"detail": "Cannot delete a research run while it is in progress."})
            return
        delete_run(run_id)
        self.respond(200, {"deleted": True, "id": run_id})


def recover_runs():
    for run in list_runs():
        if run["status"] in ("queued", "running"):
            if run.get("checkpoint_stage") and any(source.get("status") == "read" and source.get("content") for source in run.get("sources", [])):
                run.update(status="queued", error=None)
                save_run(run)
                executor.submit(execute_run, run["id"])
                continue
            run.update(status="failed", error="The connection bridge restarted during this run. Please retry.", finished_at=now())
            for step in run["steps"].values():
                if step["status"] == "running":
                    step.update(status="failed", finished_at=now())
            save_run(run)


def serve():
    recover_runs()
    host = os.getenv("BRIDGE_HOST", "127.0.0.1")
    port = int(os.getenv("BRIDGE_PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Handler)

    def stop_from_parent():
        for line in sys.stdin:
            if line.strip() == "stop":
                break
        if active_process and active_process.poll() is None:
            active_process.terminate()
        server.shutdown()

    if not sys.stdin.isatty():
        Thread(target=stop_from_parent, daemon=True).start()
    def interrupt(*args):
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, interrupt)
    print("Frontend connection bridge ready at http://127.0.0.1:8000", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if active_process and active_process.poll() is None:
            active_process.terminate()
        server.server_close()
        executor.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    serve()
