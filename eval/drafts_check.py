"""Check the drafts a hosted run wrote (Part E step E6, DR-001; D-103 to D-107; Part F F4a, D-113).

WHAT: for each run ID: reads its `work.drafts` rows (Azure SQL; one per draft), downloads the file from the `Drafts` library (Graph,
      the build app's sign-in: read on the Permits site), opens it and checks:
        - the folder is `Drafts/<department>/<case_id>/` and the file name carries the run;
        - no placeholder left (`{{`, `{%`), the footer "Exercise content: fictional data." is there;
        - decision pack: every hyperlink points to the `Rules` or `Applications` library; the "No AI recommendation"
          banner is there exactly when the run made no recommendation (D-106);
        - RFI letter: the RFI clause RD-07 Art.8 is named;
        - decision letter (D-113): only for a run with a recommendation; the heading states the matching outcome
          (Granted / Granted with conditions / Refused); no AI-written text; the "before it is sent" line;
          letters (decision and RFI) keep the content controls Notice and Signature for the flow to fill (D-120);
        - the template version in the row equals the file's own version property;
        - the ledger has the drafting rows (generate_pack started/finished) for the run.
      Prints one line per run and writes eval/results/drafts-check-<date>.json.
WHY:  the hosted runs (eval/agent_runs.py) score the decision; this checks the document the officer will open.

FLOW: run 3803b6da… → work.drafts (decision_pack, Drafts/air_industrial/UC1-PT1-000013/decision_pack_…docx, 1.0)
      → GET /drives/{Drafts}/root:/air_industrial/UC1-PT1-000013/<file>:/content → .docx bytes
      → 0 placeholders, footer present, 10 links (5 clauses → 3 rule PDFs in Rules, 5 evidence → 2 files in Applications),
        no banner → PASS (real, 2026-12-11)

TESTS: no automated test (it reads Azure); its output is the evidence in 06 (DR-001, DR-002).
Usage: python -m eval.drafts_check <run_id> [<run_id> ...]   (needs SQL_SERVER / SQL_DATABASE and the firewall rule)
Exercise content: fictional data.
"""
from __future__ import annotations

import io
import json
import sys
from datetime import date
from pathlib import Path

from docx import Document

from src.common.graph_client import Graph
from src.common.sql import connect
from src.common.word_template import body_text, controls

ROOT = Path(__file__).resolve().parents[1]
FOOTER = "Exercise content: fictional data."
BANNER = "No AI recommendation"


def links(doc) -> list[str]:
    """One entry per hyperlink in the document (Word stores one relationship per target, shared by repeated links)."""
    from docx.oxml.ns import qn
    rels = doc.part.rels
    return [rels[h.get(qn("r:id"))].target_ref for h in doc.element.body.iter(qn("w:hyperlink")) if h.get(qn("r:id"))]


def text(doc) -> str:
    return body_text(doc)      # includes the letters' content controls (D-120)


OUTCOME = {"approve": "Granted", "approve_with_conditions": "Granted with conditions", "refuse": "Refused"}


def check(cur, g: Graph, drive: str, run_id: str) -> list[dict]:
    rows = cur.execute("SELECT r.case_id, d.draft_type, d.sharepoint_path, d.template_version, o.recommendation "
                       "FROM work.drafts d JOIN work.case_runs r ON r.run_id = d.run_id "
                       "LEFT JOIN work.case_outcomes o ON o.run_id = d.run_id WHERE d.run_id = ? "
                       "ORDER BY d.created_at", run_id).fetchall()
    if not rows:
        return [{"run_id": run_id, "ok": False, "problems": ["no work.drafts row"]}]
    return [check_file(cur, g, drive, run_id, *r) for r in rows]


def check_file(cur, g: Graph, drive: str, run_id: str, case_id, kind, path, version, rec) -> dict:
    problems = []
    rel = path.removeprefix("Drafts/")
    if not (rel.split("/")[1] == case_id and run_id[:8] in rel):
        problems.append(f"unexpected path {path}")
    data = g.request("GET", f"/drives/{drive}/root:/{rel}:/content", raw=True)
    doc = Document(io.BytesIO(data))
    body = text(doc)
    footer = " ".join(p.text for s in doc.sections for p in s.footer.paragraphs)
    header = " ".join(p.text for s in doc.sections for p in s.header.paragraphs)
    if any(t in body + footer + header for t in ("{{", "{%", "}}", "%}")):
        problems.append("placeholder left")
    if FOOTER not in footer:
        problems.append("footer missing")
    if doc.core_properties.version != version:
        problems.append(f"template version {doc.core_properties.version} in the file, {version} in the row")
    out = links(doc)
    if kind == "decision_pack":
        bad = [u for u in out if not ("/Rules/" in u or "/Applications/" in u)]
        if not out or bad:
            problems.append(f"links: {len(out)} found, {len(bad)} outside Rules/Applications")
        if (BANNER in body) != (rec is None):
            problems.append(f"banner {'present' if BANNER in body else 'absent'} with recommendation {rec}")
    elif kind == "decision_letter":
        if rec is None:
            problems.append("a decision letter for a run without a recommendation")
        elif f"Decision on your application: {OUTCOME.get(rec)}" not in body:
            problems.append(f"heading doesn't state the outcome for {rec}")
        if "checked by code" in body or "AI" in body.split():
            problems.append("AI-written text in the letter")
        if "before it is sent" not in body:
            problems.append("the 'requires officer approval before it is sent' line is missing")
    elif "RD-07 Art.8" not in body:
        problems.append("RFI clause RD-07 Art.8 not named")
    if kind != "decision_pack":
        if set(controls(doc)) != {"Notice", "Signature"}:
            problems.append(f"content controls {sorted(controls(doc))}, expected Notice and Signature (D-120)")
    steps = {r[0] for r in cur.execute("SELECT step_name FROM audit.agent_steps WHERE run_id = ? "
                                       "AND step_name LIKE 'drafting.%'", run_id).fetchall()}
    if not {"drafting.generate_pack.started", "drafting.generate_pack.finished"} <= steps:
        problems.append("ledger rows for generate_pack missing")
    return {"run_id": run_id, "case_id": case_id, "draft_type": kind, "path": path, "template_version": version,
            "bytes": len(data), "links": len(out), "link_targets": len(set(out)), "rules_links": sum("/Rules/" in u for u in out),
            "evidence_links": sum("/Applications/" in u for u in out), "banner": BANNER in body,
            "recommendation": rec,
            "summary_by": ("ai_checked" if "checked by code" in body else "fixed_text" if "failed a check" in body
                           else None),
            "ledger_drafting_steps": sorted(steps), "ok": not problems, "problems": problems}


def main(argv=None) -> int:
    runs = (argv if argv is not None else sys.argv[1:])
    if not runs:
        raise SystemExit("usage: python -m eval.drafts_check <run_id> [...]")
    g = Graph(["Sites.Selected"])
    drive = next(d["id"] for d in g.request("GET", f"/sites/{g.site_id()}/drives", params={"$select": "id,name"})["value"]
                 if d["name"] == "Drafts")
    cur = connect().cursor()
    results = [x for r in runs for x in check(cur, g, drive, r)]
    for r in results:
        print(r["run_id"][:8], r.get("case_id"), r.get("draft_type"), r.get("links"), "links",
              "PASS" if r["ok"] else "FAIL " + "; ".join(r["problems"]))
    out, n = ROOT / "eval" / "results" / f"drafts-check-{date.today().isoformat()}.json", 2
    while out.exists():                                   # a second check the same day gets -2, -3 (not overwritten)
        out = ROOT / "eval" / "results" / f"drafts-check-{date.today().isoformat()}-{n}.json"
        n += 1
    out.write_text(json.dumps(results, indent=2))
    print("saved", out.relative_to(ROOT))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
