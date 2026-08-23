"""
Quick sanity check: confirm the Gemini API key works before building
the full RAG synthesis chain.
"""

import os
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI

load_dotenv()

llm = ChatGoogleGenerativeAI(model="gemini-3.6-flash", google_api_key=os.getenv("GOOGLE_API_KEY"))

response = llm.invoke("Say hello in one short sentence.")

# response.content can be a plain string OR a list of content blocks
# depending on the model - handle both so output is always readable.
if isinstance(response.content, str):
    print(response.content)
else:
    for block in response.content:
        if isinstance(block, dict) and block.get("type") == "text":
            print(block["text"])
