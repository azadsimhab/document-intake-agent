"""
Document Intake & Routing -- crewAI implementation, same workflow as
graph.py, role-based orchestration instead of a state machine. Real
LLM calls throughout (crewAI agents call the configured OpenAI model
directly), no mocked tool responses.

pip install crewai crewai_tools
"""
import os
from crewai import Agent, Task, Crew, Process
from crewai_tools import BaseTool
from pydantic import BaseModel
from langchain_google_genai import ChatGoogleGenerativeAI

from extraction import extract_text


class RoutingDecision(BaseModel):
    doc_id: str
    doc_type: str
    route_destination: str
    confidence: float
    reasoning: str


class DocumentReaderTool(BaseTool):
    name: str = "Document Reader"
    description: str = "Reads and extracts raw text from a PDF, DOCX, or text file given its path."

    def _run(self, file_path: str) -> str:
        text, confidence = extract_text(file_path)
        return f"[extraction_confidence={confidence:.2f}]\n{text}"


document_reader_tool = DocumentReaderTool()

classifier_agent = Agent(
    role="Document Classification Specialist",
    goal="Correctly classify incoming business documents as invoice, contract, or unknown",
    backstory=(
        "You've reviewed thousands of back-office documents. You are "
        "conservative -- if a document doesn't clearly fit, you call it "
        "unknown rather than force-fitting it, because a wrong "
        "classification sends it to the wrong department."
    ),
    tools=[document_reader_tool],
    allow_delegation=False,
    verbose=True,
)

extractor_agent = Agent(
    role="Field Extraction Specialist",
    goal="Pull structured fields (vendor, amounts, dates, parties, terms) from classified documents",
    backstory=(
        "A meticulous data-entry specialist who never invents a value "
        "for a field that isn't actually in the document -- missing "
        "means null, not guessed."
    ),
    allow_delegation=False,
    verbose=True,
)

router_agent = Agent(
    role="Intake Routing Lead",
    goal="Decide the correct destination for each document and flag low-confidence cases for human review",
    backstory=(
        "You own the intake queue. Every document either goes straight "
        "to its destination department or gets flagged for a human to "
        "check -- you never let an uncertain document through silently."
    ),
    allow_delegation=True,
    verbose=True,
)

classify_task = Task(
    description="Read and classify the document at path: {file_path}",
    expected_output="Document type (invoice/contract/unknown) with confidence and reasoning.",
    agent=classifier_agent,
)

extract_task = Task(
    description="Extract structured fields relevant to the classified document type.",
    expected_output="A structured field set with an honest extraction_confidence score.",
    agent=extractor_agent,
    context=[classify_task],
)

route_task = Task(
    description=(
        "Using the classification and extracted fields, decide the "
        "routing destination: accounts_payable, legal_review, or "
        "manual_review. Contracts and low-confidence extractions "
        "always require a human in the loop."
    ),
    expected_output="A RoutingDecision with destination, confidence, and reasoning.",
    output_json=RoutingDecision,
    output_file="routing_result.json",
    context=[classify_task, extract_task],
    agent=router_agent,
)

intake_crew = Crew(
    agents=[classifier_agent, extractor_agent, router_agent],
    tasks=[classify_task, extract_task, route_task],
    manager_llm=ChatGoogleGenerativeAI(model="gemini-2.5-flash", temperature=0.7,
                                        google_api_key=os.getenv("GOOGLE_API_KEY")),
    process=Process.hierarchical,
    verbose=True,
)

if __name__ == "__main__":
    import sys
    file_path = sys.argv[1] if len(sys.argv) > 1 else "./sample_documents/invoice_acme_042.txt"
    result = intake_crew.kickoff(inputs={"file_path": file_path})
    print(result)
