FROM python:3.11-slim

# Create a non-root user (required/recommended on Hugging Face Spaces)
RUN useradd -m -u 1000 user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DB_PATH=/app/data/news_lens.db \
    CHROMA_PATH=/app/data/chroma_db

WORKDIR /app

# Install system deps needed by trafilatura / lxml / chromadb wheels
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install CPU-only PyTorch first to keep image smaller & faster to build
COPY requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

# Copy project source (excluding .env, .venv, local DBs via .dockerignore)
COPY . .

# Ensure writable data directory for SQLite & ChromaDB
RUN mkdir -p /app/data/chroma_db && chown -R user:user /app

USER user

# Pre-download the sentence-transformers embedding model as non-root user so first query is fast
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

EXPOSE 7860

CMD ["sh", "-c", "uvicorn api:app --host 0.0.0.0 --port ${PORT:-7860}"]
