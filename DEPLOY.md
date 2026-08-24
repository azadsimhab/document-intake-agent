# Deploying the Document Intake Agent to GCP

## Pass 1: Get it live on Cloud Run (SQLite, ephemeral state -- documented)

### Prerequisites
- gcloud CLI installed and authenticated: `gcloud auth login`
- A GCP project with billing enabled: `gcloud config set project YOUR_PROJECT_ID`
- Required APIs enabled:
  ```
  gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
  ```

### Step 1 -- Store your Gemini key in Secret Manager (not as a plaintext env var)

Plaintext env vars on Cloud Run are visible in the console and revision
metadata to anyone with viewer access to the project. Secret Manager
keeps it out of that surface -- worth doing properly given we already
had one API key exposure earlier in this project.

```
echo -n "YOUR_GOOGLE_API_KEY" | gcloud secrets create gemini-api-key --data-file=-
```

### Step 2 -- Build and push the image via Cloud Build (no local Docker needed)

```
gcloud builds submit --tag gcr.io/YOUR_PROJECT_ID/document-intake-agent
```

This uses Cloud Build, so you don't need Docker installed locally at
all -- it builds from the Dockerfile in this folder using Google's
infrastructure.

### Step 3 -- Deploy to Cloud Run, wiring the secret in

```
gcloud run deploy document-intake-agent \
  --image gcr.io/YOUR_PROJECT_ID/document-intake-agent \
  --platform managed \
  --region us-central1 \
  --allow-unauthenticated \
  --set-secrets=GOOGLE_API_KEY=gemini-api-key:latest \
  --memory 512Mi \
  --min-instances 0 \
  --max-instances 3
```

`--allow-unauthenticated` makes the A2A endpoints public -- fine for
initial testing, but revisit this before any real client data flows
through it (see "Before this handles real client documents" below).

### Step 4 -- Verify the live deployment

```
curl https://YOUR-SERVICE-URL.run.app/.well-known/agent.json
curl -X POST https://YOUR-SERVICE-URL.run.app/tasks -F "file=@sample_documents/invoice_acme_042.txt"
```

Same tests you already ran locally -- confirming they still pass against the real deployed service.

---

## Known limitation of Pass 1 (documented, not hidden)

`checkpoints.db` lives on the container's local disk. Cloud Run's
filesystem is ephemeral: a redeploy, a crash-restart, or a
scale-to-zero-then-cold-start event wipes it clean. Practically, this
means: **a document paused at `human_review` may lose its resumable
state if the container recycles before someone approves it.** The
document itself isn't lost -- if you're also running the watcher
pattern, the file is still wherever it was -- but the LangGraph thread
state backing the `/approve` endpoint can vanish.

This is the exact bug class we found and fixed locally (restart
losing pending-task state) -- Cloud Run's ephemeral disk reintroduces
it unless the checkpointer itself is swapped for something that lives
outside the container.

## Pass 2: Cloud SQL (Postgres) checkpointer -- closes the gap for real

1. Create a small Cloud SQL Postgres instance:
   ```
   gcloud sql instances create intake-agent-db --database-version=POSTGRES_15 \
     --tier=db-f1-micro --region=us-central1
   gcloud sql databases create checkpoints --instance=intake-agent-db
   ```
2. `pip install langgraph-checkpoint-postgres psycopg[binary,pool]`
3. In `graph.py`, replace the `sqlite3.connect(...)` + `SqliteSaver(conn)` block with:
   ```python
   from langgraph.checkpoint.postgres import PostgresSaver
   memory = PostgresSaver.from_conn_string(DATABASE_URL)
   memory.setup()  # creates tables on first run
   ```
4. Connect Cloud Run to Cloud SQL via a Cloud SQL connector (`--add-cloudsql-instances` flag on `gcloud run deploy`), and store `DATABASE_URL` in Secret Manager the same way as the Gemini key.
5. Re-run the exact restart-survival test from local testing, but this time by forcing a Cloud Run revision restart, to prove the fix holds in the actual deployed environment -- not just assumed from the local proof.

## Before this handles real client documents

- Remove `--allow-unauthenticated`; add IAM-based auth or an API key check in `a2a_server.py`
- Set up Cloud Logging alerts on classification confidence dropping below your eval-tested threshold
- Review `intake_memory_store/` -- if this moves to GCS or Firestore instead of local JSON files, it survives Cloud Run restarts the same way the checkpointer needs to
