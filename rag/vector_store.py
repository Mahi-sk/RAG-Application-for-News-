"""
Step 4: Sentence-aware chunking, embedding, Chroma vector storage, and balanced
multi-platform (News + Reddit) retrieval.
"""

import re
import sys
import chromadb
from sentence_transformers import SentenceTransformer

from config.settings import settings
from security.guardrails import sanitize_untrusted_text
from storage.db import get_articles_for_query

CHROMA_PATH = settings.chroma_path
COLLECTION_NAME = "news_articles"
CHUNK_SIZE = settings.chunk_size
CHUNK_OVERLAP = settings.chunk_overlap

_model = None


def get_embedding_model():
    global _model
    if _model is None:
        print("Loading embedding model (first time only, may take a moment)...")
        _model = SentenceTransformer("all-MiniLM-L6-v2")
    return _model


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """
    Split text along paragraph/sentence boundaries where possible so chunks
    stay coherent instead of cutting mid-word.
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    sentences = re.split(r"(?<=[.!?])\s+|\n{2,}", cleaned)
    chunks: list[str] = []
    current = ""

    for sent in sentences:
        sent = sent.strip()
        if not sent:
            continue
        if len(sent) > chunk_size:
            # Flush existing buffer, then slice very long sentence cleanly
            if current:
                chunks.append(current.strip())
                current = ""
            start = 0
            while start < len(sent):
                end = start + chunk_size
                chunks.append(sent[start:end].strip())
                start += max(100, chunk_size - overlap)
            continue

        if len(current) + len(sent) + 1 <= chunk_size:
            current = f"{current} {sent}".strip() if current else sent
        else:
            chunks.append(current.strip())
            # Keep tail overlap from previous chunk for context continuity
            tail = current[-overlap:].strip() if overlap > 0 and len(current) > overlap else ""
            current = f"{tail} {sent}".strip() if tail else sent

    if current.strip():
        chunks.append(current.strip())
    return chunks


def get_collection():
    client = chromadb.PersistentClient(path=settings.chroma_path)
    return client.get_or_create_collection(name=COLLECTION_NAME)


def index_query(query: str) -> int:
    """
    Pull all successfully scraped articles & Reddit threads for `query` from SQLite,
    sanitize, chunk + embed, and upsert into Chroma with platform & bias metadata.
    Returns number of chunks indexed.
    """
    articles = get_articles_for_query(query, only_successful=True)
    if not articles:
        return 0

    model = get_embedding_model()
    collection = get_collection()

    all_chunks, all_ids, all_metadatas = [], [], []
    for article in articles:
        safe_body = sanitize_untrusted_text(article["full_text"] or "", max_chars=12000)
        chunks = chunk_text(safe_body)
        for i, chunk in enumerate(chunks):
            chunk_id = f"{article['id']}_{i}"
            all_chunks.append(chunk)
            all_ids.append(chunk_id)
            all_metadatas.append({
                "query": query,
                "platform": article.get("platform") or "news",
                "outlet": article.get("outlet") or "Unknown",
                "govt_stance": article.get("govt_stance") or "unknown",
                "editorial_lean": article.get("editorial_lean") or "unknown",
                "stance": article.get("stance") or "unclassified",
                "title": (article.get("title") or "")[:250],
                "url": article.get("url") or "",
            })

    if not all_chunks:
        return 0

    embeddings = model.encode(all_chunks, show_progress_bar=False).tolist()
    collection.upsert(
        ids=all_ids,
        embeddings=embeddings,
        documents=all_chunks,
        metadatas=all_metadatas,
    )
    return len(all_chunks)


def search(query_text: str, original_query: str, top_k: int = 8) -> list[dict]:
    """Semantic search within a specific topic `original_query`."""
    model = get_embedding_model()
    collection = get_collection()
    query_embedding = model.encode([query_text]).tolist()

    results = collection.query(
        query_embeddings=query_embedding,
        n_results=top_k,
        where={"query": original_query},
    )

    docs = (results.get("documents") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    dists = (results.get("distances") or [[]])[0]

    hits = []
    for doc, meta, dist in zip(docs, metas, dists):
        hits.append({"text": doc, "metadata": meta, "distance": dist})
    return hits


def retrieve_balanced(
    query_text: str,
    original_query: str,
    max_chunks_per_outlet: int | None = None,
    total_candidates: int = 60,
    max_total: int = 24,
) -> list[dict]:
    """
    Retrieve chunks grouped across outlets AND Reddit so no single source
    monopolizes synthesis or chat context.
    """
    per_outlet = max_chunks_per_outlet or settings.chunks_per_outlet
    raw_hits = search(query_text, original_query=original_query, top_k=total_candidates)

    by_outlet: dict[str, list[dict]] = {}
    for hit in raw_hits:
        outlet = hit["metadata"].get("outlet", "Unknown")
        bucket = by_outlet.setdefault(outlet, [])
        if len(bucket) < per_outlet:
            bucket.append(hit)

    # Interleave across outlets (round-robin) so diverse sources stay within max_total
    balanced: list[dict] = []
    idx = 0
    while len(balanced) < max_total:
        added = False
        for outlet_chunks in by_outlet.values():
            if idx < len(outlet_chunks):
                balanced.append(outlet_chunks[idx])
                added = True
                if len(balanced) >= max_total:
                    break
        if not added:
            break
        idx += 1

    return balanced


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "India news"
    count = index_query(q)
    print(f"Indexed {count} chunks for '{q}'.")
