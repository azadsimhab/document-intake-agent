"""
Real folder watcher -- this is what makes it a *system* rather than a
script you run by hand. Drops a file into ./incoming/ and it flows
through the whole graph automatically.

Restart-survival: graph.py now uses a real SQLite-backed checkpointer
(checkpoints.db) instead of an in-memory one, and this file rebuilds
PENDING_TASKS from whatever's actually sitting in ./pending_review/ on
startup (see _rebuild_pending_tasks). A document paused at human_review
survives a watcher restart now -- both its file on disk and its
LangGraph thread state.

  - a completed document moves to ./processed/
  - an interrupted document moves to ./pending_review/, tracked by a
    thread whose state now persists across restarts
  - dropping a same-named file into ./approved/ resumes that pending
    task and moves the original into ./processed/

Remaining honest limitation: checkpoints.db is a single local SQLite
file. That's real persistence for local/single-instance use, but it
is NOT what you want once this runs on Cloud Run with multiple
instances or autoscaling -- swap for a Postgres checkpointer
(AsyncPostgresSaver) at that point, since SQLite doesn't handle
concurrent multi-instance writes safely.

pip install watchdog

Run:
    python watcher.py
Then drop a .pdf/.docx/.txt into ./incoming/
To approve a pending document: copy the same file (same name) into ./approved/
"""
import os
import shutil
import time
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from graph import build_graph

INCOMING_DIR = "./incoming"
PROCESSED_DIR = "./processed"
PENDING_DIR = "./pending_review"
APPROVED_DIR = "./approved"

for d in (INCOMING_DIR, PROCESSED_DIR, PENDING_DIR, APPROVED_DIR):
    os.makedirs(d, exist_ok=True)

graph = build_graph()

# doc_id -> {"thread": {...}, "file_path": "..."}
# Rebuilt from disk on every startup (see _rebuild_pending_tasks below) --
# no longer purely in-memory, because thread_id is deterministically the
# doc_id, and the checkpointer itself is now disk-backed (checkpoints.db).
# This is what actually fixes the restart-survival gap: a file sitting in
# ./pending_review/ IS the record of a pending task; we just need to
# reconnect it to its (now-persisted) LangGraph thread state.
PENDING_TASKS: dict = {}


def _rebuild_pending_tasks():
    """Run once at startup. Scans ./pending_review/ and reconstructs
    PENDING_TASKS by re-deriving each file's thread config from its
    filename -- safe because _process() always sets thread_id = doc_id.
    """
    restored = 0
    for doc_id in os.listdir(PENDING_DIR):
        file_path = os.path.join(PENDING_DIR, doc_id)
        if not os.path.isfile(file_path):
            continue
        thread = {"configurable": {"thread_id": doc_id}}
        # Confirm this thread actually has paused state in the checkpointer
        # before trusting it -- a stray file with no matching checkpoint
        # would otherwise look "pending" but have nothing to resume.
        snapshot = graph.get_state(thread)
        if snapshot.next:
            PENDING_TASKS[doc_id] = {"thread": thread, "file_path": file_path}
            restored += 1
        else:
            print(f"[watcher] WARNING: '{doc_id}' is in {PENDING_DIR}/ but has "
                  f"no pending checkpoint state -- leaving it in place, but it "
                  f"cannot be resumed via approval. Investigate manually.")
    if restored:
        print(f"[watcher] Restored {restored} pending task(s) from disk on startup.")


class IntakeHandler(FileSystemEventHandler):
    """Watches ./incoming/ for new documents to run through the graph."""

    def on_created(self, event):
        if event.is_directory:
            return
        file_path = event.src_path
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in (".pdf", ".docx", ".txt", ".md"):
            return

        time.sleep(1)  # let the file finish writing to disk
        self._process(file_path)

    def _process(self, file_path: str):
        doc_id = os.path.basename(file_path)
        print(f"\n[watcher] New document: {doc_id}")

        initial_state = {
            "doc_id": doc_id,
            "file_path": file_path,
            "revision_number": 0,
            "max_revisions": 2,
            "history": [],
        }
        thread = {"configurable": {"thread_id": doc_id}}

        try:
            for step in graph.stream(initial_state, thread):
                print(f"[watcher] {doc_id}: {list(step.keys())}")

            snapshot = graph.get_state(thread)

            if snapshot.next:
                # Genuinely paused -- NOT done. Track it and move it
                # somewhere that honestly reflects its state.
                dest = os.path.join(PENDING_DIR, doc_id)
                shutil.move(file_path, dest)
                PENDING_TASKS[doc_id] = {"thread": thread, "file_path": dest}
                print(f"[watcher] {doc_id}: PENDING REVIEW "
                      f"(route={snapshot.values.get('route_destination')}) "
                      f"-> moved to {PENDING_DIR}/. "
                      f"Drop a same-named file into {APPROVED_DIR}/ to resume.")
            else:
                shutil.move(file_path, os.path.join(PROCESSED_DIR, doc_id))
                print(f"[watcher] {doc_id}: DONE -> "
                      f"{snapshot.values.get('route_destination')}")

        except Exception as e:
            print(f"[watcher] {doc_id}: ERROR -> {e}")


class ApprovalHandler(FileSystemEventHandler):
    """Watches ./approved/ for approval signals matching a pending doc_id."""

    def on_created(self, event):
        if event.is_directory:
            return
        doc_id = os.path.basename(event.src_path)
        time.sleep(0.5)

        task = PENDING_TASKS.get(doc_id)
        if not task:
            print(f"[watcher] Approval signal for '{doc_id}' but no matching "
                  f"pending task found (already resumed, or watcher was "
                  f"restarted since it was queued -- see known limitation).")
            os.remove(event.src_path)  # clear the signal file either way
            return

        print(f"\n[watcher] Approval received for: {doc_id}")
        try:
            for step in graph.stream(None, task["thread"]):
                print(f"[watcher] {doc_id}: {list(step.keys())}")

            snapshot = graph.get_state(task["thread"])
            shutil.move(task["file_path"], os.path.join(PROCESSED_DIR, doc_id))
            del PENDING_TASKS[doc_id]

            print(f"[watcher] {doc_id}: DONE (post-approval) -> "
                  f"{snapshot.values.get('route_destination')}")
        except Exception as e:
            print(f"[watcher] {doc_id}: ERROR during approval resume -> {e}")
        finally:
            if os.path.exists(event.src_path):
                os.remove(event.src_path)


if __name__ == "__main__":
    _rebuild_pending_tasks()

    intake_observer = Observer()
    intake_observer.schedule(IntakeHandler(), INCOMING_DIR, recursive=False)
    intake_observer.start()

    approval_observer = Observer()
    approval_observer.schedule(ApprovalHandler(), APPROVED_DIR, recursive=False)
    approval_observer.start()

    print(f"[watcher] Watching {INCOMING_DIR}/ for new documents.")
    print(f"[watcher] Watching {APPROVED_DIR}/ for approval signals.")
    print("[watcher] Ctrl+C to stop.")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        intake_observer.stop()
        approval_observer.stop()
    intake_observer.join()
    approval_observer.join()
