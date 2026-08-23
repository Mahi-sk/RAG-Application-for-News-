"""
Step 4: chunk stored articles, embed them, and store in a local vector DB
(Chroma) so we can later retrieve the most relevant passages for a query.
This is the retrieval half of RAG.
"""

import sys
import chromadb
from sentence_transformers import SentenceTransformer
from storage.db import get_articles_for_query

CHROMA_PATH = "chroma_db"
COLLECTION_NAME = "news_articles"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100

_model = None


def get_embedding_model():
    global _model
    if _model is None:
        print("Loading embedding model (first time only, may take a moment)...")
        _model = SentenceTransformer("all-MiniLM-L6-v2")
    return _model


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        start += chunk_size - overlap
    return chunks


def get_collection():
    client = chromadb.PersistentClient(path=CHROMA_PATH)
    return client.get_or_create_collection(name=COLLECTION_NAME)


def index_query(query: str):
    """
    Pull all successfully-scraped articles for this query from SQLite,
    chunk + embed them, and store in Chroma with outlet + stance
    metadata attached to every chunk. Run stance_tagger.py BEFORE this
    if you want the `stance` field populated (favorable/critical/neutral) --
    otherwise it will index with stance=None and compare mode won't
    have anything to filter on.
    """
    articles = get_articles_for_query(query, only_successful=True)
    if not articles:
        print(f"No stored articles found for query: '{query}'. Run pipeline.py first.")
        return

    model = get_embedding_model()
    collection = get_collection()

    all_chunks, all_ids, all_metadatas = [], [], []

    for article in articles:
        chunks = chunk_text(article["full_text"])
        for i, chunk in enumerate(chunks):
            chunk_id = f"{article['id']}_{i}"
            all_chunks.append(chunk)
            all_ids.append(chunk_id)
            all_metadatas.append({
                "query": query,
                "outlet": article["outlet"] or "Unknown",
                "govt_stance": article["govt_stance"] or "unknown",
                "editorial_lean": article["editorial_lean"] or "unknown",
                "stance": article["stance"] or "unclassified",
                "title": article["title"] or "",
                "url": article["url"] or "",
            })

    print(f"Embedding {len(all_chunks)} chunks from {len(articles)} articles...")
    embeddings = model.encode(all_chunks, show_progress_bar=True).tolist()

    collection.upsert(
        ids=all_ids,
        embeddings=embeddings,
        documents=all_chunks,
        metadatas=all_metadatas,
    )
    print(f"Indexed {len(all_chunks)} chunks into Chroma.")


def search(query_text: str, original_query: str, top_k: int = 5) -> list[dict]:
    model = get_embedding_model()
    collection = get_collection()

    query_embedding = model.encode([query_text]).tolist()

    results = collection.query(
        query_embeddings=query_embedding,
        n_results=top_k,
        where={"query": original_query},
    )

    hits = []
    for doc, meta, dist in zip(results["documents"][0], results["metadatas"][0], results["distances"][0]):
        hits.append({"text": doc, "metadata": meta, "distance": dist})
    return hits


if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) or "India news"

    index_query(query)

    print(f"\nTest retrieval for: '{query}'\n")
    results = search(query, original_query=query, top_k=5)

    for i, r in enumerate(results, 1):
        print(f"[{i}] {r['metadata']['outlet']} (stance: {r['metadata']['stance']}) - distance: {r['distance']:.3f}")
        print(f"    {r['text'][:200]}...\n")