"""
Step 6: conversational chat over the same indexed articles.
Reuses the retriever and LLM from Step 5, adds conversation memory
so follow-up questions make sense in context.

Run directly for an interactive chat session:
    python -m rag.chat "India farm bill protests 2020"
"""

import os
import sys
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from rag.vector_store import get_collection, get_embedding_model

load_dotenv()

MODEL_NAME = "gemini-3.6-flash"
CHUNKS_PER_ANSWER = 8


def get_llm():
    return ChatGoogleGenerativeAI(model=MODEL_NAME, google_api_key=os.getenv("GOOGLE_API_KEY"), timeout=60)


def _extract_text(response) -> str:
    if isinstance(response.content, str):
        return response.content
    parts = []
    for block in response.content:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block["text"])
    return "\n".join(parts)


def retrieve_for_question(question: str, original_query: str, top_k: int = CHUNKS_PER_ANSWER) -> list[dict]:
    model = get_embedding_model()
    collection = get_collection()
    query_embedding = model.encode([question]).tolist()

    results = collection.query(
        query_embeddings=query_embedding,
        n_results=top_k,
        where={"query": original_query},
    )

    hits = []
    for doc, meta in zip(results["documents"][0], results["metadatas"][0]):
        hits.append({"text": doc, "metadata": meta})
    return hits


def build_chat_prompt(question: str, chunks: list[dict], history: list[dict]) -> str:
    sources_block = ""
    for i, c in enumerate(chunks, 1):
        m = c["metadata"]
        sources_block += f"\n[Source {i} - {m['outlet']} ({m['govt_stance']}/{m['editorial_lean']})]\n{c['text']}\n"

    history_block = ""
    for turn in history[-4:]:  # last 4 turns is enough context, keeps prompt smaller
        history_block += f"\nUser: {turn['question']}\nAssistant: {turn['answer']}\n"

    return f"""You are answering a student's question using ONLY the source excerpts below.
Always mention which outlet(s) your answer is based on. If the excerpts don't
contain the answer, say so honestly rather than guessing.

Previous conversation:
{history_block if history_block else "(none yet)"}

Relevant source excerpts for this question:
{sources_block}

Student's question: {question}

Answer clearly and concisely, citing outlet names inline (e.g. "According to BBC, ...")."""


def chat_once(question: str, original_query: str, history: list[dict]) -> str:
    chunks = retrieve_for_question(question, original_query)
    if not chunks:
        return "I don't have any indexed articles for this topic yet — try running the pipeline first."

    prompt = build_chat_prompt(question, chunks, history)
    llm = get_llm()
    response = llm.invoke(prompt)
    return _extract_text(response).strip()


if __name__ == "__main__":
    original_query = " ".join(sys.argv[1:]) or "India news"
    print(f"Chatting about: '{original_query}'")
    print("Type your questions. Type 'exit' to quit.\n")

    history = []
    while True:
        question = input("You: ").strip()
        if question.lower() in ("exit", "quit"):
            break
        if not question:
            continue

        print("Thinking...")
        answer = chat_once(question, original_query, history)
        print(f"\nAssistant: {answer}\n")

        history.append({"question": question, "answer": answer})
