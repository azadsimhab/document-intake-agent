"""
Real folder watcher -- this is what makes it a *system* rather than a
script you run by hand. Drops a file into ./incoming/ and it flows
through the whole graph automatically.

pip install watchdog

Run:
    python watcher.py
Then drop a .pdf/.docx/.txt into ./incoming/
"""
import os
import shutil
import time
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from graph import build_graph

INCOMING_DIR = "./incoming"
PROCESSED_DIR = "./processed"
os.makedirs(INCOMING_DIR, exist_ok=True)
os.makedirs(PROCESSED_DIR, exist_ok=True)

graph = build_graph()


class IntakeHandler(FileSystemEventHandler):
    def on_created(self, event):
        if event.is_directory:
            return
        file_path = event.src_path
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in (".pdf", ".docx", ".txt", ".md"):
            return

        # small delay so the file finishes writing to disk before we read it
        time.sleep(1)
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
                print(f"[watcher] {doc_id}: awaiting human review "
                      f"(route={snapshot.values.get('route_destination')})")
            else:
                print(f"[watcher] {doc_id}: DONE -> "
                      f"{snapshot.values.get('route_destination')}")

            shutil.move(file_path, os.path.join(PROCESSED_DIR, doc_id))
        except Exception as e:
            print(f"[watcher] {doc_id}: ERROR -> {e}")


if __name__ == "__main__":
    handler = IntakeHandler()
    observer = Observer()
    observer.schedule(handler, INCOMING_DIR, recursive=False)
    observer.start()
    print(f"[watcher] Watching {INCOMING_DIR}/ for new documents. Ctrl+C to stop.")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
    observer.join()
