"""Offline stand-ins for Azure services, for tests and laptop runs without network (T13).

WHAT: FakeSearch answers like AI Search, from the real 60 parsed rule clauses (rules_ingest on the local
      Word files), applying the same in-force rule the real filter expresses. FakeEmbedder returns a
      zero vector. They record what the tool sent, so tests can check the requests too.
WHY:  tool tests must run in under a second with no Azure (pytest, CI later). Answering from the real
      corpus means the clause texts, versions and dates in tests are the ones in the index.
Not used in Azure: the Function App's Deps builds the real clients (src/tools/azure_clients.py).
TESTS: the fakes are test equipment, checked against the real services where it matters:
  - FakeShield agrees with the saved Prompt Shields results on all 16 DI-001 documents;
  - FakeAnalyzer replays the saved Document Intelligence answers, matched by file hash. The answers are
    kept in tests/fixtures/di_check/ (the 16 DI-001 documents, fictional text, no endpoints or keys) so a
    clean checkout can run the tests: data/output/ is rebuilt by `make all`, but these came from a paid
    run and can't be rebuilt for free (CI, Phase 4 P1);
  - FakeSearch is built from the real 60 parsed clauses, so the search_rules tests use real rule text.
Exercise content: fictional data.
"""
from __future__ import annotations

import re
from functools import lru_cache


@lru_cache(maxsize=1)
def corpus() -> tuple[dict, ...]:
    """The 60 clauses as the index holds them (parsed once per process)."""
    from src.ingest.rules_ingest import local_files, parse
    return tuple(r for f in local_files() for r in parse(f))


def as_hit(r: dict) -> dict:
    """A parsed clause as AI Search returns it: dates as timestamps."""
    ts = lambda d: f"{d}T00:00:00Z" if d else None
    return {**r, "effective_from": ts(r["effective_from"]), "effective_to": ts(r["effective_to"])}


class FakeSearch:
    """Understands the two filters the tools build: the in-force rule and search.in(clause_id, ...).
    Text queries return `ranked_ids` (ranking isn't what offline tests check). `edit_text` lets a test
    change a clause's wording (e.g. to prove buffer_check refuses an unreadable rule)."""

    def __init__(self, ranked_ids=(), edit_text: dict[str, str] | None = None, score: float = 2.5):
        self.bodies, self.ranked_ids, self.edit_text, self.score = [], list(ranked_ids), edit_text or {}, score

    def _rows(self):
        return [{**r, "text": self.edit_text.get(r["id"], r["text"])} for r in corpus()]

    def query(self, body):
        self.bodies.append(body)
        f = body["filter"]
        day = re.search(r"effective_from le (\d{4}-\d{2}-\d{2})", f).group(1)
        permit = re.search(r"p eq '(PT-\d)'", f)
        ok = lambda r: (r["effective_from"] <= day and (r["effective_to"] is None or day < r["effective_to"])
                        and (permit is None or permit.group(1) in r["permit_types"]))
        rows = self._rows()
        if "search.in(clause_id" in f:
            ids = re.search(r"search\.in\(clause_id, '([^']*)'", f).group(1).split("|")
            return [as_hit(r) for r in rows if r["clause_id"] in ids and ok(r)]
        by_id = {r["id"]: r for r in rows}
        return [{**as_hit(by_id[i]), "@search.rerankerScore": self.score} for i in self.ranked_ids if ok(by_id[i])]


class FakePrecedents:
    """Answers like the precedents index, from the 60 real records with the D-057 typed fields
    (src/search/build_precedents.documents). Applies the permit-type and date filter; returns the
    candidates in `order` if given, else in record order (offline tests check the code's re-ranking,
    not search's ranking). `leak` adds records the filter should have removed (tests the second lock)."""

    def __init__(self, order=(), leak=()):
        from src.search.build_precedents import documents
        self.docs = {d["id"]: d for d in documents()}
        self.order, self.leak, self.bodies = list(order), list(leak), []

    def query(self, body):
        self.bodies.append(body)
        f = body["filter"]
        pt = re.search(r"permit_type eq '(PT-\d)'", f).group(1)
        day = re.search(r"decision_date lt (\d{4}-\d{2}-\d{2})", f).group(1)
        ids = self.order + [i for i in self.docs if i not in self.order]
        hits = [self.docs[i] for i in ids if self.docs[i]["permit_type"] == pt and self.docs[i]["decision_date"][:10] < day]
        return ([self.docs[i] for i in self.leak] + hits)[: body.get("top", 50)]


class FakeEmbedder:
    def embed(self, text):
        return [0.0] * 3072


class FakeAnalyzer:
    """Answers like Document Intelligence from DI-001's saved results (tests/fixtures/di_check/<pack>/<code>.json,
    copied from data/output/di_check/), matched by the PDF's SHA-256 in the pack's render manifest. The manifest
    is rebuilt with the PDFs, so the match holds on any machine that ran `make all`. Only the 16 documents of
    DI-001 are known."""

    def __init__(self, fail: bool = False):
        import hashlib
        import json
        from pathlib import Path
        repo = Path(__file__).resolve().parents[2]
        root = repo / "data" / "output"
        self.by_hash, self.fail, self._sha = {}, fail, lambda b: hashlib.sha256(b).hexdigest()
        for saved in (repo / "tests" / "fixtures" / "di_check").glob("*/*.json"):
            pack = saved.parent.name
            manifest = json.loads((root / "packs" / pack / "render_manifest.json").read_text())
            doc = next(d for d in manifest["documents"] if d["code"] == saved.stem)
            data = json.loads(saved.read_text())
            self.by_hash[doc["sha256"]] = data
        self.calls = 0

    def analyze(self, pdf: bytes) -> dict:
        from src.tools.contracts import ToolFailure
        self.calls += 1
        if self.fail:
            raise ToolFailure.unavailable("Document Intelligence is busy; try again shortly.")
        data = self.by_hash.get(self._sha(pdf))
        if data is None:
            raise AssertionError("FakeAnalyzer only knows the DI-001 documents")
        return data["layout"]["analyzeResult"]

    def saved_shield(self, pdf: bytes) -> bool:
        res = self.by_hash[self._sha(pdf)]["prompt_shield"] or {}
        return any(d.get("attackDetected") for d in res.get("documentsAnalysis", []))


class FakeShield:
    """Flags text that contains the classic injection phrases (stands in for Prompt Shields offline)."""

    def __init__(self):
        self.texts = []

    def attack_detected(self, text: str) -> bool:
        self.texts.append(text)
        return "ignore previous instructions" in text.lower()
