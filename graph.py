"""
Document Intake & Routing Agent -- LangGraph implementation.

Pattern lineage:
  - StateGraph + persistence (SqliteSaver)      -> Lessons 2, 4
  - interrupt_before human review                -> Lesson 5
  - retry loop on low-confidence extraction       -> Lesson 6 (should_continue)
  - LangMem-shaped vendor memory                  -> Long-Term Agentic Memory course

No mocked tools: extraction.py reads real files, classifier.py makes
real LLM calls. Requires OPENAI_API_KEY in the environment.

Run:
    python graph.py ./sample_documents/invoice_acme_042.txt
"""
import sys
import sqlite3
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.sqlite import SqliteSaver

from state import DocumentState
from extraction import extract_text
from classifier import classify_document, extract_invoice_fields, extract_contract_fields
from memory import DocumentMemoryStore, recall_vendor_context

store = DocumentMemoryStore()

CONFIDENCE_THRESHOLD = 0.7


def extraction_node(state: DocumentState) -> dict:
    text, confidence = extract_text(state["file_path"])
    return {
        "raw_text": text,
        "extraction_confidence": confidence,
        "history": [{"node": "extraction", "confidence": confidence, "chars": len(text)}],
    }


def classification_node(state: DocumentState) -> dict:
    result = classify_document(state["raw_text"])
    return {
        "doc_type": result.doc_type,
        "doc_type_confidence": result.confidence,
        "history": [{"node": "classification", "doc_type": result.doc_type,
                     "confidence": result.confidence, "reasoning": result.reasoning}],
    }


def field_extraction_node(state: DocumentState) -> dict:
    revision = state.get("revision_number", 0) + 1

    if state["doc_type"] == "invoice":
        fields = extract_invoice_fields(state["raw_text"])
        confidence = fields.extraction_confidence
        structured = fields.model_dump()
    elif state["doc_type"] == "contract":
        fields = extract_contract_fields(state["raw_text"])
        confidence = fields.extraction_confidence
        structured = fields.model_dump()
    else:
        structured, confidence = {}, 0.0

    return {
        "structured_fields": structured,
        "field_confidence": confidence,
        "revision_number": revision,
        "history": [{"node": "field_extraction", "attempt": revision, "confidence": confidence}],
    }


def should_retry_extraction(state: DocumentState) -> str:
    """Genuine retry-until-confident loop -- same should_continue shape
    as Lesson 6, applied to a real confidence score, not a fixture."""
    if state["field_confidence"] >= CONFIDENCE_THRESHOLD:
        return "routing"
    if state["revision_number"] >= state["max_revisions"]:
        return "routing"  # exhausted retries -> route to manual review, not silently accept
    return "field_extraction"


def routing_node(state: DocumentState) -> dict:
    vendor = state["structured_fields"].get("vendor_name") or state["structured_fields"].get("party_names")
    context = recall_vendor_context(store, vendor) if vendor else "No vendor context."

    low_confidence = state["field_confidence"] < CONFIDENCE_THRESHOLD
    doc_type = state["doc_type"]

    if doc_type == "unknown" or low_confidence:
        destination, needs_review = "manual_review", True
    elif doc_type == "invoice":
        destination, needs_review = "accounts_payable", False
    elif doc_type == "contract":
        destination, needs_review = "legal_review", True  # contracts always get a human look
    else:
        destination, needs_review = "manual_review", True

    return {
        "route_destination": destination,
        "needs_human_review": needs_review,
        "history": [{"node": "routing", "destination": destination, "vendor_context": context}],
    }


def human_review_node(state: DocumentState) -> dict:
    """Interrupt point. A real reviewer calls graph.update_state(...)
    here before the graph resumes -- exactly Lesson 5's pattern."""
    return {"history": [{"node": "human_review", "note": "awaiting reviewer approval"}]}


def persist_node(state: DocumentState) -> dict:
    vendor = state["structured_fields"].get("vendor_name") or state["structured_fields"].get("party_names")
    if vendor:
        store.put(vendor, {
            "doc_id": state["doc_id"],
            "doc_type": state["doc_type"],
            "route_destination": state["route_destination"],
        })
    return {"history": [{"node": "persist", "status": "saved"}]}


def route_after_routing(state: DocumentState) -> str:
    return "human_review" if state["needs_human_review"] else "persist"


def build_graph():
    builder = StateGraph(DocumentState)

    builder.add_node("extraction", extraction_node)
    builder.add_node("classification", classification_node)
    builder.add_node("field_extraction", field_extraction_node)
    builder.add_node("routing", routing_node)
    builder.add_node("human_review", human_review_node)
    builder.add_node("persist", persist_node)

    builder.set_entry_point("extraction")
    builder.add_edge("extraction", "classification")
    builder.add_edge("classification", "field_extraction")

    builder.add_conditional_edges(
        "field_extraction",
        should_retry_extraction,
        {"field_extraction": "field_extraction", "routing": "routing"},
    )
    builder.add_conditional_edges(
        "routing",
        route_after_routing,
        {"human_review": "human_review", "persist": "persist"},
    )
    builder.add_edge("human_review", "persist")
    builder.add_edge("persist", END)

    # A real, disk-backed checkpointer -- thread state (including any
    # paused-at-interrupt state) now survives a process restart, unlike
    # InMemorySaver. check_same_thread=False because watchdog's file
    # events in watcher.py fire from a different thread than the main
    # one that created this connection.
    conn = sqlite3.connect("checkpoints.db", check_same_thread=False)
    memory = SqliteSaver(conn)
    return builder.compile(checkpointer=memory, interrupt_before=["human_review"])


if __name__ == "__main__":
    file_path = sys.argv[1] if len(sys.argv) > 1 else "./sample_documents/invoice_acme_042.txt"
    graph = build_graph()

    doc_id = file_path.split("/")[-1]
    initial_state = {
        "doc_id": doc_id,
        "file_path": file_path,
        "revision_number": 0,
        "max_revisions": 2,
        "history": [],
    }
    thread = {"configurable": {"thread_id": doc_id}}

    for step in graph.stream(initial_state, thread):
        print(step)

    snapshot = graph.get_state(thread)
    print("\nNEXT NODE (if interrupted):", snapshot.next)

    if snapshot.next:
        print("\n--- simulating reviewer approval ---")
        for step in graph.stream(None, thread):
            print(step)
