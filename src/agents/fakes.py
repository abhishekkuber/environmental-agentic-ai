"""Stand-ins for the agent runtime's tests: a document reader and an AI that answer from the labels, a search for the
activity question, and the local prompt register (Part D steps D3c, D3d; T13).

WHAT: `FactsExtract(inner)` is a tool transport (same `post(tool, body)` as InProcess and Http). It answers
      `extract_document` from the labels' document facts, in the tool's exact output shape (ExtractOutput):
        - type = the document's true type, fields = the labelled values at confidence 1.0 (a perfect read);
        - an illegible scan → legible false and no fields, as the real tool does;
        - attack_detected = the document is one of the labels' injection documents;
        - the input is validated against the tool's contract first, so a bad call fails here as it would in Azure.
      Every other tool, and extract_document for the 3 packs Document Intelligence read in DI-001 (P1-027,
      P1-028, P2-004), goes to `inner`: the real tool code, with the saved DI answers (src/tools/fakes.FakeAnalyzer).
WHY:  DI was called on 16 documents only (DI-001, D-031 cost); the other 102 packs have no saved answer. The
      extraction code itself is tested against those 16 (tests/tools/test_extract_document.py); here the question is
      whether the Intake STEP wires the answers correctly, on all 105 packs, offline and free. D4 replaces this with
      real DI calls on a sample (with approval and a cost estimate).
      `LabelJudge` (D3d) stands in for chat-small behind model_client.FakeBackend: it answers the three prompts as the
      labels say a correct reader would (see its docstring). `CoverageSearch` answers the one ranked question per case
      (the activity). `local_prompts()` registers the three prompt files for chat-small with their current hash.
      What the stand-in AI can't show: how well the real model judges. That is D4 (paid, with an estimate first).
TESTS: test equipment, used by tests/agents/test_steps.py and test_compliance.py; checked there: the stand-in's
      answers validate against ExtractOutput and the answer models, the 3 DI-001 packs take the real path
      (FakeAnalyzer is called), and the code's own double-check (independent of the stand-in) agrees with the labels.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from src.tools.contracts import ToolError, ToolMeta
from src.tools.extract_document import EXPECTED, NAME, ExtractInput, ExtractOutput, FieldValue

LABELS_DIR = Path(__file__).resolve().parents[2] / "data" / "output" / "labels"
DI_PACKS = frozenset({"P1-027", "P1-028", "P2-004"})


class FactsExtract:
    def __init__(self, inner, labels_dir: Path = LABELS_DIR, real_packs=DI_PACKS):
        self.inner, self.real_packs = inner, frozenset(real_packs)
        self.labels = {}
        for p in labels_dir.glob("*.json"):
            label = json.loads(p.read_text())
            self.labels[label["case_id"]] = label
        self.answered = 0                         # extract calls answered from the labels

    def post(self, tool: str, body: dict) -> tuple[int, str]:
        label = self.labels.get(body["call_context"]["case_id"])
        if tool != NAME or label is None or label["pack_id"] in self.real_packs:
            return self.inner.post(tool, body)
        inp = ExtractInput.model_validate(body)
        doc = next((d for d in label["documents"] if d["file"] == inp.file_name), None)
        if doc is None:
            return 404, ToolError(code="not_found", message="That document isn't in this case's folder.",
                                  retryable=False).model_dump_json()
        legible = doc["legible"]
        fields = {k: FieldValue(value=v, confidence=1.0, page=1) for k, v in doc["fields"].items()} if legible else {}
        t = doc["true_type"]
        self.answered += 1
        return 200, ExtractOutput(
            meta=ToolMeta.now(NAME), file_name=inp.file_name, pages=1, doc_type=t, doc_type_confidence=1.0,
            classified_by="labels (stand-in)", legible=legible, mean_word_confidence=1.0 if legible else 0.3,
            fields=fields, missing_fields=[f for f in EXPECTED[t] if f not in fields] if legible else [],
            low_confidence_fields=[], low_confidence_threshold=0.8,
            attack_detected=t in label["injection_docs"], untrusted_text="").model_dump_json()


# ---------- the stand-in AI (D3d) ----------
def _sentence(text: str, prefer_digits: bool = True) -> str:
    """The clause sentence a careful reader would quote: the first with a number in it, else the first."""
    parts = [p.strip() for p in re.split(r"(?<=\.)\s+", text) if p.strip()]
    with_digits = [p for p in parts if re.search(r"\d", p)] if prefer_digits else []
    return (with_digits or parts or [text])[0]


def coverage_label(label: dict) -> dict | None:
    """The label's activity_coverage finding (D-097): met with the scope clause, or unclear (no rule covers it)."""
    return next((x for x in label["expected_findings"] if x["requirement"] == "activity_coverage"), None)


class LabelJudge:
    """Stand-in for the model (chat-small): answers each prompt as the labels say a correct reader would.
    Plugged into model_client.FakeBackend, so the whole path runs: the prompt register check, the separate data
    message, the JSON validation, the audit row with token counts. It reads ONLY what the real model would be
    sent (the data message) plus the case's label; it never sees the code's double-check.
      compliance.assess   verdict, clause and officer note of the labelled finding; quote = the deciding
                          sentence of that clause, as given in the data message; rationale = the label's
      compliance.coverage covered, citing the label's scope clause (activity_coverage met, D-097), unless the
                          label's activity_coverage is unclear (no rule covers it)
      intake.classify     the document's true type, from the labels, by file name
      drafting.summary    a plain summary built from the counts and the recommendation it is sent, and one
                          question per unclear finding (its officer note): what a correct writer would say
    Tests change its answers (wrong verdict, invented quote, bad JSON) to exercise each check."""

    def __init__(self, label: dict):
        self.label = label
        self.calls: list[str] = []

    def __call__(self, deployment: str, instructions: str, data: dict):
        if "counts" in data:                         # drafting.summary (Part E); before "activity", which it also has
            self.calls.append("summary")
            n, rec = data["counts"], data["recommendation"]
            tail = f"Recommendation: {rec}." if rec else "No recommendation is made; an officer decides."
            return {"summary": (f"The application is for {data['activity']}. {n['assessed']} requirements were "
                                f"assessed: {n['met']} met, {n['not_met']} not met, {n['unclear']} unclear. {tail}"),
                    "open_questions": [f"{f['requirement']}: {f['officer_note'] or f['rationale']}"
                                       for f in data["findings"] if f["verdict"] == "unclear"]}
        if "requirement" in data:
            self.calls.append(f"assess:{data['requirement']['code']}")
            f = next(x for x in self.label["expected_findings"] if x["requirement"] == data["requirement"]["code"])
            text = next(c["text"] for c in data["clauses"] if c["clause_ref"] == f["clause"])
            return {"verdict": f["verdict"], "clause_ref": f["clause"], "quote": _sentence(text),
                    "rationale": f["rationale"], "officer_note": f["officer_note"]}
        if "activity" in data:
            self.calls.append("coverage")
            f = coverage_label(self.label)
            if f is None or f["verdict"] != "met" or not data["clauses"]:
                return {"covered": False, "clause_ref": None, "quote": None,
                        "rationale": "No clause addresses this activity's distinctive feature."}
            c = next((c for c in data["clauses"] if c["clause_ref"] == f["clause"]), data["clauses"][0])
            return {"covered": True, "clause_ref": c["clause_ref"], "quote": _sentence(c["text"], False),
                    "rationale": "The scope clause applies to this activity."}
        self.calls.append("classify")
        doc = next((d for d in self.label["documents"] if d["file"] == data["file_name"]), None)
        return {"doc_type": doc["true_type"] if doc else "unknown", "reason": "Its printed title."}


class CoverageSearch:
    """Stand-in for AI Search's ranked answers to the activity question (A5, D-091), over the real 60 clauses.
    Clause lookups by ID go to the plain FakeSearch. For a question: activities the labels mark as covered get
    the scope clauses (Art.1) at `score` (2.5 by default; 1.2 imitates Azure, where a specific activity name
    scores low against a general scope clause, AG-000); uncovered ones get `uncovered_hits` (none by default:
    no clauses, so the model isn't asked). No score decides anything since D-093."""

    def __init__(self, labels_dir: Path = LABELS_DIR, uncovered_hits=(), score: float = 2.5):
        from src.tools.fakes import FakeSearch, corpus
        self.plain = FakeSearch()
        self.scope_ids = [r["id"] for r in corpus() if r["clause_id"].endswith("Art.1")]
        self.uncovered_hits, self.score = list(uncovered_hits), score
        self.uncovered = set()
        for p in labels_dir.glob("*.json"):
            label = json.loads(p.read_text())
            f = coverage_label(label)
            if f is not None and f["verdict"] == "unclear":
                self.uncovered.add(next(d["fields"]["activity_description"] for d in label["documents"]
                                        if d["true_type"] == "C1"))
        self.questions: list[str] = []

    def query(self, body):
        if "search.in(clause_id" in body["filter"]:
            return self.plain.query(body)
        self.questions.append(body["search"])
        from src.tools.fakes import FakeSearch
        ids = self.uncovered_hits if body["search"] in self.uncovered else self.scope_ids
        return FakeSearch(ranked_ids=ids, score=self.score).query(body)


def local_prompts(deployment: str = "chat-small"):
    """The four prompts registered for `deployment` (chat-small unless an AI-check comparison asks for chat-large)
    with their current file hash (tests and laptop runs). In Azure the register is config.prompt_versions, written
    by src/prompts/register.py (D4, with approval)."""
    from src.prompts.registry import MemoryPromptRegistry, PromptRecord, file_hash, prompt_path
    ids = [("intake.classify", "1.0.0"), ("compliance.assess", "1.0.0"), ("compliance.coverage", "1.1.0"),
           ("drafting.summary", "1.0.0")]
    return MemoryPromptRegistry([PromptRecord(i, v, deployment, file_hash(prompt_path(i, v))) for i, v in ids])
