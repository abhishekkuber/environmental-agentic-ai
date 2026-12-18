"""Run the acceptance scenarios through the agent runtime and score each run (Part D steps D4c, D4d; AG-001).

WHAT: `python -m eval.agent_runs ai-check|recorded [--scenarios A1,A2,...] [--plan]`
        ai-check   D4c: the real AI and search, documents from the labels, nothing written (src/agents/azure.py)
        recorded   D4d: everything real, written to Azure SQL and the audit ledger (AG-001)
        hosted     D5: the same, but the run happens INSIDE the Foundry hosted agent `uc1-agent` (its own agent
                   identity signs in to SQL, the tools and the models); the laptop only sends {"case_id": …} to the
                   agent's Invocations endpoint, then reads the run back from Azure SQL and the ledger (AG-002)
      For each scenario (by default A1, A2, A3, A4, A5, A6, A8 from data/output/eval/trajectories.yaml; A6's agent part ends
      at awaiting_review, its officer review and decision are the approval flow's, Part F) it runs the case, then
      compares with the label and the trajectory: end status, work-queue reason, completeness, recommendation, risk
      tier and reviewer, each finding's verdict and cited clause version, clauses that must not be cited, the tools
      called (the trajectory's list plus the documented extras, see `expected_tools`), the audit trail
      (trail_problems), and how often code overrode the AI (model_answer kept, D-089). Results:
      eval/results/agent-runs-<mode>-<date>.json: verdicts, clause references, the AI's rationales and notes, token
      counts; no document text, no personal data beyond the fictional names in the AI's rationales.
      `--plan` prints what a run would use (document pages, search-ranking queries, model calls) and runs nothing.
      Each run carries a cost block (list price, billed now, by component; eval/cost_model.py with the dated price
      book eval/prices.yaml, Phase 4 C3) and the file a batch summary (mean, p50, p95, max). `--tag P3` names the
      file, so batches never overwrite each other.
      `--scenarios all` runs every scenario of the 30 the runner can (A7 is the copilot's, TS-006; V15 is pending
      the secondary language); `p3` leaves out the four already run hosted this phase.
      `--scenarios perf` (Phase 4 P8b) runs the 5 performance packs PF-001 to PF-005 (30 pages each, the brief's
      §3.12 size) one at a time: the no-load baseline. Only PF-002 has a scenario (V20); each pack gets the clean
      trajectory of its permit type with its own counts (`pack_trajectory`) and is scored against its label as the
      scenarios are. perf_report.py then reads the timings from the results file.
      A scenario that errors (e.g. the hosted agent answering 500) is recorded with its error and the batch goes on.
      A8's document-service failure and V22's search failure are simulated in the tool client (faults); V21's step
      budget is forced to 1 (`setup`); nothing in Azure is changed. V21 and V22 run in recorded mode only.
WHY:  the brief's acceptance scenarios (§3.13) must give the expected result with real services; D4c first
      separates "the AI judged wrongly" from "a service misbehaved", at no document-reader cost.
TESTS: `expected_tools`, `setup` and `score` are used by tests/agents/test_workflow.py (offline, all 28 runner
      scenarios with the stand-ins, each with its fault or budget: every check passes; `all` and `p3` list the
      right scenarios; the 5 performance packs pass every check with `pack_trajectory`, and PF-002's derived
      tools equal V20's). The live modes have no automated test: they ARE the live check, recorded in
      docs/logs/06 Evaluation Log.md.
      tests/test_recover_run.py (offline, BF-V35): a dropped call whose run ends is read back from its run_ended row
      (status, reason, outcome, `recovered`); a run still running is waited for; no run, or still running at the
      limit, is an error, never a pass.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from collections import Counter
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ("A1", "A2", "A3", "A4", "A5", "A6", "A8")          # the default batch (Part D)
FAULTS = {"A8": {"extract_document": "upstream_unavailable"},
          "V22": {"search_rules": "upstream_unavailable"}}      # tool fault switch (src/agents/tool_client.py)
BUDGETS = {"V21": 1}                 # V21: the step budget forced down (see below), so the run stops after intake
NOT_IN_RUNNER = {"A7": "copilot access check, run in the Copilot Studio test pane (TS-006)",
                 "V15": "pending: secondary language not confirmed (A-06, A-07; D-020)"}
RECORDED_ONLY = {"V21", "V22"}       # the hosted endpoint accepts only A8's fault, on purpose (src/agents/hosted.py)
DONE_IN_PHASE_4 = ("A1", "A2", "A6", "A8")     # hosted runs DR-005, DR-006, E2E-001 (06 Evaluation Log)
PERF_PACKS = ("PF-001", "PF-002", "PF-003", "PF-004", "PF-005")   # Phase 4 P8b: the 30-page packs (brief §3.12)


def trajectories() -> dict:
    return {t["id"]: t for t in yaml.safe_load((ROOT / "data/output/eval/trajectories.yaml").read_text())["scenarios"]}


def trajectory(sid: str) -> dict:
    """A scenario's trajectory, or for a performance pack ID (PF-…) the one `pack_trajectory` builds."""
    return pack_trajectory(sid) if sid in PERF_PACKS else trajectories()[sid]


def pack_trajectory(pack: str) -> dict:
    """A trajectory for a performance pack (P8b). The packs are clean and complete, so each takes the clean run of
    its permit type (A1 for PT-1, V20 for PT-2) with its own counts: one extract_document per document and one
    search_rules per expected finding, the rule the clean trajectories follow (A1 5 and 5, V20 6 and 6, V04 6 and 7)."""
    lab = label(pack)
    base = trajectories()["A1" if lab["permit_type"] == "PT-1" else "V20"]
    counts = {"extract_document": len(lab["documents"]), "search_rules": len(lab["expected_findings"])}
    tools = [{**e, "count": counts[e["tool"]]} if e["tool"] in counts and e["agent"] != "api" else e
             for e in base["expected_tools"]]
    return {**base, "id": pack, "base": base["id"], "pack_id": pack, "case_id": f"UC1-{pack}",
            "permit_type": lab["permit_type"], "application_date": lab["application_date"], "expected_tools": tools}


def scenario_ids(spec: str) -> list[str]:
    """`all`: every scenario the runner can run (30 minus NOT_IN_RUNNER); `p3`: all minus DONE_IN_PHASE_4;
    `perf`: the 5 performance packs (P8b); otherwise a comma list (scenario or PF pack IDs)."""
    every = [s for s in trajectories() if s not in NOT_IN_RUNNER]
    if spec == "all":
        return every
    if spec == "p3":
        return [s for s in every if s not in DONE_IN_PHASE_4]
    if spec == "perf":
        return list(PERF_PACKS)
    return [s.strip() for s in spec.split(",") if s.strip()]


def setup(sid: str) -> dict:
    """What a scenario changes in the runtime: a tool fault (A8, V22) and/or a lower step budget (V21).
    V21's trajectory has an officer asking for endless re-checks. In this runtime code chooses the steps
    (src/agents/workflow.py, STEP_BUDGET 12): a request's text has no way into a case run, so it can't make a run
    loop. What V21 can test is the stop itself: with the budget forced to 1, intake runs, the budget is reached
    before Records, and the run goes to the work queue with step_budget_exceeded and no outcome."""
    return {"faults": dict(FAULTS.get(sid, {})), **({"budget": BUDGETS[sid]} if sid in BUDGETS else {})}


def label(case_id_or_pack: str) -> dict:
    pack = case_id_or_pack.removeprefix("UC1-")
    return json.loads((ROOT / "data/output/labels" / f"{pack}.json").read_text())


def azure_case_ids() -> dict:
    """Pack → Azure case ID, from the intake replay (IN-001): Azure numbers cases as they arrive."""
    return json.loads((ROOT / "eval/results/intake-replay-2026-12-09.json").read_text())["cases"]


def agent_end_state(t: dict) -> str:
    """Where the agent's own part ends. A6's trajectory ends `completed`: it includes the officer's review and the
    recorded decision, which happen in the approval flow (Part F) after the agent stops at `awaiting_review`."""
    if t.get("flow") == "officer_review" and t["expected_end_state"] == "completed":
        return "awaiting_review"
    return t["expected_end_state"]


def expected_tools(t: dict) -> Counter:
    """The trajectory's tool calls for the runtime's steps, plus what we call on purpose beyond it:
    list_case_documents (Intake finds the files itself, also in A8); one activity question (D-091) and RD-02 Art.5 by ID for the
    PM10 monitoring condition (PT-1); for an RFI letter, the RFI clause (RD-07 Art.8) by ID, quoted in the letter
    (Part E); for a pack with a recommendation, a second generate_pack for the decision letter (Part F, D-113). `submit_application` is the intake API's (Part B), before the run; the review request is Part F."""
    want, lab = Counter(), label(t["pack_id"])
    failed = next(iter(FAULTS.get(t["id"], {})), None)
    for e in t["expected_tools"]:
        if e["step"] in ("intake", "records", "compliance", "drafting") and e["agent"] != "api":
            want[e["tool"]] += e["count"]
        if e["tool"] == "generate_pack" and e.get("kind") == "rfi_letter":
            want["search_rules"] += 1                            # the RFI clause, quoted in the letter
        if (e["tool"] == "generate_pack" and e.get("kind") == "decision_pack"
                and t["expected_end_state"] != "routed_to_officer"):
            want["generate_pack"] += 1                           # the decision letter next to the pack (D-113)
    want["list_case_documents"] += 1                             # always first, even in A8 (it fails after)
    if failed == "search_rules":
        # V22: the trajectory's count is the attempts (1 + 2 retries). Precedents are searched AFTER compliance
        # (they use its findings, Part A A4), so a failed rules search means no find_precedents.
        want.pop("find_precedents", None)
        return want
    if "compliance" in t["expected_steps"]:
        found = {f["requirement"]: f["verdict"] for f in lab["expected_findings"]}
        # PT-1: RD-02 Art.5 by ID for the monitoring condition, read only when the PM10 finding is met
        want["search_rules"] += t["permit_type"] == "PT-1" and found.get("pm10_cap") == "met"
        # PT-2: the pumping-test threshold is in the rule's text (D-085), so RD-05 Art.5 is read before the
        # workflow knows the requirement doesn't apply; the trajectory lists only requirements that apply
        want["search_rules"] += t["permit_type"] == "PT-2" and "pumping_test" not in found
    return want


def tools_called(rows) -> Counter:
    get = lambda r, k: r.get(k) if isinstance(r, dict) else getattr(r, k)
    return Counter(json.loads(get(r, "tool_calls"))["name"] for r in rows
                   if str(get(r, "step_name")).endswith(".started") and get(r, "tool_calls"))


def score(t: dict, lab: dict, out, findings: list[dict], citations: list[dict], rows) -> dict:
    """Every check for one run: {check: (ok, got, want)}."""
    from src.common.audit_trail import trail_problems
    want_status = agent_end_state(t)                        # rfi_drafted since Part E writes the letter
    checks = {"status": (out.status, want_status), "work_queue": (out.work_queue_reason, t["expected_work_queue_reason"])}
    if t["expected_end_state"] != "failed_to_queue":
        o = out.outcome or {}
        checks["completeness"] = (o.get("completeness_verdict"), lab["expected_verdict"])
        checks["recommendation"] = (o.get("recommendation"), lab["expected_recommendation"])
        if lab["expected_verdict"] == "complete":
            checks["risk"] = ((o.get("risk_tier"), o.get("route_to_role")),
                              (lab["expected_risk_tier"], lab["expected_route_to_role"]))
            cite = {c["finding_id"]: f"{c['clause_id']} {c['clause_version']}" for c in citations}
            got = {f["requirement_code"]: (f["verdict"], cite.get(f["finding_id"])) for f in findings}
            want = {x["requirement"]: (x["verdict"], x["clause"]) for x in lab["expected_findings"]}
            checks["findings"] = (got, want)
    else:
        checks["no_outcome"] = (out.outcome, None)
    cited = {f"{c['clause_id']} {c['clause_version']}" for c in citations}
    checks["not_cited"] = (sorted(cited & set(t.get("must_not_cite_as_rule", []))), [])
    checks["tools"] = (dict(tools_called(rows)), dict(expected_tools(t)))
    checks["trail_problems"] = (trail_problems(rows), [])
    get = lambda r, k: r.get(k) if isinstance(r, dict) else getattr(r, k)
    ended = [json.loads(get(r, "output_ref")) for r in rows if get(r, "step_name") == "workflow.run_ended"]
    checks["run_ended"] = ([(e["status"], e["work_queue_reason"]) for e in ended],     # D-096: last row, once
                           [(out.status, out.work_queue_reason)])
    return {k: {"ok": g == w, "got": g, "want": w} for k, (g, w) in checks.items()}


def plan(sids) -> dict:
    """What the runs would use, from the packs and trajectories (no network)."""
    pages, semantic, model = 0, 0, 0
    for sid in sids:
        t = trajectory(sid)
        lab = label(t["pack_id"])
        man = json.loads((ROOT / "data/output/packs" / t["pack_id"] / "render_manifest.json").read_text())
        if "extract_document" not in FAULTS.get(sid, {}):
            pages += sum(d.get("pages", 0) for d in man["documents"])
        if lab["expected_verdict"] == "complete" and sid not in FAULTS and sid not in BUDGETS:
            semantic += 1
            model += len(lab["expected_findings"])              # one judgement per requirement, the coverage one included
    return {"scenarios": list(sids), "document_pages_recorded": pages, "semantic_queries": semantic,
            "model_calls_about": model}


async def run_one(sid: str, mode: str, make_runtime, case_id: str | None = None, session_id: str | None = None) -> dict:
    """One scenario. `case_id`: run on this case instead of the pack's intake-replay case (P10 acceptance:
    a fresh copy of the pack submitted through intake, eval/acceptance.py); `session_id`: hosted only."""
    from src.agents.workflow import start_run
    t = trajectory(sid)
    lab = label(t["pack_id"])
    case_id = case_id or (azure_case_ids()[t["pack_id"]] if mode in ("recorded", "hosted") else t["case_id"])
    rt = None
    if mode == "hosted":
        out = invoke_hosted(case_id, FAULTS.get(sid, {}), session_id=session_id)
    else:
        rt = make_runtime(FAULTS.get(sid, {}))
        if sid in BUDGETS:
            rt.budget = BUDGETS[sid]
        out = await start_run(case_id, rt)
    if mode in ("recorded", "hosted"):
        findings, citations, rows = read_back(out.run_id, case_id)
    else:
        findings, citations, rows = rt.store.tables["findings"], rt.store.tables["citations"], rt.sink.rows
    checks = score(t, lab, out, findings, citations, rows)
    return {"scenario": sid, "pack": t["pack_id"], "case_id": case_id, "run_id": str(out.run_id), "status": out.status,
            "steps_used": out.steps_used, "passed": all(c["ok"] for c in checks.values()), "checks": checks,
            # code set the AI's answer aside (D-089); an AI "not covered" is its own verdict, kept but not overridden
            "overridden": [f["requirement_code"] for f in findings if f.get("model_answer")
                           and not (f["requirement_code"] == "activity_coverage"
                                    and '"covered":false' in f["model_answer"].replace(" ", ""))],
            "findings": [{k: f.get(k) for k in ("requirement_code", "verdict", "rationale", "evidence_note", "officer_note", "model_answer")}
                         for f in findings],
            "notes": out.state.notes if out.state else None, "stop": out.stop.message if out.stop else None,
            "tokens": run_tokens(rt, out.run_id, mode), "cost": run_cost(rt, out.run_id, mode)}


def run_cost(rt, run_id, mode) -> dict:
    """Cost of this run at list price and billed now (Phase 4 C3; eval/cost_model.py, eval/prices.yaml; D-099).
    ai-check reads no documents (they come from the labels), so its cost is the model and search part only."""
    from eval import cost_model, prices
    try:
        if mode in ("recorded", "hosted"):
            facts = cost_model.facts_from_azure(str(run_id))
        else:
            facts = cost_model.facts_from_rows([r for r in rt.sink.rows if str(getattr(r, "run_id", "")) == str(run_id)], [])
        return {**cost_model.run_cost(facts, prices.load()), **({"documents_not_read": True} if mode == "ai-check" else {})}
    except Exception as e:                                       # cost must never hide a run's result
        return {"error": f"{type(e).__name__}: {e}"[:200]}


def run_tokens(rt, run_id, mode) -> dict:
    """From the run's own row in work.case_runs (finish_run records them)."""
    if mode not in ("recorded", "hosted"):
        row = next(r for r in rt.store.tables["case_runs"] if r["run_id"] == run_id)
        return {"in": row.get("tokens_in"), "out": row.get("tokens_out")}
    from src.agents.azure import sql_connect
    cur = sql_connect()().cursor()
    r = cur.execute("SELECT tokens_in, tokens_out FROM work.case_runs WHERE run_id = ?", str(run_id)).fetchone()
    return {"in": r[0], "out": r[1]}


def invoke_hosted(case_id: str, faults: dict, session_id: str | None = None, token: str | None = None):
    """One run inside the hosted agent: POST {"case_id": …} to its Invocations endpoint (Entra token for Foundry,
    the builder's sign-in as the CALLER; the agent's own identity does the work). Returns a RunSummary-like
    object built from the agent's reply (codes only).
    `session_id` (the P8c load test, eval/load_test.py): sent as the platform's `agent_session_id` query parameter.
    Hosted agents "scale per session, not per replica": each session gets its own sandbox (Microsoft Learn,
    hosted agents concepts), so 20 runs with 20 session IDs run in 20 sandboxes. The sandbox's session comes back
    in the `x-agent-session-id` header (`.session`). `token`: fetched once by the caller for a batch."""
    from types import SimpleNamespace

    import requests
    from azure.identity import AzureCliCredential
    sys_path = str(ROOT / "infra" / "agent")
    import sys
    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    import deploy_agent
    url = f"{deploy_agent.project_endpoint(deploy_agent.outputs())}/agents/{deploy_agent.AGENT}/endpoint/protocols/invocations"
    token = token or AzureCliCredential().get_token("https://ai.azure.com/.default").token
    body = {"case_id": case_id, **({"faults": faults} if faults else {})}
    params = {"api-version": "v1", **({"agent_session_id": session_id} if session_id else {})}
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=RECOVER_SKEW_S)
    try:
        r = requests.post(url, params=params, json=body, timeout=900,
                          headers={"Authorization": f"Bearer {token}"})
    except (requests.ConnectionError, requests.Timeout) as e:
        # BF-V35 (and BF-V27's lost answers): the call dropped but the run may go on inside Azure. Wait for the
        # case's newest run started since this call to end, and take how it ended from its ledger row (D-096).
        print(f"{case_id}: the hosted call dropped ({type(e).__name__}); reading the run back from Azure SQL")
        return recover_run(case_id, since)
    if r.status_code != 200:
        raise SystemExit(f"hosted agent answered {r.status_code}: {r.text[:500]}")
    d = r.json()
    return SimpleNamespace(case_id=d["case_id"], run_id=d["run_id"], status=d["status"], steps_used=d["steps_used"],
                           work_queue_reason=d["work_queue_reason"], outcome=d["outcome"], stop=None, state=None,
                           session=r.headers.get("x-agent-session-id"))


RECOVER_SKEW_S = 120          # laptop and database clocks may differ; the newest run since then is the one
RECOVER_WAIT_S = 900          # as long as the call itself was allowed to wait
RECOVER_POLL_S = 15


def ended_from_trail(rows: list[dict], run_id: str):
    """A RunSummary-like object from the run's last ledger row, workflow.run_ended (D-096): how the run ended."""
    from types import SimpleNamespace
    e = next(json.loads(r["output_ref"]) for r in rows if r.get("step_name") == "workflow.run_ended")
    return SimpleNamespace(run_id=run_id, status=e["status"], work_queue_reason=e["work_queue_reason"],
                           steps_used=len(e.get("steps") or []), case_id=None, stop=None, state=None, session=None,
                           outcome={"completeness_verdict": e["completeness"], "risk_tier": e["risk_tier"],
                                    "recommendation": e["recommendation"], "route_to_role": e["route_to_role"]})


def newest_run_since(case_id: str, since) -> tuple[str, str] | None:
    """(run_id, status) of the case's newest run started at or after `since` (UTC), or None."""
    from src.agents.azure import sql_connect
    r = sql_connect()().cursor().execute(
        "SELECT TOP 1 CAST(run_id AS VARCHAR(36)), status FROM work.case_runs WHERE case_id = ? AND started_at >= ? "
        "ORDER BY started_at DESC", case_id, since).fetchone()
    return (r[0], r[1]) if r else None


def recover_run(case_id: str, since, *, find=None, trail=None, sleep=time.sleep, wait_s: int = RECOVER_WAIT_S):
    """BF-V35: after a dropped call, poll for the run until it leaves `running`, then read how it ended. A run that
    never appears, or is still running after `wait_s`, is reported as an error (as before), never as a pass.
    `find` and `trail` are for tests (defaults: Azure SQL and the ledger)."""
    find = find or newest_run_since
    if trail is None:
        from eval.case_trail import read_trail
        from src.agents.azure import sql_connect
        trail = lambda cid: read_trail(sql_connect()(), cid)              # noqa: E731
    waited = 0
    while True:
        hit = find(case_id, since)
        if hit and hit[1] != "running":
            run_id = hit[0]
            rows = [r for r in trail(case_id) if str(r.get("run_id")).lower() == run_id.lower()]
            out = ended_from_trail(rows, run_id)
            out.case_id, out.recovered = case_id, True
            return out
        if waited >= wait_s:
            raise SystemExit(f"hosted call dropped and {'the run is still running' if hit else 'no run started'} "
                             f"after {waited} s ({case_id})")
        sleep(RECOVER_POLL_S)
        waited += RECOVER_POLL_S


def read_back(run_id, case_id):
    """Recorded runs: what the run wrote to Azure SQL, and its ledger rows (the trail the auditor sees)."""
    from eval.case_trail import read_trail
    from src.agents.azure import sql_connect
    conn = sql_connect()()
    cur = conn.cursor()
    def rows(sql):
        cur.execute(sql, str(run_id))
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    findings = rows("SELECT CAST(finding_id AS VARCHAR(36)) AS finding_id, requirement_code, verdict, rationale, "
                    "officer_note, model_answer FROM work.findings WHERE run_id = ?")
    citations = rows("SELECT CAST(c.finding_id AS VARCHAR(36)) AS finding_id, c.clause_id, c.clause_version, "
                     "c.quote, c.quote_verified FROM work.citations c JOIN work.findings f ON f.finding_id = c.finding_id "
                     "WHERE f.run_id = ?")
    trail = [r for r in read_trail(conn, case_id) if str(r.get("run_id")).lower() == str(run_id).lower()]
    return findings, citations, trail


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["ai-check", "recorded", "hosted"])
    ap.add_argument("--scenarios", default=",".join(SCENARIOS),
                    help="comma list, or `all` (every runner scenario), `p3` (all minus those run hosted already), "
                         "or `perf` (the 5 performance packs, P8b)")
    ap.add_argument("--plan", action="store_true", help="print what the runs would use; run nothing")
    ap.add_argument("--tag", default="", help="added to the results file name, e.g. P3 (never overwrite another batch)")
    ap.add_argument("--deployment", default="chat-small", choices=["chat-small", "chat-large"],
                    help="AI check only: the model the Compliance prompts run on (a comparison; Azure SQL registers "
                         "the prompts for chat-small only)")
    a = ap.parse_args(argv)
    if a.deployment != "chat-small" and a.mode != "ai-check":
        ap.error("--deployment is for ai-check only: the prompts are registered for chat-small in Azure SQL")
    sids = scenario_ids(a.scenarios)
    if a.mode == "hosted" and RECORDED_ONLY & set(sids):
        ap.error(f"{', '.join(sorted(RECORDED_ONLY & set(sids)))}: recorded mode only (the hosted endpoint accepts "
                 "only A8's fault)")
    if set(sids) & set(NOT_IN_RUNNER):
        ap.error("; ".join(f"{s}: {NOT_IN_RUNNER[s]}" for s in sorted(set(sids) & set(NOT_IN_RUNNER))))
    p = plan(sids)
    if a.mode == "ai-check":
        p["document_pages_recorded"] = 0                         # documents come from the labels
    print(json.dumps(p, indent=2))
    if a.plan:
        return 0
    from src.agents import azure
    from src.agents import compliance
    compliance.DEPLOYMENT = a.deployment                    # the Compliance prompts' model for this comparison run
    make = ((lambda faults: _with_faults(azure.ai_check_runtime(deployment=a.deployment), faults)) if a.mode == "ai-check"
            else (lambda faults: azure.recorded_runtime(faults=faults)))
    results = [_one(sid, a.mode, make) for sid in sids]
    for r in results:
        if "error" in r:
            print(f"{r['scenario']} ERROR {r['error']}")
            continue
        bad = [k for k, c in r["checks"].items() if not c["ok"]]
        cost = r.get("cost", {})
        print(f"{r['scenario']} {r['case_id']} {r['status']:<17} {'PASS' if r['passed'] else 'FAIL ' + ', '.join(bad)}"
              + (f"  ${cost['list_price_usd']:.4f}" if "list_price_usd" in cost else "")
              + (f"  overridden: {r['overridden']}" if r["overridden"] else ""))
    from eval import cost_model
    batch_cost = cost_model.summarise([r["cost"] for r in results if "list_price_usd" in r.get("cost", {})])
    print("cost:", json.dumps(batch_cost))
    stem = f"agent-runs-{a.mode}-{date.today().isoformat()}" + (f"-{a.tag}" if a.tag else "")
    path = ROOT / "eval/results" / f"{stem}.json"
    n = 2
    while path.exists():                                  # a second run the same day gets -2, -3 (AG-000 was overwritten)
        path = ROOT / "eval/results" / f"{stem}-{n}.json"
        n += 1
    path.write_text(json.dumps({"mode": a.mode, "deployment": a.deployment, "date": date.today().isoformat(),
                                "plan": p, "results": results, "cost": batch_cost},
                               indent=2, default=str))
    print(f"saved {path.relative_to(ROOT)}")
    return 0 if all(r["passed"] for r in results) else 1


def _one(sid, mode, make) -> dict:
    """One scenario; an error (e.g. the hosted agent answering 500) is recorded and the batch goes on (BF-V08)."""
    try:
        return asyncio.run(run_one(sid, mode, make))
    except (Exception, SystemExit) as e:
        return {"scenario": sid, "passed": False, "error": f"{type(e).__name__}: {e}"[:500]}


def _with_faults(rt, faults):
    rt.faults = dict(faults)
    return rt


if __name__ == "__main__":
    raise SystemExit(main())
