"""Stand-ins for the agent runtime's tests: a document reader that answers from the labels (Part D step D3c; T13).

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
TESTS: test equipment, used by tests/agents/test_steps.py; checked there: the stand-in's answers validate against
      ExtractOutput, and the 3 DI-001 packs take the real path (FakeAnalyzer is called).
Exercise content: fictional data.
"""
from __future__ import annotations

import json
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
