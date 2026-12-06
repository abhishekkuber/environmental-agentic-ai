"""Build and check the two search indexes (handoff 2026-11-30, C3; D-044; brief §3.9, FR-1.7, FR-1.8).

WHAT, in order:
  1. Create or update `rules-{env}` and `precedents-{env}` from src/search/indexes/*.json.
  2. Rules: parse the documents in the SharePoint Rules library (src/ingest/rules_ingest.py), embed each
     clause, and upload. Per document, only what changed: an unchanged file (same SHA-256) is skipped.
  3. Precedents: embed each summary and upload (unchanged summaries are skipped).
  4. Verify: counts, storage within Free's 50 MB, the in-force test (FR-1.7: the same question dated
     either side of 1 July 2026 gets RD-01 Art.6 v1, then v2), and quote support (§3.9 RAG 2).
  5. Freshness report (§3.9 RAG 3): each rule file in SharePoint vs what the index holds.
WHY:  retrieval is the foundation of every grounded answer (§3.9). Building from SharePoint means a
      policy owner's new version reaches the index by re-running this, without a developer (BR-1.7).

Runs as you (az login): needs the temporary admin Search roles (D-045) and Foundry User.
Usage:  .venv/bin/python -m src.search.build_indexes                # build (SharePoint source) + verify
        .venv/bin/python -m src.search.build_indexes --verify-only  # checks and freshness report only
        .venv/bin/python -m src.search.build_indexes --source local # build from local files (tests)
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from src.common.azure_ai import Search, embed
from src.common.graph_client import ROOT
from src.ingest import rules_ingest
from src.search import build_precedents

HERE = Path(__file__).parent
RESULTS = ROOT / "eval" / "results"
FREE_TIER_BYTES = 50 * 1024 * 1024


def definition(name: str, env: str) -> dict:
    d = json.loads((HERE / "indexes" / f"{name}.json").read_text())
    d["name"] = d["name"].format(env=env)   # "rules-{env}" -> "rules-dev"
    return d


def as_search_date(day: str | None) -> str | None:
    """'2026-07-01' -> '2026-07-01T00:00:00Z': Search stores dates as moments in time (UTC)."""
    return f"{day}T00:00:00Z" if day else None


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def indexed_by_file(s: Search, index: str) -> dict[str, dict]:
    """For each source file in the index: its chunk IDs, and the hash and date they were built from."""
    out: dict[str, dict] = {}
    for d in s.query(index, {"search": "*", "top": 1000,
                             "select": "id,source_item_id,source_file,source_hash,source_modified"}):
        f = out.setdefault(d["source_item_id"], {"ids": set(), "hash": d["source_hash"],
                                                 "file": d["source_file"], "modified": d["source_modified"]})
        f["ids"].add(d["id"])
    return out


def ingest_rules(s: Search, index: str, source: str) -> dict:
    """Upsert per document (§3.9 RAG 3): skip unchanged files, replace the chunks of changed ones."""
    records = rules_ingest.load(source)
    before = indexed_by_file(s, index)
    counts = {"files unchanged": 0, "files (re)indexed": 0, "chunks uploaded": 0, "chunks deleted": 0}
    for item_id in sorted({r["source_item_id"] for r in records}):
        chunks = [r for r in records if r["source_item_id"] == item_id]
        old = before.get(item_id)
        if old and old["hash"] == chunks[0]["source_hash"] and old["ids"] == {c["id"] for c in chunks}:
            counts["files unchanged"] += 1   # same file, same chunks: nothing to do, no embedding cost
            continue
        # Changed or new file: remove its old chunks (an article may have been deleted), then upload.
        if old:
            s.delete(index, sorted(old["ids"]))
            counts["chunks deleted"] += len(old["ids"])
        # The vector represents the clause in context: "<document>. <article title>. <text>" (D-044).
        vectors = embed([f"{c['doc_title']}. {c['title']}. {c['text']}" for c in chunks])
        stamp = now()
        docs = [{**c, "effective_from": as_search_date(c["effective_from"]),
                 "effective_to": as_search_date(c["effective_to"]),
                 "text_vector": v, "indexed_at": stamp} for c, v in zip(chunks, vectors)]
        s.upload(index, docs)
        counts["files (re)indexed"] += 1
        counts["chunks uploaded"] += len(docs)
        print(f"  indexed {chunks[0]['source_file']}: {len(docs)} chunks")
    return counts


def ingest_precedents(s: Search, index: str) -> dict:
    docs = build_precedents.documents()
    have = {d["id"]: d["summary"] for d in s.query(index, {"search": "*", "top": 1000, "select": "id,summary"})}
    todo = [d for d in docs if have.get(d["id"]) != d["summary"]]
    if todo:
        vectors = embed([d["summary"] for d in todo])
        s.upload(index, [{**d, "summary_vector": v} for d, v in zip(todo, vectors)])
    return {"precedents uploaded": len(todo), "unchanged": len(docs) - len(todo)}


def in_force_top(s: Search, index: str, question: str, vector: list[float], permit: str, day: str) -> str:
    """Hybrid query (keywords + vector) restricted to rules in force on `day` for one permit type."""
    flt = (f"permit_types/any(p: p eq '{permit}') and effective_from le {day}T00:00:00Z "
           f"and (effective_to eq null or effective_to gt {day}T00:00:00Z)")
    hits = s.query(index, {"search": question, "filter": flt, "top": 1, "select": "id",
                           "vectorQueries": [{"kind": "vector", "vector": vector, "fields": "text_vector", "k": 10}]})
    return hits[0]["id"] if hits else "(none)"


def verify(s: Search, rules: str, precedents: str, source: str) -> int:
    problems = 0

    def check(ok: bool, label: str) -> None:
        nonlocal problems
        problems += not ok
        print(f"  {'ok  ' if ok else 'FAIL'} {label}")

    # Counts: indexing is asynchronous, so wait up to ~30 s for the numbers to settle.
    for _ in range(10):
        n_rules, n_prec = s.count(rules), s.count(precedents)
        if (n_rules, n_prec) == (60, 60):
            break
        time.sleep(3)
    check(n_rules == 60, f"{rules}: {n_rules} documents (expect 60)")
    check(n_prec == 60, f"{precedents}: {n_prec} documents (expect 60)")
    size = s.stats()["storageSize"]["usage"]
    check(size < FREE_TIER_BYTES, f"storage {size / 1e6:.1f} MB of Free's 50 MB")

    # In-force test (FR-1.7 acceptance): RD-01 Art.6 buffer changed 300 m -> 500 m on 1 July 2026.
    q = "minimum buffer distance from a protected area"
    v = embed([q])[0]
    for day, want in [("2026-06-30", "RD-01-v1-Art6"), ("2026-07-01", "RD-01-v2-Art6")]:
        got = in_force_top(s, rules, q, v, "PT-1", day)
        check(got == want, f"in force on {day}: top hit {got} (expect {want})")

    # Quote support (§3.9 RAG 2): the stored text equals the document's text, for every clause.
    parsed = rules_ingest.load(source)
    same = sum((s.get(rules, r["id"]) or {}).get("text") == r["text"] for r in parsed)
    check(same == len(parsed), f"verbatim text: {same}/{len(parsed)} clauses identical to the source")
    return problems


def freshness(s: Search, rules: str, env: str) -> list[dict]:
    """Each rule file in SharePoint vs the index: 'fresh', 'stale' (changed since), or 'missing'."""
    files = rules_ingest.sharepoint_files()
    have = indexed_by_file(s, rules)
    report = []
    for f in files:
        h = hashlib.sha256(f.docx_bytes).hexdigest()
        idx = have.get(f.item_id)
        state = "missing" if not idx else "fresh" if idx["hash"] == h else "stale"
        report.append({"file": f"{rules_ingest.LIBRARY}/{f.name}", "sharepoint_modified": f.modified,
                       "indexed_modified": idx["modified"] if idx else None,
                       "sha256_matches": bool(idx and idx["hash"] == h), "state": state})
        print(f"  {state:<7} {rules_ingest.LIBRARY}/{f.name}  (SharePoint {f.modified})")
    orphans = set(have) - {f.item_id for f in files}
    for o in sorted(orphans):   # chunks whose file is no longer in SharePoint
        report.append({"file": have[o]["file"], "state": "orphaned (file removed from SharePoint)"})
        print(f"  orphan  {have[o]['file']}")
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"freshness-rules-{env}.json"
    out.write_text(json.dumps({"index": rules, "checked_at": now(), "files": report}, indent=2) + "\n")
    print(f"  saved {out.relative_to(ROOT)}")
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--env", default="dev")
    ap.add_argument("--source", choices=["sharepoint", "local"], default="sharepoint")
    ap.add_argument("--verify-only", action="store_true")
    a = ap.parse_args()
    s = Search()
    rules_def, prec_def = definition("rules", a.env), definition("precedents", a.env)
    if not a.verify_only:
        print("1. index definitions")
        for d in (rules_def, prec_def):
            s.put_index(d)
            print(f"  created/updated {d['name']}")
        print("2. rules from", a.source)
        print(" ", ingest_rules(s, rules_def["name"], a.source))
        print("3. precedents")
        print(" ", ingest_precedents(s, prec_def["name"]))
    print("4. verify")
    problems = verify(s, rules_def["name"], prec_def["name"], a.source)
    if a.source == "sharepoint":
        print("5. freshness")
        freshness(s, rules_def["name"], a.env)
    print("result:", "all good" if not problems else f"{problems} problem(s)")
    raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
