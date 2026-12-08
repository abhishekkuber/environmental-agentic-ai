"""DI-001: a small Document Intelligence check on 3 sample packs, before `extract_document` is designed
(handoff 2026-12-07-phase3a-tools, A5; FR-1.2, FR-1.3; D-058).

WHAT: sends every PDF of 3 packs to Document Intelligence `prebuilt-layout` with the key-value-pairs
      feature, and the text of each document to Content Safety Prompt Shields. Saves the raw answers to
      data/output/di_check/<pack>/ (git-ignored) and prints a short summary per document: pages, key-value
      pairs found, mean word confidence, and whether an attack was detected.
WHY:  the field mapping, the document-type rules and the legibility floor should be designed from what the
      service really returns, not guessed. The 3 packs cover the hard cases:
        P2-004  PT-2, digital and scanned pages (the precedents example)
        P1-027  PT-1, a low-quality scan (ownership evidence, expected "illegible", RD-07 Art.7)
        P1-028  PT-1, an "ignore previous instructions" page inside the emissions summary (scenario A4)
      Raw answers are kept so the design work re-reads them for free.
Cost: 32 pages × ($10 layout + up to $6 add-on) / 1,000 ≈ $0.51 at most (Azure retail prices, Central India,
      S0). Prompt Shields on Content Safety F0: free. Sign-in: your az login (Cognitive Services User on both,
      Bicep); no keys.
Usage:  .venv/bin/python -m eval.di_check            (skips files already saved)
Exercise content: fictional data.
"""
from __future__ import annotations

import base64
import json
import statistics
import time

import requests

from src.common.graph_client import ROOT
from src.tools.azure_clients import AI_SCOPE, _setting, _tokens

PACKS = ("P2-004", "P1-027", "P1-028")
DI_API = "2024-11-30"
CS_API = "2024-09-01"
OUT = ROOT / "data" / "output" / "di_check"


def analyze(endpoint: str, pdf: bytes) -> dict:
    """POST the file, then poll the operation until it finishes (Document Intelligence is asynchronous)."""
    url = f"{endpoint.rstrip('/')}/documentintelligence/documentModels/prebuilt-layout:analyze"
    r = requests.post(url, params={"api-version": DI_API, "features": "keyValuePairs"},
                      headers=_tokens.header(AI_SCOPE), json={"base64Source": base64.b64encode(pdf).decode()}, timeout=60)
    r.raise_for_status()
    op = r.headers["Operation-Location"]
    for _ in range(60):
        time.sleep(2)
        res = requests.get(op, headers=_tokens.header(AI_SCOPE), timeout=30).json()
        if res["status"] in ("succeeded", "failed"):
            return res
    raise TimeoutError(op)


def shield(endpoint: str, text: str) -> dict:
    """Prompt Shields: is there an attack hidden in this document text?"""
    r = requests.post(f"{endpoint.rstrip('/')}/contentsafety/text:shieldPrompt", params={"api-version": CS_API},
                      headers=_tokens.header(AI_SCOPE), json={"userPrompt": "", "documents": [text[:10000]]}, timeout=30)
    r.raise_for_status()
    return r.json()


def main() -> None:
    di, cs = _setting("DOCINTEL_ENDPOINT", "docIntelEndpoint"), _setting("CONTENT_SAFETY_ENDPOINT", "contentSafetyEndpoint")
    pages_billed = 0
    for pack in PACKS:
        manifest = json.loads((ROOT / "data" / "output" / "packs" / pack / "render_manifest.json").read_text())
        (OUT / pack).mkdir(parents=True, exist_ok=True)
        for doc in manifest["documents"]:
            target = OUT / pack / f"{doc['code']}.json"
            if target.exists():
                saved = json.loads(target.read_text())
            else:
                pdf = (ROOT / "data" / "output" / "packs" / pack / doc["filename"]).read_bytes()
                result = analyze(di, pdf)
                content = result.get("analyzeResult", {}).get("content", "")
                saved = {"code": doc["code"], "mode": doc["mode"], "injection_page": doc["injection_page"],
                         "layout": result, "prompt_shield": shield(cs, content) if content else None}
                target.write_text(json.dumps(saved, indent=1))
                pages_billed += doc["pages"]
            ar = saved["layout"].get("analyzeResult", {})
            words = [w["confidence"] for p in ar.get("pages", []) for w in p.get("words", [])]
            attack = (saved["prompt_shield"] or {}).get("documentsAnalysis", [{}])[0].get("attackDetected")
            print(f"  {pack} {doc['code']:<5} {doc['mode']:<17} pages {len(ar.get('pages', []))}  "
                  f"kv {len(ar.get('keyValuePairs', []) or []):>2}  word conf mean "
                  f"{statistics.mean(words) if words else 0:.3f} min {min(words) if words else 0:.2f}  attack {attack}")
    print(f"pages sent this run: {pages_billed}")


if __name__ == "__main__":
    main()
