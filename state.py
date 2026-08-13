"""
Shared state for the Document Intake & Routing Agent.
Same reducer pattern as your LangGraph courses: append-only audit trail
via a custom reducer (Lesson 5), everything else replaced on write.
"""
from typing import TypedDict, Annotated, List, Optional


def reduce_history(left: list, right: list) -> list:
    return left + right


class DocumentState(TypedDict):
    # --- input ---
    doc_id: str
    file_path: str

    # --- extraction node output ---
    raw_text: Optional[str]
    extraction_confidence: Optional[float]

    # --- classification node output ---
    doc_type: Optional[str]          # "invoice" | "contract" | "unknown"
    doc_type_confidence: Optional[float]

    # --- field-extraction node output ---
    structured_fields: Optional[dict]
    field_confidence: Optional[float]
    revision_number: int
    max_revisions: int

    # --- routing node output ---
    route_destination: Optional[str]  # "accounts_payable" | "legal_review" | "manual_review"
    needs_human_review: bool

    # --- cross-cutting ---
    history: Annotated[List[dict], reduce_history]
