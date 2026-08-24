# Document Intake & Routing Agent

![Python](https://img.shields.io/badge/python-3.12-blue) ![LangGraph](https://img.shields.io/badge/LangGraph-agent%20orchestration-purple) ![License](https://img.shields.io/badge/license-MIT-green)

A production-real agent system that watches for incoming business
documents (invoices, contracts), extracts and classifies them, pulls
structured fields, and routes them to the right destination — with a
human-in-the-loop checkpoint for anything uncertain.

**Nothing in this pipeline is mocked.** Extraction reads real PDF/DOCX/
text files (`pdfplumber` / `python-docx`). Classification and field
extraction make real LLM calls with Pydantic structured outputs. The
watcher monitors a real filesystem folder. The only thing you need to
supply is your own `GOOGLE_API_KEY` (Gemini) and real documents to feed it.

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
- **`classifier.py`** — real Gemini (`ChatGoogleGenerativeAI`) structured-output classification + field extraction (Pydantic)
- **`graph.py`** — LangGraph pipeline: persistence, genuine confidence-based retry loop, human-review interrupt for contracts and low-confidence docs
- **`crew_variant.py`** — same workflow, crewAI hierarchical-process implementation
- **`memory.py`** — real JSON-file-backed vendor memory, durable across restarts
- **`watcher.py`** — real filesystem watcher (`watchdog`) that turns this from a script into a running system
- **`evals.py`** — runs the real graph against 3 real sample documents with human-assigned labels
- **`a2a_server.py`** — FastAPI service with an A2A Agent Card, file-upload task submission, and human-approval resume

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env   # add your real GOOGLE_API_KEY

python graph.py ./sample_documents/invoice_acme_042.txt   # one document, end to end
python evals.py                                            # real eval run (costs a few cents in API calls)
python watcher.py                                           # start the live folder watcher
uvicorn a2a_server:app --reload                              # expose as an A2A service
```

## Real bugs found and fixed during testing

This system wasn't just written once and left — it was actually run
against real documents repeatedly, and three genuine production-shaped
bugs turned up and got fixed along the way. Documenting them here
rather than burying them, because finding this class of bug is the
actual skill:

1. **Vendor memory fragmentation from non-deterministic LLM output.**
   `memory.py` originally used an LLM-extracted `party_names` string
   directly as a storage key. Since an LLM can phrase the same fact
   differently between runs ("A and B" vs. "A, B"), the same
   counterparty silently fragmented across multiple memory files.
   Fixed with `normalize_vendor_key()` — lowercase, strip punctuation,
   split and sort multi-party names before using as a key.

2. **Silent failure: paused-for-review documents looked identical to
   completed ones.** `watcher.py` originally moved every processed
   file into `./processed/` unconditionally, even when the LangGraph
   thread had actually paused at the `human_review` interrupt. A
   contract awaiting approval was indistinguishable from a finished
   one at the filesystem level. Fixed with a dedicated
   `./pending_review/` folder and an explicit `./approved/`
   resume mechanism.

3. **Checkpointer state didn't survive a process restart.** The graph
   originally used LangGraph's `InMemorySaver`, so a watcher restart
   silently lost any thread paused at human review. Fixed by swapping
   to a disk-backed `SqliteSaver`, then verified with an actual
   process kill-and-restart test — not just assumed to work.

## Honest scope notes (not gaps — deliberate boundaries)

- **PII/PHI:** invoices/contracts carry business data, not protected
  health information, so this sidesteps the HIPAA/BAA blocker the
  earlier claims-triage version hit. If you route real client
  documents through this, still treat vendor names and contract terms
  as confidential — don't commit `intake_memory_store/` to a public repo.
- **Cost control:** every classification/extraction call hits the
  Gemini API. `classifier.py` truncates input to 8000 chars per call to
  cap token spend — raise or lower this deliberately as you scale.
- **Confidence threshold (0.7 in `graph.py`)** is a starting point, not
  a tuned number — recalibrate it against your own eval results before
  trusting it in production.
