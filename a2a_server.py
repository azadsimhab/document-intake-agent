"""
Exposes the document intake agent as an A2A-discoverable service.
Same pattern as the claims-triage version, adapted to file-based
document submission (multipart upload) instead of JSON claim data.

Run:
    uvicorn a2a_server:app --reload
"""
import os
import shutil
import uuid
from fastapi import FastAPI, UploadFile, File
from graph import build_graph

app = FastAPI(title="Document Intake Agent (A2A)")
graph = build_graph()
TASKS: dict = {}
UPLOAD_DIR = "./a2a_uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

AGENT_CARD = {
    "name": "document-intake-agent",
    "description": "Classifies and routes business documents (invoices, contracts) with human-in-the-loop review for low-confidence or contract cases.",
    "version": "0.1.0",
    "capabilities": {"streaming": False, "human_in_the_loop": True},
    "skills": [
        {"id": "intake_document", "description": "Upload a document; returns classification, extracted fields, and routing decision."}
    ],
}


@app.get("/.well-known/agent.json")
def agent_card():
    return AGENT_CARD


@app.post("/tasks")
async def submit_task(file: UploadFile = File(...)):
    task_id = str(uuid.uuid4())
    doc_id = file.filename
    file_path = os.path.join(UPLOAD_DIR, f"{task_id}_{doc_id}")

    with open(file_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    thread = {"configurable": {"thread_id": task_id}}
    graph.invoke(
        {
            "doc_id": doc_id,
            "file_path": file_path,
            "revision_number": 0,
            "max_revisions": 2,
            "history": [],
        },
        thread,
    )
    snapshot = graph.get_state(thread)
    status = "input-required" if snapshot.next else "completed"

    TASKS[task_id] = {"thread": thread, "status": status, "state": snapshot.values}
    return {"task_id": task_id, "status": status}


@app.get("/tasks/{task_id}")
def get_task(task_id: str):
    task = TASKS.get(task_id)
    if not task:
        return {"error": "task not found"}
    return {
        "task_id": task_id,
        "status": task["status"],
        "doc_type": task["state"].get("doc_type"),
        "route_destination": task["state"].get("route_destination"),
        "structured_fields": task["state"].get("structured_fields"),
    }


@app.post("/tasks/{task_id}/approve")
def approve_task(task_id: str):
    task = TASKS.get(task_id)
    if not task:
        return {"error": "task not found"}
    for _ in graph.stream(None, task["thread"]):
        pass
    snapshot = graph.get_state(task["thread"])
    task["status"] = "completed"
    task["state"] = snapshot.values
    return {"task_id": task_id, "status": "completed",
            "route_destination": snapshot.values.get("route_destination")}
