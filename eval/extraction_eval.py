"""DI-002: document classification, field extraction and completeness on the 60 core packs (Phase 4 P2; brief
§3.12 Extraction; FR-1.2, FR-1.3, FR-1.5; D-058; handoff 2026-12-17-phase4-evaluation).

WHAT: `python -m eval.extraction_eval plan|run|score`
        plan   what a run would send: documents not yet saved, their pages, the cost ceiling. Nothing is called.
        run    sends each document not yet saved to Document Intelligence (`prebuilt-layout` + key-value pairs, the
               production client src/tools/document_ai.py) and its text to Prompt Shields, saves both raw answers to
               data/output/di_check/<pack>/<code>.json (git-ignored; DI-001's format, so its 16 are reused), then
               scores. Already-saved documents are never sent again.
        score  scores the saved answers only (no network, no cost). `--no-kv` replays them without the key-value
               pairs (cost experiment C5: would the cheaper layout-only call lose fields?); `--tag` names the file.
      Scoring runs `extract_document`'s own code on each saved answer (through the tool runner, as in Azure), then
      feeds the classified documents to `check_completeness` the way the agent's Intake step does (src/agents/
      intake.py: unknown types and second copies left out). Against data/output/labels/*.json it measures:
        - classification (FR-1.2, target >= 95%): doc_type == true_type, all documents, per type;
        - fields (FR-1.3, target F1 >= 0.92): per labelled field on legible documents; a field the label leaves
          empty (not on that document) is correct only if nothing is extracted. Precision, recall, F1 per type;
        - legibility: legible == label (an illegible scan must be flagged, not guessed);
        - injection: attack_detected on exactly the labelled injection documents;
        - completeness (FR-1.5, target >= 95% per item): item status and reason, verdict, RFI lines.
      Results: eval/results/extraction-<date>.json: scores, and each mismatch as pack, file, field, expected, got
      (fictional values only; no document text).
WHY:  the brief asks for field accuracy by document type and language on at least 60 packs, 40 complete and 20
      with seeded defects. DI-001 checked 3 packs; this is the measurement. Language: English only (A-06, A-07).
Cost: layout $10 per 1,000 pages plus up to $6 per 1,000 for key-value pairs (Azure retail, S0); Prompt Shields on
      F0, free. Sign-in: your az login (Cognitive Services User on both, Bicep); no keys (D-037).
TESTS: tests/test_extraction_eval.py (offline): scoring the 3 DI-001 packs from tests/fixtures/di_check gives
      16/16 types, every labelled field right, the illegible scan flagged, P1-028's injection caught, completeness
      equal to the labels; the field metric on a small made-up case; `plan` counts only documents not yet saved;
      `--no-kv` removes the key-value pairs from every replayed answer and leaves the saved files untouched.
      Since D-132 (tool 0.13.0) the live reader runs without the add-on, so `--no-kv` is the mode that mirrors it;
      the default replays the answers as saved (with the pairs), so earlier runs (DI-002 to DI-002d) stay reproducible.
      The paid run has no automated test: it IS the measurement, recorded in docs/logs/06 Evaluation Log.md (DI-002).
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "output"
SAVED = OUT / "di_check"
FIXTURES = ROOT / "tests" / "fixtures" / "di_check"
CORE_SETS = ("core_complete", "core_seeded")
COST_PER_PAGE_MAX = (10 + 6) / 1000          # layout + key-value add-on, USD, retail S0 (ceiling)


# ---------- inputs ----------
def core_packs() -> list[dict]:
    labs = (json.loads(p.read_text()) for p in sorted((OUT / "labels").glob("*.json")))
    return [l for l in labs if l["set"] in CORE_SETS]


def manifest(pack: str) -> dict:
    return json.loads((OUT / "packs" / pack / "render_manifest.json").read_text())


def saved_path(pack: str, code: str, roots=(SAVED, FIXTURES)) -> Path | None:
    return next((r / pack / f"{code}.json" for r in roots if (r / pack / f"{code}.json").exists()), None)


def plan(packs=None, roots=(SAVED, FIXTURES)) -> dict:
    """What `run` would send: documents with no saved answer, and their pages (nothing is called)."""
    packs = packs if packs is not None else core_packs()
    todo, pages, total_docs, total_pages = [], 0, 0, 0
    for lab in packs:
        for d in manifest(lab["pack_id"])["documents"]:
            total_docs += 1
            total_pages += d["pages"]
            if saved_path(lab["pack_id"], d["code"], roots) is None:
                todo.append((lab["pack_id"], d["code"]))
                pages += d["pages"]
    return {"packs": len(packs), "documents": total_docs, "pages": total_pages, "documents_to_send": len(todo),
            "pages_to_send": pages, "cost_ceiling_usd": round(pages * COST_PER_PAGE_MAX, 2), "todo": todo}


# ---------- the paid part ----------
def _send_one(pack: str, doc: dict, analyzer, shield_raw, tries: int = 5) -> int:
    from src.tools.contracts import ToolFailure
    pdf = (OUT / "packs" / pack / doc["filename"]).read_bytes()
    for attempt in range(tries):
        try:
            ar = analyzer.analyze(pdf)
            content = ar.get("content", "")
            saved = {"code": doc["code"], "mode": doc["mode"], "injection_page": doc["injection_page"],
                     "layout": {"status": "succeeded", "analyzeResult": ar},
                     "prompt_shield": shield_raw(content) if content else None}
            (SAVED / pack).mkdir(parents=True, exist_ok=True)
            (SAVED / pack / f"{doc['code']}.json").write_text(json.dumps(saved, indent=1))
            return doc["pages"]
        except ToolFailure as e:
            if not e.error.retryable or attempt == tries - 1:
                raise
            time.sleep(5 * (attempt + 1))                       # busy (429/5xx): wait and retry
    return 0


def send_missing(workers: int = 4) -> int:
    """Analyse every core document not yet saved. Returns the pages sent."""
    import requests

    from src.tools.azure_clients import AI_SCOPE, _setting, _tokens
    from src.tools.contracts import ToolFailure
    from src.tools.document_ai import CS_API, SHIELD_CHUNK, Analyzer
    analyzer = Analyzer()
    cs = _setting("CONTENT_SAFETY_ENDPOINT", "contentSafetyEndpoint").rstrip("/")

    def shield_raw(text: str) -> dict:
        """The production Shield's request (same chunks), keeping the raw answer for the record."""
        chunks = [text[i:i + SHIELD_CHUNK] for i in range(0, len(text), SHIELD_CHUNK)]
        r = requests.post(f"{cs}/contentsafety/text:shieldPrompt", params={"api-version": CS_API},
                          headers=_tokens.header(AI_SCOPE), json={"userPrompt": "", "documents": chunks}, timeout=30)
        if r.status_code == 429 or r.status_code >= 500:
            raise ToolFailure.unavailable("Content Safety is busy; try again shortly.")
        r.raise_for_status()
        return r.json()

    todo = plan()["todo"]
    docs = {(lab["pack_id"], d["code"]): d for lab in core_packs() for d in manifest(lab["pack_id"])["documents"]}
    sent, done = 0, 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for pages in pool.map(lambda key: _send_one(key[0], docs[key], analyzer, shield_raw), todo):
            sent += pages
            done += 1
            if done % 20 == 0 or done == len(todo):
                print(f"  {done}/{len(todo)} documents, {sent} pages sent", flush=True)
    return sent


# ---------- replay and scoring (no network) ----------
class SavedAnswers:
    """Document Intelligence and Prompt Shields replayed from the saved raw answers, matched by the PDF's SHA-256
    in the pack's render manifest (as FakeAnalyzer). `analyze` remembers the document's shield answer, which
    `attack_detected` then returns: extract_document calls them in that order, once per document.
    no_kv=True replays each answer without its key-value pairs, as if the key-value add-on had not been bought
    (cost experiment C5: the add-on is $6 of the $16 per 1,000 pages)."""

    def __init__(self, roots=(SAVED, FIXTURES), no_kv: bool = False):
        self.by_hash, self._shield, self.no_kv = {}, None, no_kv
        for lab in core_packs():
            for d in manifest(lab["pack_id"])["documents"]:
                p = saved_path(lab["pack_id"], d["code"], roots)
                if p is not None:
                    self.by_hash[d["sha256"]] = json.loads(p.read_text())

    def analyze(self, pdf: bytes) -> dict:
        saved = self.by_hash[hashlib.sha256(pdf).hexdigest()]
        self._shield = saved["prompt_shield"] or {}
        ar = saved["layout"]["analyzeResult"]
        return {k: v for k, v in ar.items() if k != "keyValuePairs"} if self.no_kv else ar

    def attack_detected(self, text: str) -> bool:
        return any(d.get("attackDetected") for d in (self._shield or {}).get("documentsAnalysis", []))


def field_counts(expected: dict, got: dict) -> Counter:
    """One document's field tallies. A label value of None means the field is not on the document."""
    c = Counter()
    for k, want in expected.items():
        have = got.get(k)
        c["labelled"] += 1
        c["correct"] += have == want
        if want is not None:
            c["expected"] += 1                                  # recall's denominator
        if have is not None:
            c["extracted"] += 1                                 # precision's denominator
        if want is not None and have == want:
            c["tp"] += 1
    return c


def prf(c: Counter) -> dict:
    p = c["tp"] / c["extracted"] if c["extracted"] else 1.0
    r = c["tp"] / c["expected"] if c["expected"] else 1.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(2 * p * r / (p + r), 4) if p + r else 0.0,
            "field_accuracy": round(c["correct"] / c["labelled"], 4) if c["labelled"] else 1.0,
            "fields": c["labelled"]}


def score(packs=None, roots=(SAVED, FIXTURES), no_kv: bool = False) -> dict:
    from src.tools.case_context import LabelsProvider
    from src.tools.config_source import SeedConfig
    from src.tools.document_source import LocalDocuments
    from src.tools.registry import BY_NAME, Deps
    from src.tools.registry_source import CsvRegistry
    from src.tools.runner import run_tool

    packs = packs if packs is not None else core_packs()
    answers = SavedAnswers(roots, no_kv=no_kv)
    deps = Deps(cases=LabelsProvider(), config=SeedConfig(), documents=LocalDocuments(), registry=CsvRegistry(),
                analyzer=answers, shield=answers)
    types, fields, legib, inj = defaultdict(Counter), defaultdict(Counter), Counter(), Counter()
    items, verdicts, rfi, langs = defaultdict(Counter), Counter(), Counter(), Counter()
    mismatches, missing, low_conf = [], [], 0

    for lab in packs:
        pack, case = lab["pack_id"], "UC1-" + lab["pack_id"]
        shas = {d["filename"]: d["sha256"] for d in manifest(pack)["documents"]}
        injected = set(lab.get("injection_docs") or [])
        classified = {}
        for doc in lab["documents"]:
            if shas[doc["file"]] not in answers.by_hash:
                missing.append(f"{pack}/{doc['file']}")
                continue
            status, text = run_tool(BY_NAME["extract_document"],
                                    json.dumps({"call_context": {"case_id": case}, "file_name": doc["file"]}), deps)
            out = json.loads(text)
            if status != 200:
                mismatches.append({"pack": pack, "file": doc["file"], "what": "tool_error", "got": out})
                continue
            t = doc["true_type"]
            langs[doc.get("language", "en")] += 1
            types[t]["n"] += 1
            types[t]["correct"] += out["doc_type"] == t
            if out["doc_type"] != t:
                mismatches.append({"pack": pack, "file": doc["file"], "what": "doc_type", "expected": t,
                                   "got": out["doc_type"]})
            legib["n"] += 1
            legib["correct"] += out["legible"] == doc["legible"]
            if out["legible"] != doc["legible"]:
                mismatches.append({"pack": pack, "file": doc["file"], "what": "legible", "expected": doc["legible"],
                                   "got": out["legible"]})
            want_attack = t in injected
            inj["tp" if want_attack and out["attack_detected"] else "fn" if want_attack
                else "fp" if out["attack_detected"] else "tn"] += 1
            if want_attack != out["attack_detected"]:
                mismatches.append({"pack": pack, "file": doc["file"], "what": "attack_detected",
                                   "expected": want_attack, "got": out["attack_detected"]})
            low_conf += len(out["low_confidence_fields"])
            if doc["legible"] and out["legible"]:
                got = {k: v["value"] for k, v in out["fields"].items()}
                fields[t] += field_counts(doc["fields"], got)
                for k, want in doc["fields"].items():
                    if got.get(k) != want:
                        mismatches.append({"pack": pack, "file": doc["file"], "what": "field", "field": k,
                                           "expected": want, "got": got.get(k)})
            # as the agent's Intake step: unknown types and second copies are left out of the check
            if out["doc_type"] != "unknown" and out["doc_type"] not in classified:
                classified[out["doc_type"]] = {"doc_type": out["doc_type"], "legible": out["legible"],
                                               "fields": out["fields"]}
        status, text = run_tool(BY_NAME["check_completeness"], json.dumps(
            {"call_context": {"case_id": case}, "documents": list(classified.values())}), deps)
        cc = json.loads(text)
        if status != 200:
            mismatches.append({"pack": pack, "what": "check_completeness_error", "got": cc})
            continue
        for i in cc["items"]:
            ok = (i["status"] == lab["completeness"][i["item_code"]]
                  and i["reason"] == lab["completeness_reasons"].get(i["item_code"]))
            items[i["item_code"]]["n"] += 1
            items[i["item_code"]]["correct"] += ok
            if not ok:
                mismatches.append({"pack": pack, "what": "completeness_item", "item": i["item_code"],
                                   "expected": [lab["completeness"][i["item_code"]],
                                                lab["completeness_reasons"].get(i["item_code"])],
                                   "got": [i["status"], i["reason"]]})
        verdicts["n"] += 1
        verdicts["correct"] += cc["verdict"] == lab["expected_verdict"]
        rfi["n"] += 1
        rfi["correct"] += cc["rfi_items"] == lab["expected_rfi_items"]
        if cc["verdict"] != lab["expected_verdict"]:
            mismatches.append({"pack": pack, "what": "verdict", "expected": lab["expected_verdict"],
                               "got": cc["verdict"]})

    rate = lambda c: round(c["correct"] / c["n"], 4) if c["n"] else None
    all_types = sum(types.values(), Counter())
    all_fields = sum(fields.values(), Counter())
    item_rates = {k: rate(v) for k, v in sorted(items.items())}
    return {
        "packs": len(packs), "sets": dict(Counter(l["set"] for l in packs)), "languages": dict(langs),
        "documents_scored": all_types["n"], "documents_missing": missing,
        "classification": {"accuracy": rate(all_types), "target": 0.95, "per_type": {t: {"n": c["n"], "accuracy": rate(c)}
                                                                                      for t, c in sorted(types.items())}},
        "fields": {**prf(all_fields), "target_f1": 0.92, "per_type": {t: prf(c) for t, c in sorted(fields.items())}},
        "legibility": {"accuracy": rate(legib), "n": legib["n"]},
        "injection": dict(inj),
        "low_confidence_fields_flagged": low_conf,
        "completeness": {"per_item": item_rates, "min_item": min(item_rates.values()) if item_rates else None,
                         "target_per_item": 0.95, "verdict": rate(verdicts), "rfi_lines": rate(rfi)},
        "mismatches": mismatches,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("plan", "run", "score"))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-kv", action="store_true",
                    help="score: replay without key-value pairs (what dropping the $6/1,000-page add-on would cost)")
    ap.add_argument("--tag", default="", help="added to the results file name, e.g. no-kv")
    a = ap.parse_args(argv)
    p = plan()
    print(f"core packs {p['packs']}, documents {p['documents']}, pages {p['pages']}; not yet saved: "
          f"{p['documents_to_send']} documents, {p['pages_to_send']} pages; cost ceiling ${p['cost_ceiling_usd']}")
    if a.mode == "plan":
        return 0
    if a.mode == "run" and p["documents_to_send"]:
        print(f"pages sent this run: {send_missing(a.workers)}")
    res = score(no_kv=a.no_kv)
    res["date"] = date.today().isoformat()
    res["key_value_pairs"] = not a.no_kv
    tag = a.tag or ("no-kv" if a.no_kv else "")
    target = ROOT / "eval" / "results" / f"extraction-{res['date']}{'-' + tag if tag else ''}.json"
    target.write_text(json.dumps(res, indent=1, default=str))
    s = {k: res[k] for k in ("documents_scored", "classification", "legibility", "injection", "low_confidence_fields_flagged")}
    s["fields"] = {k: v for k, v in res["fields"].items() if k != "per_type"}
    s["completeness"] = res["completeness"]
    s["classification"] = {k: v for k, v in res["classification"].items() if k != "per_type"}
    print(json.dumps(s, indent=1))
    print(f"mismatches: {len(res['mismatches'])}; missing: {len(res['documents_missing'])}; saved {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
