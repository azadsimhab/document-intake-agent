# Document Intake Agent -- A2A server container
FROM python:3.12-slim

WORKDIR /app

# System deps for pdfplumber (some PDF parsing relies on these)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Cloud Run injects PORT (defaults to 8080); uvicorn must bind to it and to 0.0.0.0
ENV PORT=8080
EXPOSE 8080

# NOTE (honest, documented limitation): checkpoints.db is written to local
# container disk here. Cloud Run's filesystem is ephemeral -- a redeploy,
# restart, or scale-to-zero event wipes it. This is fine for an initial
# working deployment but any task paused at human_review will NOT survive
# a container restart until this is swapped for a Cloud SQL (Postgres)
# checkpointer. See DEPLOY.md step 2 for that swap.
CMD exec uvicorn a2a_server:app --host 0.0.0.0 --port ${PORT}
