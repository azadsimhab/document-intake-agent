# ── Document Intake Agent ─────────────────────────────────────────────────────
# Base image: python:3.11-slim keeps the final image small while still
# providing a full CPython 3.11 runtime.
FROM python:3.11-slim

# ── System dependencies ────────────────────────────────────────────────────────
# libgomp1   → required by some LangChain / ML packages
# build-essential → needed to compile wheels that ship no pre-built binary
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# ── Working directory ─────────────────────────────────────────────────────────
WORKDIR /app

# ── Install Python dependencies ───────────────────────────────────────────────
# Copy only requirements first so Docker can cache this layer independently
# of source code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# ── Copy application source ───────────────────────────────────────────────────
COPY . .

# ── Runtime directories ───────────────────────────────────────────────────────
# Create directories that the app writes to at runtime so they exist inside the
# container even when no bind-mount is provided.
RUN mkdir -p a2a_uploads intake_memory_store incoming processed

# ── Expose the A2A / FastAPI port ─────────────────────────────────────────────
EXPOSE 8000

# ── Default command ───────────────────────────────────────────────────────────
CMD ["uvicorn", "a2a_server:app", "--host", "0.0.0.0", "--port", "8000"]
