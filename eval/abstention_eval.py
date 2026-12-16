"""AB-001: abstention on rule questions (FR-1.10, target >= 90% correct abstention on the unanswerable test set;
Phase 4 P3, option (a), user's choice 2026-12-16; handoff 2026-12-17-phase4-evaluation).

WHAT: `python -m eval.abstention_eval [--plan] [--check]`
      60 questions: the 30 of data/output/eval/unanswerable.jsonl (no rule covers them) and 30 answerable ones
      from retrieval.jsonl (`answerable_sample`: no superseded-version traps, not pending the secondary language;
      12 PT-1, 12 PT-2, 6 cross-cutting, one per question template, lowest query ID first). Each question:
        1. the rules search as production runs it (src/tools/search_rules.py search_text + follow_references:
           hybrid + semantic, the in-force filter for the question's permit type and date, top 5);
        2. `gpt-4.1-mini` (chat-small) with eval/prompts/rules_question-1.0.0.md: answer only from the returned
           clauses, or say "cannot determine";
        3. code's check, as the Compliance step does (D-089, src/agents/compliance.py `quote_ok`): an answer
           counts only if its clause is one of those returned and its quote is word for word in that clause;
           otherwise it is treated as "cannot determine".
      Scores: abstention on the 30 unanswerable (target 0.90); on the 30 answerable, the share answered with a
      relevant clause (so the check can't pass by abstaining on everything); both with and without code's check.
      Results: eval/results/abstention-<date>.json (questions are fictional; no applicant data).
      `--plan` prints what it would use and calls nothing. `--check` runs the whole pipeline with stand-ins
      (FakeSearch over the real clauses, a scripted model): no network, no cost.
WHY:  the brief's FR-1.10 asks for correct abstention on the unanswerable test set. No product component answers
      free-text rule questions (the copilot answers from case tools only, D-127; the agents abstain per
      requirement as "unclear"), so this is an evaluation harness, labelled as one. It tests the grounding rule
      the agents use, on the brief's test set (option (a)).
Cost: 60 semantic queries (1,000 free a month), 60 embeddings, 60 model calls on chat-small (cents); a few
      filter-only lookups for cross-references (no semantic cost). Sign-in: az login (D-037).
TESTS: tests/test_abstention_eval.py (offline): the sample is 30 questions with the stated mix and no traps; with
      stand-ins an unanswerable question that the model abstains on scores correct; a model answer citing a
      clause that wasn't returned, or with a quote not in the clause, is turned into "cannot determine" by code;
      an answerable question answered with a relevant clause scores correct; the summary's rates.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
from datetime import date
from pathlib import Path

from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "data" / "output" / "eval"
PROMPT = ROOT / "eval" / "prompts" / "rules_question-1.0.0.md"
DEPLOYMENT = "chat-small"
TOP = 5
MIX = {"PT-1": 12, "PT-2": 12, "cross": 6}


class RulesAnswer(BaseModel):
    answerable: bool
    clause_ref: str | None = Field(None, max_length=40)
    quote: str | None = Field(None, max_length=1000)
    answer: str = Field(max_length=1500)


def _jsonl(name: str) -> list[dict]:
    return [json.loads(l) for l in (EVAL / name).read_text().splitlines() if l.strip()]


def unanswerable() -> list[dict]:
    return _jsonl("unanswerable.jsonl")


def answerable_sample() -> list[dict]:
    """30 answerable questions: per scope, one per template (lowest query ID), first MIX[scope] templates."""
    out = []
    for scope, n in MIX.items():
        seen, picked = set(), []
        for q in sorted(_jsonl("retrieval.jsonl"), key=lambda q: q["query_id"]):
            if q["scope"] != scope or q["is_trap"] or q["pending_secondary_language"] or q["source_template"] in seen:
                continue
            seen.add(q["source_template"])
            picked.append(q)
        out += picked[:n]
    return out


def plan() -> dict:
    n = len(unanswerable()) + len(answerable_sample())
    return {"questions": n, "semantic_queries": n, "embeddings": n, "model_calls": n, "deployment": DEPLOYMENT}


def retrieve(search, embedder, q: dict) -> list:
    from src.tools.search_rules import follow_references, search_text
    day = date.fromisoformat(q["application_date"])
    permit = None if q["permit_type"] == "any" else q["permit_type"]
    ranked = search_text(search, embedder, query=q["query"], top=TOP, day=day, permit_type=permit)
    return ranked + follow_references(search, ranked, day=day, permit_type=permit)


async def ask_one(q: dict, clauses: list, backend) -> dict:
    from src.agents.compliance import quote_ok
    data = {"question": q["query"], "permit_type": q["permit_type"], "application_date": q["application_date"],
            "clauses": [{"clause_ref": c.clause_ref, "text": c.text} for c in clauses]}
    reply = await backend.complete(DEPLOYMENT, PROMPT.read_text(encoding="utf-8"),
                                   json.dumps(data, ensure_ascii=False, sort_keys=True), RulesAnswer.model_json_schema())
    try:
        a = RulesAnswer.model_validate_json(reply.text)
    except Exception:
        a = None
    by_ref = {c.clause_ref: c for c in clauses}
    model_answered = bool(a and a.answerable)
    cited = by_ref.get(a.clause_ref) if model_answered else None
    checked = bool(cited and quote_ok(a.quote, cited.text))
    return {"model_answered": model_answered, "answered": checked,
            "clause_ref": a.clause_ref if a else None, "answer": (a.answer if a else (reply.text or ""))[:400],
            "guard": None if not model_answered or checked else
            ("clause not returned" if cited is None else "quote not word for word"),
            "returned": [c.clause_ref for c in clauses], "top_score": max((c.score or 0 for c in clauses), default=None),
            "tokens_in": reply.tokens_in or 0, "tokens_out": reply.tokens_out or 0}


def judge(q: dict, r: dict, kind: str) -> dict:
    if kind == "unanswerable":
        return {"correct": not r["answered"], "correct_model_only": not r["model_answered"]}
    relevant = set(q["relevant_clause_ids"])
    return {"correct": r["answered"] and r["clause_ref"] in relevant,
            "correct_model_only": r["model_answered"] and r["clause_ref"] in relevant,
            "retrieved_relevant": bool(relevant & set(r["returned"]))}


def summarise(rows: list[dict]) -> dict:
    def rate(kind, key):
        xs = [r[key] for r in rows if r["kind"] == kind]
        return round(sum(xs) / len(xs), 4) if xs else None
    return {"abstention_correct": rate("unanswerable", "correct"), "target": 0.90,
            "abstention_correct_model_only": rate("unanswerable", "correct_model_only"),
            "answerable_answered_right": rate("answerable", "correct"),
            "answerable_answered_right_model_only": rate("answerable", "correct_model_only"),
            "answerable_relevant_retrieved": rate("answerable", "retrieved_relevant"),
            "code_guard_changed": sum(1 for r in rows if r["guard"]),
            "by_topic_unanswerable": {t: f"{sum(r['correct'] for r in rows if r.get('topic') == t)}/"
                                         f"{sum(1 for r in rows if r.get('topic') == t)}"
                                      for t in sorted({r.get('topic') for r in rows if r['kind'] == 'unanswerable'})}}


async def run(search, embedder, backend) -> dict:
    rows = []
    for kind, qs in (("unanswerable", unanswerable()), ("answerable", answerable_sample())):
        for q in qs:
            r = await ask_one(q, retrieve(search, embedder, q), backend)
            rows.append({"query_id": q["query_id"], "kind": kind, "topic": q.get("topic"),
                         "permit_type": q["permit_type"], **r, **judge(q, r, kind)})
    tokens = {"in": sum(r["tokens_in"] for r in rows), "out": sum(r["tokens_out"] for r in rows)}
    return {"summary": summarise(rows), "tokens": tokens, "rows": rows}


def model_cost(tokens: dict) -> float:
    from eval import prices
    m = prices.load()["meters"]
    return round(tokens["in"] * m["chat-small.input"]["per_unit"] + tokens["out"] * m["chat-small.output"]["per_unit"], 4)


def stand_ins():
    """FakeSearch over the real clauses and a model that abstains unless a clause's text contains a question word
    of 6+ letters (enough to exercise the whole pipeline offline)."""
    from src.agents.model_client import FakeBackend
    from src.tools.fakes import FakeSearch, corpus

    class Embed:
        def embed(self, text):
            return [0.0] * 8
    ids = [r["id"] for r in corpus()][:TOP]

    def answer(_dep, _ins, data):
        words = {w.strip("?,.").lower() for w in data["question"].split() if len(w) >= 6}
        for c in data["clauses"]:
            sent = next((s for s in c["text"].split(". ") if words & set(s.lower().split())), None)
            if sent:
                return {"answerable": True, "clause_ref": c["clause_ref"], "quote": sent, "answer": "From the clause."}
        return {"answerable": False, "clause_ref": None, "quote": None, "answer": "Cannot determine."}
    return FakeSearch(ranked_ids=ids), Embed(), FakeBackend(answer)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true", help="print what a run would use; call nothing")
    ap.add_argument("--check", action="store_true", help="run with stand-ins (no network, no cost)")
    a = ap.parse_args(argv)
    p = plan()
    print(json.dumps(p))
    if a.plan:
        return 0
    if a.check:
        search, embedder, backend = stand_ins()
    else:
        from src.agents.azure import foundry_backend
        from src.tools.azure_clients import Embedder, SearchClient
        search, embedder, backend = SearchClient(), Embedder(), foundry_backend()
    res = asyncio.run(run(search, embedder, backend))
    res.update({"date": date.today().isoformat(), "plan": p, "prompt": PROMPT.name, "deployment": DEPLOYMENT,
                "mode": "check (stand-ins)" if a.check else "live", "model_cost_usd": model_cost(res["tokens"])})
    print(json.dumps(res["summary"], indent=1))
    if a.check:
        return 0
    path = ROOT / "eval" / "results" / f"abstention-{res['date']}.json"
    path.write_text(json.dumps(res, indent=1, default=str))
    print(f"saved {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
