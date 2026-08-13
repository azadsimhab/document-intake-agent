"""
Eval harness -- runs the real graph (real extraction, real LLM calls)
against real sample documents with human-assigned expected labels.
This makes real API calls; it costs a small amount of money to run,
which is the honest tradeoff for "no mocked data."

Run:
    python evals.py
"""
from dataclasses import dataclass
from graph import build_graph


@dataclass
class EvalCase:
    file_path: str
    expected_doc_type: str
    expected_destination: str


TEST_SET = [
    EvalCase("./sample_documents/invoice_acme_042.txt", "invoice", "accounts_payable"),
    EvalCase("./sample_documents/msa_northwind.txt", "contract", "legal_review"),
    EvalCase("./sample_documents/meeting_notes_0722.txt", "unknown", "manual_review"),
]


def run_eval():
    graph = build_graph()
    results = []

    for case in TEST_SET:
        doc_id = case.file_path.split("/")[-1]
        state = {
            "doc_id": doc_id,
            "file_path": case.file_path,
            "revision_number": 0,
            "max_revisions": 2,
            "history": [],
        }
        thread = {"configurable": {"thread_id": f"eval-{doc_id}"}}
        graph.invoke(state, thread)
        snapshot = graph.get_state(thread)

        actual_type = snapshot.values.get("doc_type", "unknown")
        actual_dest = snapshot.values.get("route_destination", "unknown")

        results.append({
            "file": doc_id,
            "expected_type": case.expected_doc_type,
            "actual_type": actual_type,
            "type_correct": actual_type == case.expected_doc_type,
            "expected_dest": case.expected_destination,
            "actual_dest": actual_dest,
            "dest_correct": actual_dest == case.expected_destination,
        })

    type_acc = sum(r["type_correct"] for r in results) / len(results)
    dest_acc = sum(r["dest_correct"] for r in results) / len(results)

    print(f"\n=== Eval report: {len(results)} real documents ===")
    print(f"Classification accuracy: {type_acc:.0%}")
    print(f"Routing accuracy: {dest_acc:.0%}\n")
    for r in results:
        mark = "PASS" if r["type_correct"] and r["dest_correct"] else "FAIL"
        print(f"[{mark}] {r['file']}: type={r['actual_type']} "
              f"(expected {r['expected_type']}), dest={r['actual_dest']} "
              f"(expected {r['expected_dest']})")
    return results


if __name__ == "__main__":
    run_eval()
