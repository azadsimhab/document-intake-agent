# Document Intake & Routing Agent

A production-real agent system that watches for incoming business
documents (invoices, contracts), extracts and classifies them, pulls
structured fields, and routes them to the right destination — with a
human-in-the-loop checkpoint for anything uncertain.

**Nothing in this pipeline is mocked.** Extraction reads real PDF/DOCX/
text files (`pdfplumber` / `python-docx`). Classification and field
extraction make real LLM calls with Pydantic structured outputs. The
watcher monitors a real filesystem folder. The only thing you need to
supply is your own `OPENAI_API_KEY` and real documents to feed it.

## Use case

This is the AntiGravity-relevant version of "watch an inbox, classify
what lands in it, route it correctly" — the single most common
real-world agent pattern in production right now (document routing for
property management, logistics, and back-office finance teams). You
can point this at a real small business's invoice/contract folder
today and it does real, useful work.

## Architecture

```
extraction ──> classification ──> field_extraction ──(retry loop)──> routing ──> [human_review?] ──> persist
```

- **`state.py`** — shared `DocumentState`
- **`extraction.py`** — real file-to-text extraction, confidence = fraction of pages with real extractable text
- **`classifier.py`** — real `ChatOpenAI` structured-output classification + field extraction (Pydantic)
- **`graph.py`** — LangGraph pipeline: persistence, genuine confidence-based retry loop, human-review interrupt for contracts and low-confidence docs
- **`crew_variant.py`** — same workflow, crewAI hierarchical-process implementation
- **`memory.py`** — real JSON-file-backed vendor memory, durable across restarts
- **`watcher.py`** — real filesystem watcher (`watchdog`) that turns this from a script into a running system
- **`evals.py`** — runs the real graph against 3 real sample documents with human-assigned labels
- **`a2a_server.py`** — FastAPI service with an A2A Agent Card, file-upload task submission, and human-approval resume

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env   # add your real OPENAI_API_KEY

python graph.py ./sample_documents/invoice_acme_042.txt   # one document, end to end
python evals.py                                            # real eval run (costs a few cents in API calls)
python watcher.py                                           # start the live folder watcher
uvicorn a2a_server:app --reload                              # expose as an A2A service
```

## Honest scope notes (not gaps — deliberate boundaries)

- **PII/PHI:** invoices/contracts carry business data, not protected
  health information, so this sidesteps the HIPAA/BAA blocker the
  earlier claims-triage version hit. If you route real client
  documents through this, still treat vendor names and contract terms
  as confidential — don't commit `intake_memory_store/` to a public repo.
- **Cost control:** every classification/extraction call hits the
  OpenAI API. `classifier.py` truncates input to 8000 chars per call to
  cap token spend — raise or lower this deliberately as you scale.
- **Confidence threshold (0.7 in `graph.py`)** is a starting point, not
  a tuned number — recalibrate it against your own eval results before
  trusting it in production.
