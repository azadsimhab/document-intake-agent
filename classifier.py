"""
Real LLM classification and structured field extraction -- no mocked
tools. Uses Gemini's structured-output binding via ChatGoogleGenerativeAI, the exact pattern
from your Functions/Tools/Agents course and L5's Pydantic output_json.

Requires GOOGLE_API_KEY in the environment (see .env.example). This
file makes a real API call every time it runs -- that's the point.
"""
from typing import Literal, Optional
import os
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage

load_dotenv()  # must run before the model reads GOOGLE_API_KEY from the environment

model = ChatGoogleGenerativeAI(
    model="gemini-2.5-flash",
    temperature=0,
    google_api_key=os.getenv("GOOGLE_API_KEY"),
)


class DocClassification(BaseModel):
    doc_type: Literal["invoice", "contract", "unknown"]
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str


class InvoiceFields(BaseModel):
    vendor_name: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    total_amount: Optional[float] = None
    due_date: Optional[str] = None
    line_items_summary: Optional[str] = None
    extraction_confidence: float = Field(ge=0.0, le=1.0)


class ContractFields(BaseModel):
    party_names: Optional[str] = None
    effective_date: Optional[str] = None
    contract_term: Optional[str] = None
    key_obligations_summary: Optional[str] = None
    termination_clause_present: bool = False
    extraction_confidence: float = Field(ge=0.0, le=1.0)


CLASSIFY_PROMPT = """You are a document classification specialist for a \
business back-office intake system. Classify the following document \
text as exactly one of: invoice, contract, unknown. \
Be conservative: if the document doesn't clearly match, use "unknown" \
rather than guessing."""

INVOICE_EXTRACT_PROMPT = """Extract structured fields from this invoice. \
If a field is not present in the text, leave it null rather than \
inventing a value. Set extraction_confidence honestly based on how \
much of the schema you could actually fill from the text."""

CONTRACT_EXTRACT_PROMPT = """Extract structured fields from this contract. \
If a field is not present in the text, leave it null rather than \
inventing a value. Set extraction_confidence honestly based on how \
much of the schema you could actually fill from the text."""


def classify_document(text: str) -> DocClassification:
    structured_model = model.with_structured_output(DocClassification)
    return structured_model.invoke([
        SystemMessage(content=CLASSIFY_PROMPT),
        HumanMessage(content=text[:8000]),  # cap tokens for cost control
    ])


def extract_invoice_fields(text: str) -> InvoiceFields:
    structured_model = model.with_structured_output(InvoiceFields)
    return structured_model.invoke([
        SystemMessage(content=INVOICE_EXTRACT_PROMPT),
        HumanMessage(content=text[:8000]),
    ])


def extract_contract_fields(text: str) -> ContractFields:
    structured_model = model.with_structured_output(ContractFields)
    return structured_model.invoke([
        SystemMessage(content=CONTRACT_EXTRACT_PROMPT),
        HumanMessage(content=text[:8000]),
    ])
