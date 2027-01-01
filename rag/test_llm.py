"""
Quick sanity check: confirm the Gemini API key works before running the full RAG chains.
Run directly:
    python -m rag.test_llm
"""

from rag.llm_client import LLMConfigurationError, extract_text, get_llm


def main():
    try:
        llm = get_llm()
    except LLMConfigurationError as exc:
        print(f"Configuration check: {exc}")
        return

    response = llm.invoke("Say hello in one short sentence.")
    print(extract_text(response))


if __name__ == "__main__":
    main()
