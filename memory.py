"""
Real persistent long-term memory -- JSON-file-backed, durable across
process restarts (not an in-memory dict pretending to be a store).
Same LangMem-shaped interface as the claims-triage project, reused
because the pattern is genuinely the right one, not because it's
convenient to copy-paste.
"""
import json
import os
import re
from datetime import datetime, timezone


def normalize_vendor_key(raw_name: str) -> str:
    """Turn an LLM-extracted name into a stable lookup key.

    The bug this fixes: an LLM extracting "party_names" or "vendor_name"
    from the same document can phrase it differently between runs --
    "A and B" vs "A, B" vs "B and A" -- because free-text extraction
    isn't deterministic even when the underlying fact is identical.
    Using that raw string directly as a storage key silently fragments
    one entity's history across multiple files.

    This splits on common separators, lowercases, strips punctuation,
    and sorts the resulting tokens -- so "AntiGravity Systems and
    Northwind Retail Group" and "AntiGravity Systems, Northwind Retail
    Group" both normalize to the same key regardless of separator or
    party order.
    """
    if not raw_name:
        return "unknown"
    parts = re.split(r"\s*(?:,|&|\band\b)\s*", raw_name.strip(), flags=re.IGNORECASE)
    cleaned = []
    for part in parts:
        part = re.sub(r"[^\w\s]", "", part).strip().lower()
        part = re.sub(r"\s+", "_", part)
        if part:
            cleaned.append(part)
    return "__".join(sorted(cleaned)) or "unknown"


class DocumentMemoryStore:
    def __init__(self, root: str = "./intake_memory_store"):
        self.root = root
        os.makedirs(root, exist_ok=True)

    def _path(self, namespace: str) -> str:
        key = normalize_vendor_key(namespace)
        return os.path.join(self.root, f"{key}.json")

    def get(self, namespace: str) -> list[dict]:
        path = self._path(namespace)
        if not os.path.exists(path):
            return []
        with open(path, "r") as f:
            return json.load(f)

    def put(self, namespace: str, item: dict) -> None:
        items = self.get(namespace)
        item = {**item, "_stored_at": datetime.now(timezone.utc).isoformat()}
        items.append(item)
        with open(self._path(namespace), "w") as f:
            json.dump(items, f, indent=2)


def recall_vendor_context(store: DocumentMemoryStore, vendor_name: str, k: int = 5) -> str:
    """Recall prior documents from this vendor -- lets the routing node
    say 'this vendor's last 3 invoices all needed manual review for
    missing PO numbers' instead of starting cold each time."""
    if not vendor_name:
        return "No vendor name extracted; no history to recall."
    items = store.get(vendor_name)[-k:]
    if not items:
        return f"No prior documents on file for vendor '{vendor_name}'."
    lines = [
        f"- {i.get('doc_id', '?')} ({i.get('doc_type', '?')}): "
        f"routed to {i.get('route_destination', '?')}"
        for i in items
    ]
    return f"Prior documents for '{vendor_name}':\n" + "\n".join(lines)