"""Policy RAG: load -> chunk by section -> index in ChromaDB -> retrieve with similarity scores.

If the best match is below RAG_MIN_SCORE the search returns NOT_FOUND, so the agent refuses to
guess and offers to raise a ticket instead of hallucinating a policy.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
from pathlib import Path

from langchain_core.tools import tool

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
POLICY_DIR = Path(os.getenv("POLICY_DIR", ROOT / "data" / "policies"))
CHROMA_PATH = os.getenv("CHROMA_PATH", str(ROOT / "chroma_db"))
EMBED_MODEL = os.getenv("EMBED_MODEL", "all-MiniLM-L6-v2")
MIN_SCORE = float(os.getenv("RAG_MIN_SCORE", "0.45"))
TOP_K = int(os.getenv("RAG_TOP_K", "3"))
NOT_FOUND = "NOT_FOUND"

_SECTION_HEADER = re.compile(r"^###\s+(Section\s+\d+(?:\.\d+)*)\s*[-\u2014\u2013:]\s*(.+?)\s*$")
_lock = threading.Lock()
_collection = None


# --------------------------------------------------------------------------- loading + chunking
def load_chunks(policy_dir: Path = POLICY_DIR) -> list[dict]:
    """One chunk per '### Section X.Y - Title' block, with source/section metadata."""
    chunks: list[dict] = []
    for path in sorted(Path(policy_dir).glob("*.md")):
        lines = path.read_text(encoding="utf-8").splitlines()
        doc_title = next((l[2:].strip() for l in lines if l.startswith("# ")), path.stem)
        current: dict | None = None
        for line in lines:
            header = _SECTION_HEADER.match(line)
            if header:
                if current:
                    chunks.append(current)
                current = {"source": path.name, "doc_title": doc_title, "section": header.group(1),
                           "title": header.group(2), "body_lines": []}
            elif line.startswith("#"):          # a group heading ends the current section
                if current:
                    chunks.append(current)
                current = None
            elif current is not None and line.strip():
                current["body_lines"].append(line.strip())
        if current:
            chunks.append(current)

    for c in chunks:
        c["body"] = " ".join(c.pop("body_lines"))
        c["id"] = f"{c['source']}::{c['section']}"
        # context-enriched text gives the embedding model the doc and topic, not just the body
        c["text"] = f"{c['doc_title']} - {c['section']} - {c['title']}. {c['body']}"
    return chunks


def _corpus_hash(chunks: list[dict]) -> str:
    digest = hashlib.sha256()
    for c in chunks:
        digest.update(c["id"].encode())
        digest.update(c["text"].encode())
    digest.update(EMBED_MODEL.encode())
    return digest.hexdigest()


# --------------------------------------------------------------------------- index
def _build_collection():
    import chromadb
    from chromadb.config import Settings
    from chromadb.utils import embedding_functions

    chunks = load_chunks()
    if not chunks:
        raise FileNotFoundError(f"No policy sections found in {POLICY_DIR}")

    name = f"policies_{_corpus_hash(chunks)[:10]}"
    client = chromadb.PersistentClient(path=CHROMA_PATH, settings=Settings(anonymized_telemetry=False))
    for existing in client.list_collections():       # drop indexes of older policy versions
        existing_name = existing if isinstance(existing, str) else existing.name
        if existing_name.startswith("policies_") and existing_name != name:
            client.delete_collection(existing_name)

    embedder = embedding_functions.SentenceTransformerEmbeddingFunction(model_name=EMBED_MODEL)
    collection = client.get_or_create_collection(
        name=name, embedding_function=embedder, metadata={"hnsw:space": "cosine"}
    )
    if collection.count() != len(chunks):
        collection.upsert(
            ids=[c["id"] for c in chunks],
            documents=[c["text"] for c in chunks],
            metadatas=[{"source": c["source"], "section": c["section"], "title": c["title"], "body": c["body"]}
                       for c in chunks],
        )
        log.info("Indexed %d policy sections into ChromaDB (%s)", len(chunks), name)
    return collection


def get_collection():
    global _collection
    with _lock:
        if _collection is None:
            _collection = _build_collection()
        return _collection


def index_stats() -> dict:
    col = get_collection()
    return {"chunks": col.count(), "documents": len({m["source"] for m in col.get(include=["metadatas"])["metadatas"]})}


# --------------------------------------------------------------------------- retrieval
def search_policies(query: str, k: int = TOP_K) -> dict:
    """Return {'status': 'FOUND'|'NOT_FOUND', 'best_score': float, 'hits': [...]} (cosine similarity)."""
    col = get_collection()
    result = col.query(query_texts=[query], n_results=min(k, col.count()),
                       include=["metadatas", "distances"])
    hits = []
    for meta, distance in zip(result["metadatas"][0], result["distances"][0]):
        hits.append({"score": round(max(0.0, 1.0 - float(distance)), 3), "source": meta["source"],
                     "section": meta["section"], "title": meta["title"], "text": meta["body"]})
    hits.sort(key=lambda h: h["score"], reverse=True)
    best = hits[0]["score"] if hits else 0.0
    if best < MIN_SCORE:
        return {"status": NOT_FOUND, "best_score": best, "hits": []}
    relevant = [h for h in hits if h["score"] >= MIN_SCORE - 0.10]
    return {"status": "FOUND", "best_score": best, "hits": relevant}


def format_for_llm(result: dict) -> str:
    if result["status"] == NOT_FOUND:
        return (f"{NOT_FOUND}: no policy section matched this question (best similarity "
                f"{result['best_score']:.2f} < threshold {MIN_SCORE:.2f}). Do not guess. Tell the user the "
                f"policy documents do not cover it and offer to create a helpdesk ticket.")
    blocks = []
    for i, h in enumerate(result["hits"], 1):
        blocks.append(f"RESULT {i} (similarity={h['score']:.2f}) [Source: {h['source']} | {h['section']}] "
                      f"{h['title']}\n{h['text']}")
    return "\n\n".join(blocks)


SOURCE_RE = re.compile(r"\[Source:\s*([^|\]]+?)\s*\|\s*([^\]]+?)\s*\]")


def parse_sources(tool_output: str) -> list[dict]:
    return [{"source": s, "section": sec} for s, sec in SOURCE_RE.findall(tool_output or "")]


@tool
def search_policy_documents(query: str) -> str:
    """Search the company HR & IT policy documents (leave, IT security, expense reimbursement, remote work).
    Returns the most relevant policy sections with similarity scores and exact [Source: file | Section] tags,
    or NOT_FOUND when no policy covers the question. Use it for ANY question about company rules, limits,
    eligibility, deadlines or procedures."""
    return format_for_llm(search_policies(query))
