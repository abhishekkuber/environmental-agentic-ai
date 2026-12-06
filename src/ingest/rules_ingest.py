"""Turn the rule documents into clause-level records for the search index (handoff 2026-11-30, C0).

WHAT: reads each rule document (a Word file plus its PDF twin) and cuts it into one record per
      article ("clause"), with the metadata the brief asks for: document, article, version,
      effective dates, language, permit types (FR-1.7), and the text word for word (§3.9 RAG 2).
WHY:  the index must be built from the documents the policy owner publishes in SharePoint (§3.9),
      not from our generator's answer key. So when a policy owner uploads a new version, re-running
      this script is all it takes (BR-1.7; freshness, §3.9 RAG 3).

Two sources, one parser:
  --source sharepoint   download from the Rules library through Graph (app-permits-ingest-dev, D-048)
  --source local        read data/output/rules/ (for tests; no sign-in)

The answer key data/output/rules/chunks.jsonl is used only by the test (tests/test_rules_ingest.py),
never by the parser. Usage:
  .venv/bin/python -m src.ingest.rules_ingest --source local        # parse, print a summary
  .venv/bin/python -m src.ingest.rules_ingest --source sharepoint   # same, from SharePoint (read-only)
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import docx   # python-docx: reads Word files paragraph by paragraph, with their styles
import pymupdf  # PyMuPDF: reads PDFs page by page

from src.common.graph_client import ROOT

LOCAL = ROOT / "data" / "output" / "rules"
LIBRARY = "Rules"  # the SharePoint library, and the first part of every citation path


@dataclass
class RuleFile:
    """One rule document as found in the source: the Word file, its PDF twin, and where it came from."""
    name: str              # "RD-01_v1.docx"
    docx_bytes: bytes
    pdf_bytes: bytes
    item_id: str           # SharePoint's ID for the .docx ("local:..." for local files)
    modified: str          # when it last changed, ISO 8601 UTC


def long_date(text: str) -> date:
    """'1 January 2023' -> date(2023, 1, 1). The documents write dates the way people read them."""
    return datetime.strptime(text.strip(), "%d %B %Y").date()


def parse(f: RuleFile) -> list[dict]:
    """One record per article. Everything comes from the document itself, nothing from the answer key."""
    d = docx.Document(io.BytesIO(f.docx_bytes))

    # 1. The document: the Title paragraph reads "RD-01: Environmental NOC Regulation".
    title_para = next(p.text for p in d.paragraphs if p.style.name == "Title")
    doc_id, doc_title = title_para.split(": ", 1)

    # 2. The metadata table at the top: Version, In force from, In force until, Status, Applies to.
    meta = {row.cells[0].text.strip(): row.cells[1].text.strip() for row in d.tables[0].rows}
    version = meta["Version"]                      # "v1"
    effective_from = long_date(meta["In force from"])
    # "In force until 30 June 2026" is the LAST day it applies. We store the FIRST day it no longer
    # applies (1 July 2026), so the in-force test is simply: from <= day < to. Same as the answer key.
    until = meta["In force until"]
    effective_to = None if until == "until replaced" else long_date(until) + timedelta(days=1)
    status = meta["Status"].lower()                # "current" / "superseded"

    # 3. The PDF twin gives the page each article starts on (citations point at the PDF).
    with pymupdf.open(stream=f.pdf_bytes, filetype="pdf") as pdf:
        pages = [" ".join(p.get_text().split()) for p in pdf]   # each page's text, spaces collapsed

    # 4. Walk the paragraphs. A "Heading 2" "Article N. Title" starts a clause; the "Applies to:" line
    #    gives its permit types; the paragraph(s) after it, up to the next heading, are its text.
    clauses, current = [], None
    for p in d.paragraphs:
        if p.style.name == "Heading 2":
            m = re.fullmatch(r"Article (\d+)\. (.+)", p.text.strip())
            current = {"heading": p.text.strip(), "article": m.group(1), "title": m.group(2),
                       "permit_types": [], "text": []}
            clauses.append(current)
        elif current is not None and p.text.startswith("Applies to:"):
            current["permit_types"] = re.findall(r"PT-\d+", p.text)   # "PT-1 Environmental NOC" -> "PT-1"
        elif current is not None and p.text.strip():
            current["text"].append(p.text.strip())

    pdf_name = f.name.replace(".docx", ".pdf")
    records = []
    for c in clauses:
        page = next((i + 1 for i, t in enumerate(pages) if c["heading"] in t), None)
        if page is None:
            raise ValueError(f"{f.name}: heading {c['heading']!r} not found in {pdf_name}")
        clause_id = f"{doc_id} Art.{c['article']}"
        records.append({
            "id": f"{doc_id}-{version}-Art{c['article']}",   # index key: same scheme as the answer key
            "doc_id": doc_id, "doc_title": doc_title,
            "article": c["article"], "title": c["title"],
            "clause_id": clause_id, "clause_ref": f"{clause_id} {version}",
            "version": version, "status": status,
            "effective_from": effective_from.isoformat(),
            "effective_to": effective_to.isoformat() if effective_to else None,
            "language": "en",              # English only (D-020); the corpus has no other language yet
            "permit_types": c["permit_types"],
            "text": " ".join(c["text"]),   # verbatim, so a quoted sentence can be checked (§3.9 RAG 2)
            "page": page,
            "source_path": f"{LIBRARY}/{pdf_name}",   # what a citation links to
            # Freshness (§3.9 RAG 3): which SharePoint file this came from, and which state of it.
            "source_file": f"{LIBRARY}/{f.name}",
            "source_item_id": f.item_id,
            "source_modified": f.modified,
            "source_hash": hashlib.sha256(f.docx_bytes).hexdigest(),
        })
    return records


def local_files() -> list[RuleFile]:
    """The generated rule documents on this laptop (tests; no sign-in)."""
    out = []
    for p in sorted((LOCAL / "docx").glob("*.docx")):
        mtime = datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out.append(RuleFile(p.name, p.read_bytes(), (LOCAL / "pdf" / p.with_suffix(".pdf").name).read_bytes(),
                            f"local:{p.name}", mtime))
    return out


def sharepoint_files() -> list[RuleFile]:
    """The rule documents as published in the SharePoint Rules library (read-only, Sites.Selected)."""
    from src.common.graph_client import Graph
    from src.sharepoint.upload import Library

    g = Graph(["Sites.Selected"])
    lib = Library(g, g.site_id(), LIBRARY)
    # List the library's top level. Each entry has its ID, name and last-modified time.
    items = g.request("GET", f"/drives/{lib.drive}/root/children?$top=999")["value"]
    by_name = {i["name"]: i for i in items if "file" in i}   # files only, not folders
    out = []
    for name in sorted(n for n in by_name if n.endswith(".docx")):
        pdf = name.replace(".docx", ".pdf")
        if pdf not in by_name:
            raise SystemExit(f"{LIBRARY}/{name} has no PDF twin {pdf}: citations need it")
        out.append(RuleFile(name, lib.download(name), lib.download(pdf),
                            by_name[name]["id"], by_name[name]["lastModifiedDateTime"]))
    return out


def load(source: str) -> list[dict]:
    """All clause records from the chosen source."""
    files = sharepoint_files() if source == "sharepoint" else local_files()
    return [r for f in files for r in parse(f)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", choices=["sharepoint", "local"], default="sharepoint")
    a = ap.parse_args()
    records = load(a.source)
    docs = sorted({(r["doc_id"], r["version"], r["status"], r["source_file"]) for r in records})
    for d in docs:
        n = sum(1 for r in records if (r["doc_id"], r["version"]) == d[:2])
        print(f"  {d[0]} {d[1]:<3} {d[2]:<10} {n:>2} clauses  from {d[3]}")
    print(f"{len(records)} clause records from {len(docs)} documents ({a.source})")


if __name__ == "__main__":
    main()
