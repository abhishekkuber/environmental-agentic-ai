"""Cost per run, from the run's own records and the dated price book (Phase 4 C2; D-099; §3.12 Performance and cost).

WHAT: `facts_from_rows(rows, page_counts)` reads one run's audit rows (the Azure ledger or the in-memory sink of a
      laptop run) and its documents' page counts, and returns the FACTS that drive cost:
        model calls        deployment, prompt id and version, tokens in, out (and cached, when recorded)    measured
        pages read         sum of work.documents.page_count for the run                                     measured
        key-value add-on   on when any successful reading in the run was done by extract_document before
                           0.13.0 (the ledger's `tool_version`; no version recorded = on, as before D-132;
                           failed readings record no version and are left out of this choice, BF-V24)       measured
        reader calls       extract_document calls started; more than documents = retries                    measured
        Prompt Shields     text records (1 per 1,000 characters), from pages × CHARS_PER_PAGE              estimated
        semantic queries   search_rules calls with a question (ID lookups don't use the ranker)             measured
        embeddings         one per question search and one per find_precedents call, × EMBED_TOKENS         estimated
      `run_cost(facts, book)` prices them with eval/prices.yaml and returns the cost block: total at LIST price,
      what this subscription is BILLED now (free tiers applied: semantic ranker within 1,000 a month, Prompt Shields
      on F0), each component with its share, and which figures are estimates. `summarise(blocks)` gives a batch's
      count, mean, p50, p95, max and component shares. `facts_from_azure(run_id)` reads a hosted or recorded run.
      Retried reader calls are priced as an UPPER BOUND (average pages per document per retry): a call that timed
      out may or may not have been billed (BF-V05).
WHY:  the brief asks for cost per application and a cost model (§3.12, §5.1). Tokens alone miss most of the cost
      here: reading documents is about 96% of a run (A1: $0.1495, of which the model $0.0026). D-099 keeps prices out of
      the runtime; every figure carries the price book's date.
      Not included (shown apart in the report, not per run): the Copilot Studio side of an officer's questions
      (billed by Copilot Studio, not in our ledger), Functions and the hosted agent's compute, Azure SQL compute,
      logs, SharePoint and Dataverse (free tiers or licences), and fixed monthly costs (Container Registry).
      CHARS_PER_PAGE 410 and 0.61 records per page come from the 328 saved DI-002 answers (mean 408 characters).
TESTS: tests/test_cost_model.py (offline): A1's real run (6 model calls 4,542 in / 499 out, 5 documents, 9 pages,
      1 question search, 1 precedents search) costs $0.1495 at list price, model $0.0026; ID lookups aren't semantic;
      a retried reader call adds an upper bound and is flagged; readings by tool 0.13.0 (D-132) price no key-value
      add-on, readings by 0.12.0 or with no version still do, and a failed reading among 0.13.0 ones doesn't
      turn it on; billed-now drops the free tiers; summarise gives p95;
      chat-large is priced with its own meters; an unknown deployment is refused, not priced as zero.
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import math
import statistics

CHARS_PER_PAGE = 410          # DI-002: mean 408 characters per page over 328 documents
EMBED_TOKENS = 30             # a search question is one short sentence; embeddings are about 0.0001% of a run

PRICED_DEPLOYMENTS = ("chat-small", "chat-large")
KV_OFF_FROM = (0, 13, 0)      # D-132: extract_document 0.13.0 calls the reader without the key-value add-on


def _get(row, key):
    return row.get(key) if isinstance(row, dict) else getattr(row, key, None)


def facts_from_rows(rows, page_counts: list[int]) -> dict:
    """One run's cost facts from its audit rows and its documents' page counts."""
    calls, extract_started, semantic, embeds, versions = [], 0, 0, 0, []
    for r in rows:
        step, actor = _get(r, "step_name") or "", _get(r, "actor_type")
        if step.startswith("copilot."):                      # the officer's copilot use: Copilot Studio's bill
            continue
        if actor == "agent" and (_get(r, "tokens_in") or _get(r, "tokens_out")):
            calls.append({"deployment": _get(r, "model_deployment"), "prompt": f"{_get(r, 'prompt_id')} {_get(r, 'prompt_version')}",
                          "tokens_in": _get(r, "tokens_in") or 0, "tokens_out": _get(r, "tokens_out") or 0,
                          "cached_in": 0})
        if actor == "tool" and step == "intake.extract_document.finished":
            tc = json.loads(_get(r, "tool_calls") or "{}")
            if "error" not in json.loads(_get(r, "output_ref") or "{}"):    # a failed reading records no version
                versions.append(tc.get("tool_version"))
        if actor == "tool" and step.endswith(".started"):
            tc = json.loads(_get(r, "tool_calls") or "{}")
            name, args = tc.get("name"), tc.get("args", {})
            if name == "extract_document":
                extract_started += 1
            elif name == "search_rules" and "query" in args:
                semantic += 1
                embeds += 1
            elif name == "find_precedents":
                embeds += 1                                  # hybrid search, no semantic ranker (D-057)
    docs = len(page_counts)
    # on if any successful reading predates 0.13.0 or has no version; with no successful reading to go by, on (as
    # before D-132). A failed reading (BF-V24: the reader billed, then Prompt Shields refused) records no version,
    # so it doesn't count as an old reader.
    kv = (not versions) or any(not v or tuple(int(x) for x in str(v).split(".")[:3]) < KV_OFF_FROM for v in versions)
    return {"model_calls": calls, "pages": sum(page_counts), "documents": docs, "kv_addon": kv,
            "retried_reader_calls": max(0, extract_started - docs),
            "shield_records": sum(math.ceil(p * CHARS_PER_PAGE / 1000) for p in page_counts),
            "semantic_queries": semantic, "embedding_calls": embeds}


def run_cost(facts: dict, book: dict) -> dict:
    m = {k: v["per_unit"] for k, v in book["meters"].items()}
    by_prompt, model_usd, t_in, t_out = {}, 0.0, 0, 0
    for c in facts["model_calls"]:
        dep = c["deployment"]
        if dep not in PRICED_DEPLOYMENTS:
            raise ValueError(f"no price for deployment {dep!r}")          # never price an unknown model as zero
        usd = ((c["tokens_in"] - c["cached_in"]) * m[f"{dep}.input"] + c["cached_in"] * m[f"{dep}.cached_input"]
               + c["tokens_out"] * m[f"{dep}.output"])
        by_prompt[c["prompt"]] = round(by_prompt.get(c["prompt"], 0) + usd, 6)
        model_usd += usd
        t_in, t_out = t_in + c["tokens_in"], t_out + c["tokens_out"]
    avg_pages = facts["pages"] / facts["documents"] if facts["documents"] else 0
    addon = m["docintel.addon_page"] if facts.get("kv_addon", True) else 0.0
    retry_pages = facts["retried_reader_calls"] * avg_pages
    comp = {
        "model": {"usd": model_usd, "tokens_in": t_in, "tokens_out": t_out, "calls": len(facts["model_calls"]),
                  "by_prompt": by_prompt},
        "document_reading": {"usd": facts["pages"] * m["docintel.layout_page"], "pages": facts["pages"],
                             "documents": facts["documents"]},
        "kv_addon": {"usd": facts["pages"] * addon, "pages": facts["pages"] if addon else 0},
        "reader_retries": {"usd": retry_pages * (m["docintel.layout_page"] + addon),
                           "calls": facts["retried_reader_calls"], "upper_bound": True},
        "prompt_shields": {"usd": facts["shield_records"] * m["shields.text_record"],
                           "records": facts["shield_records"], "estimated": True, "free_tier_now": True},
        "semantic_ranker": {"usd": facts["semantic_queries"] * m["search.semantic_query"],
                            "queries": facts["semantic_queries"], "free_tier_now": True},
        "embeddings": {"usd": facts["embedding_calls"] * EMBED_TOKENS * m["embedding.input"],
                       "calls": facts["embedding_calls"], "estimated": True},
    }
    total = sum(c["usd"] for c in comp.values())
    billed = total - sum(c["usd"] for c in comp.values() if c.get("free_tier_now"))
    for c in comp.values():
        c["usd"] = round(c["usd"], 6)
    return {"price_version": book["fetched"], "list_price_usd": round(total, 4), "billed_now_usd": round(billed, 4),
            "components": comp,
            "share": {k: round(c["usd"] / total, 3) if total else 0.0 for k, c in comp.items()}}


def summarise(blocks: list[dict]) -> dict:
    """A batch: count, mean, p50, p95, max of the list price, and each component's share of the batch total."""
    if not blocks:
        return {"runs": 0}
    xs = sorted(b["list_price_usd"] for b in blocks)
    p95 = xs[min(len(xs) - 1, math.ceil(0.95 * len(xs)) - 1)]
    total = sum(xs)
    comp = {k: sum(b["components"][k]["usd"] for b in blocks) for k in blocks[0]["components"]}
    return {"runs": len(xs), "total_usd": round(total, 4), "mean_usd": round(statistics.mean(xs), 4),
            "p50_usd": round(statistics.median(xs), 4), "p95_usd": round(p95, 4), "max_usd": round(xs[-1], 4),
            "billed_now_usd": round(sum(b["billed_now_usd"] for b in blocks), 4),
            "share": {k: round(v / total, 3) if total else 0.0 for k, v in comp.items()},
            "price_version": blocks[0]["price_version"]}


def facts_from_azure(run_id: str) -> dict:
    """A hosted or recorded run, read from Azure SQL (the builder's sign-in; read only)."""
    from src.agents.azure import sql_connect
    cur = sql_connect()().cursor()
    cols = ("step_name", "actor_type", "model_deployment", "prompt_id", "prompt_version", "tokens_in", "tokens_out",
            "tool_calls", "output_ref")                     # output_ref: a failed reading's error (BF-V24)
    rows = [dict(zip(cols, r)) for r in cur.execute(
        f"SELECT {', '.join(cols)} FROM audit.agent_steps WHERE run_id = ? ORDER BY step_seq", str(run_id)).fetchall()]
    pages = [r[0] or 0 for r in cur.execute("SELECT page_count FROM work.documents WHERE run_id = ?",
                                            str(run_id)).fetchall()]
    return facts_from_rows(rows, pages)
