"""Upload the rule documents and template examples to the Permits site (handoff 2026-12-03, E1-E4).

WHAT: puts data/output/rules/{docx,pdf}/* into the `Rules` library and data/output/templates/examples/* and
      templates/word/* (the Word templates with placeholders, Part E, D-103) into the `Templates` library, at the top level of each, through Microsoft Graph as the app
      `app-permits-ingest-dev` (delegated Sites.Selected, write on Permits only; D-048, D-050).
WHY:  SharePoint is the system of record for rules and templates (brief §3.9); policy owners publish
      there without developer help (BR-1.7), and the search index is built from it (Part C, FR-1.7).
      The rule PDFs land where the index chunks expect them (`source_path` = `Rules/RD-01_v1.pdf`).

Re-running is safe: a file already there with the same content is skipped, so SharePoint doesn't record
a new version for nothing. "Same content" = same SHA-256, except for Word files: SharePoint writes its own
metadata into a .docx when storing it ("property promotion": customXml/, docProps/), so for those we
compare the document's own parts (word/, without the link files) instead of the whole file.

Usage:  .venv/bin/python -m src.sharepoint.upload --plan      # list what would go where (read-only)
        .venv/bin/python -m src.sharepoint.upload --one       # upload one file, as a test
        .venv/bin/python -m src.sharepoint.upload             # upload everything (skips unchanged)
        .venv/bin/python -m src.sharepoint.upload --verify    # download all, compare hashes, check footer
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import subprocess
import zipfile
import tempfile
from pathlib import Path
from urllib.parse import quote

from src.common.graph_client import ROOT, Graph

OUT = ROOT / "data" / "output"
# What goes where: each local folder maps to one SharePoint library. Both rule formats go to Rules:
# DOCX for people to edit, PDF for the search index to read.
SOURCES = [  # (local folder, SharePoint library)
    (OUT / "rules" / "docx", "Rules"),
    (OUT / "rules" / "pdf", "Rules"),
    (OUT / "templates" / "examples", "Templates"),
    (OUT / "templates" / "word", "Templates"),   # Part E E1: the Word templates generate_pack fills (D-103)
]
FOOTER = "Exercise content: fictional data."  # every generated document must carry it (CLAUDE.md rule 7)


def plan() -> list[tuple[Path, str]]:
    """Every (local file, library) pair to upload, in a stable order. Reads the disk only."""
    files = [(f, lib) for folder, lib in SOURCES for f in sorted(folder.iterdir()) if f.is_file()]
    if not files:
        raise SystemExit("no files in data/output: run `make all` first")
    return files


def sha256(data: bytes) -> str:
    # A fingerprint: same bytes -> same 64-character string; any change -> a different one.
    return hashlib.sha256(data).hexdigest()


def content_key(filename: str, data: bytes) -> str:
    """A fingerprint of what the file says, ignoring metadata SharePoint adds to Word files."""
    # A .docx is really a zip of XML files. The text lives under word/; SharePoint adds its own
    # customXml/ and docProps/ parts on upload, so comparing the whole file would always say "changed".
    if filename.endswith(".docx"):
        z = zipfile.ZipFile(io.BytesIO(data))
        # word/_rels/ holds internal link tables that SharePoint may also rewrite: leave them out too.
        parts = sorted(n for n in z.namelist() if n.startswith("word/") and "/_rels/" not in n)
        return sha256(b"".join(n.encode() + z.read(n) for n in parts))
    return sha256(data)  # PDF, JSON: SharePoint stores them byte for byte


class Library:
    """One SharePoint document library, addressed through Graph as a 'drive'."""

    def __init__(self, g: Graph, site: str, name: str):
        # In Graph, every document library is a "drive". Ask the site for its drives and pick ours by name.
        drives = g.request("GET", f"/sites/{site}/drives")["value"]
        match = [d for d in drives if d["name"] == name]
        if not match:
            raise SystemExit(f"library {name!r} not found on the site")
        self.g, self.name, self.drive = g, name, match[0]["id"]

    def _path(self, filename: str) -> str:
        # Address a file by its path: /drives/{id}/root:/<name>. quote() makes spaces etc. URL-safe.
        return f"/drives/{self.drive}/root:/{quote(filename)}"

    def item(self, filename: str) -> dict | None:
        """The file's details (ID, size, dates), or None if it isn't in the library yet."""
        try:
            return self.g.request("GET", self._path(filename))
        except RuntimeError as e:
            if "-> 404" in str(e):
                return None
            raise

    def download(self, filename: str) -> bytes:
        return self.g.request("GET", self._path(filename) + ":/content", raw=True)  # bytes, even for .json files

    def upload(self, filename: str, data: bytes) -> dict:
        # Simple upload: one PUT of the whole file (fine below 250 MB; ours are < 65 KB).
        return self.g.request("PUT", self._path(filename) + ":/content", data=data,
                              headers={"Content-Type": "application/octet-stream"})

    def versions(self, item_id: str) -> list[str]:
        # SharePoint keeps every saved copy (versioning on, E3: major versions, limit 500). Newest first.
        return [v["id"] for v in self.g.request("GET", f"/drives/{self.drive}/items/{item_id}/versions")["value"]]


def run(one: bool) -> None:
    # Only Sites.Selected: enough to write, because the site grant (grant_site.py) gave the app write on Permits.
    g = Graph(["Sites.Selected"])
    site = g.site_id()
    libs: dict[str, Library] = {}  # look each library up once, reuse it for all its files
    counts = {"uploaded": 0, "skipped (unchanged)": 0}
    for f, lib in plan()[:1] if one else plan():
        libs.setdefault(lib, Library(g, site, lib))
        data, existing = f.read_bytes(), libs[lib].item(f.name)
        # Skip if SharePoint already has the same content: re-runs then create no new versions.
        if existing and content_key(f.name, libs[lib].download(f.name)) == content_key(f.name, data):
            counts["skipped (unchanged)"] += 1
            print(f"  same     {lib}/{f.name}")
            continue
        item = libs[lib].upload(f.name, data)  # new file -> version 1.0; changed file -> next version
        counts["uploaded"] += 1
        latest = libs[lib].versions(item["id"])[0]  # SharePoint's own file history: "1.0", "2.0", ...
        print(f"  uploaded {lib}/{f.name}  ({len(data):,} bytes, SharePoint version {latest})")
    print(counts)


def verify() -> int:
    """Read-only proof for E4: download every file and compare it with the local copy. Returns problem count."""
    g = Graph(["Sites.Selected"])
    site = g.site_id()
    libs: dict[str, Library] = {}
    problems = 0
    for f, lib in plan():
        libs.setdefault(lib, Library(g, site, lib))
        remote = libs[lib].download(f.name) if libs[lib].item(f.name) else None
        ok = remote is not None and content_key(f.name, remote) == content_key(f.name, f.read_bytes())
        problems += not ok  # True counts as 1
        print(f"  {'ok  ' if ok else 'FAIL'} {lib}/{f.name}")
    # Footer check on one downloaded rule PDF (every generated document keeps it; CLAUDE.md rule 7).
    with tempfile.NamedTemporaryFile(suffix=".pdf") as tmp:
        tmp.write(libs["Rules"].download("RD-01_v1.pdf"))
        tmp.flush()
        # pdftotext (poppler) pulls the plain text out of the PDF so we can search it.
        text = subprocess.run(["pdftotext", tmp.name, "-"], capture_output=True, text=True).stdout
    footer_ok = FOOTER in " ".join(text.split())  # collapse line breaks before searching
    problems += not footer_ok
    print(f"  {'ok  ' if footer_ok else 'FAIL'} footer \"{FOOTER}\" in Rules/RD-01_v1.pdf")
    # Other files already in each library (not ours) would show here.
    for lib in libs.values():
        names = {c["name"] for c in g.request("GET", f"/drives/{lib.drive}/root/children")["value"]}
        extra = names - {f.name for f, l in plan() if l == lib.name}
        print(f"  {lib.name}: {len(names)} files on SharePoint" + (f"; not from us: {sorted(extra)}" if extra else ""))
    print("verify:", "all good" if not problems else f"{problems} problem(s)")
    return problems


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true", help="list files and destinations only")
    ap.add_argument("--one", action="store_true", help="upload only the first file (test)")
    ap.add_argument("--verify", action="store_true", help="download and compare everything")
    a = ap.parse_args()
    # --plan and --verify only read; the default run (and --one) write to SharePoint.
    if a.plan:
        for f, lib in plan():
            print(f"  {f.relative_to(ROOT)}  ->  {lib}/{f.name}")
        print(f"{len(plan())} files")
    elif a.verify:
        raise SystemExit(1 if verify() else 0)
    else:
        run(a.one)


if __name__ == "__main__":
    main()
