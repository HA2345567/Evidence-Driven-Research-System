"""Optional Pinecone vector store for indexing and querying retrieved evidence."""

import hashlib
import os

try:
    from pinecone import Pinecone
except ImportError:
    Pinecone = None

DEFAULT_NAMESPACE = "research-sources"
DEFAULT_EMBED_MODEL = "llama-text-embed-v2"


def pinecone_configured():
    return bool(os.getenv("PINECONE_API_KEY", "").strip() and os.getenv("PINECONE_INDEX", "").strip())


def index_name():
    return os.getenv("PINECONE_INDEX", "").strip().lower()


def _client():
    if Pinecone is None:
        raise RuntimeError("pinecone package is required when PINECONE_API_KEY is configured")
    return Pinecone(api_key=os.getenv("PINECONE_API_KEY", "").strip())


def ensure_index(pc=None, name=None):
    pc = pc or _client()
    target = (name or index_name()).strip().lower()
    if not target:
        raise ValueError("PINECONE_INDEX is required")
    if not pc.has_index(target):
        pc.create_index_for_model(
            name=target,
            cloud=os.getenv("PINECONE_CLOUD", "aws"),
            region=os.getenv("PINECONE_REGION", "us-east-1"),
            embed={"model": os.getenv("PINECONE_EMBED_MODEL", DEFAULT_EMBED_MODEL), "field_map": {"text": "chunk_text"}},
        )
    return pc.Index(target)


def chunk_text(text, max_chars=1200, overlap=150):
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return []
    chunks = []
    start = 0
    step = max(1, max_chars - overlap)
    while start < len(cleaned):
        piece = cleaned[start:start + max_chars].strip()
        if piece:
            chunks.append(piece)
        if start + max_chars >= len(cleaned):
            break
        start += step
    return chunks


def upsert_sources(sources, namespace=DEFAULT_NAMESPACE):
    """Index read source chunks into Pinecone. Returns number of upserted records."""
    if not pinecone_configured():
        return 0
    records = []
    for source in sources or []:
        if not isinstance(source, dict) or source.get("status") != "read":
            continue
        url = str(source.get("url", "")).strip()
        content = str(source.get("content", "")).strip()
        if not url or not content:
            continue
        title = str(source.get("title", "")).strip()[:300]
        retrieved_at = str(source.get("retrieved_at") or "")
        for idx, piece in enumerate(chunk_text(content)):
            record_id = hashlib.sha256(f"{url}#{idx}".encode("utf-8")).hexdigest()[:32]
            records.append({
                "_id": record_id,
                "chunk_text": piece,
                "url": url,
                "title": title,
                "retrieved_at": retrieved_at,
                "chunk_index": idx,
            })
    if not records:
        return 0
    index = ensure_index()
    for start in range(0, len(records), 96):
        index.upsert_records(namespace=namespace, records=records[start:start + 96])
    return len(records)


def query_evidence(query, top_k=5, namespace=DEFAULT_NAMESPACE):
    """Search previously indexed evidence chunks in Pinecone."""
    if not pinecone_configured() or not str(query or "").strip():
        return []
    index = ensure_index()
    response = index.search(
        namespace=namespace,
        query={"inputs": {"text": str(query).strip()}, "top_k": top_k},
        fields=["chunk_text", "url", "title", "retrieved_at"],
    )
    hits = (response.get("result") or {}).get("hits") or []
    results = []
    for hit in hits:
        fields = hit.get("fields") or {}
        results.append({
            "id": hit.get("_id"),
            "score": hit.get("_score"),
            "url": fields.get("url", ""),
            "title": fields.get("title", ""),
            "text": fields.get("chunk_text", ""),
            "retrieved_at": fields.get("retrieved_at", ""),
        })
    return results
