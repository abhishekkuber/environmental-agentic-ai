"""The agent runtime: one case, start to a draft for the officer, as an Agent Framework workflow (Part D step D3e,
Part E step E3; §3.8 orchestration; D-078 to D-092, D-095, D-096, D-101 to D-108; scenarios A1 to A5, A8).

WHAT: `await start_run(case_id, rt)` → RunSummary. `rt` (Runtime) holds the outside pieces: the store (work.*),
      the audit sink, the tool transport, the model backend, the prompt register, the requirement catalogue, the
      config and the case lookup. Tests pass stand-ins; D4 passes the Azure ones.
        0a. other runs whose container died (no sign of life for 15 minutes) are ended and queued for a person
           (BF-V27, D-138, infra/sql/stalled_runs.sql). A dead container can't report itself; the next run does.
        0. start: a row in work.case_runs (status running); the prompt check for every prompt the run may use
           (refused → stopped before any model cost);
        1. the workflow (WorkflowBuilder, one executor per step, D-088), edges decide where the case goes:
             Intake ──complete──> Records ──> Compliance (+ Records' precedents) ──> Risk ──> Draft ──> Finish
               ├─incomplete─────────────────────────────────────────────────────────────> Draft ──> Finish
               └─stopped (any step) ─────────────────────────────────────────────────────────────> Finish
           Draft (Part E, D-101, D-106): a decision pack after Risk, an RFI letter for an incomplete pack, none for a
           stopped run; it calls generate_pack and writes work.drafts (src/agents/drafting.py).
           Each executor is one supervisor step (A-35); a run may use at most STEP_BUDGET (12).
        2. Finish writes how the run ended:
             complete                  → outcome (tier, reviewer, recommendation), status awaiting_review
             incomplete                → outcome request_information, no tier (A-34), RFI letter drafted,
                                         status rfi_drafted (Part E; routed_to_officer if also an injection, V19)
             hidden instruction found  → the case is still assessed; no recommendation; work queue
                                         injection_suspected; status routed_to_officer (D-087)
             no rule covers activity   → the other requirements are assessed; no recommendation; work queue
                                         activity_not_covered; status routed_to_officer (A5, D-095). Both
                                         this and an injection: injection_suspected, the message says both.
             stopped                   → NO outcome, no recommendation (never a partial decision, A8); work queue
                                         with a plain-language message; status failed_to_queue
      Why a run stops, and the work-queue reason:
             a tool still failing after 2 retries (temporary)      dependency_failure   (A8)
             a rule or setting that can't be read                   validation_failure
               (rule_unreadable, risk config) or the database refused a write
             a prompt that fails the register check, any other      other
               tool error (not found, forbidden), an unexpected crash
             more steps than the budget                             step_budget_exceeded
      Every work-queue item has a matching audit `system_event` row naming it. A re-run is a new run.
        3. the last ledger row of every run, `workflow.run_ended` (D-096): status, completeness, recommendation,
           tier, route, work-queue reason, steps and tokens, so the trail alone shows how the run ended.
        3b. earlier runs' open work-queue items for the case are closed as 'superseded' (BF-V34, D-136), with a
           `workflow.queue_superseded` row when there were any (before run_ended, which stays the last row).
        4. one JSON log line of dashboard figures, `uc1.run_metrics` (D-135, src/agents/run_metrics.py): sent to
           Application Insights by the Foundry host, so the dashboard never reads the database.
WHY:  the brief wants a fixed, bounded orchestration with every step on record, failures handed to a person
      after bounded retries, and no decision issued by the AI (§3.8, §3.13 A8, FR-1.19). The steps stay plain
      functions (tested alone in D3c and D3d); the workflow only decides the order and the ending.

FLOW (A8, UC1-P2-005, document reader down):
      start      case_runs row (running); 3 prompts pass the check
      Intake     list_case_documents → 6 files; extract_document("application_form.pdf") fails 3 times
                 (waits 1 s, 3 s; 6 audit rows) → ToolCallFailed(upstream_unavailable)
      Finish     work_queue dependency_failure, context {failed_tool: extract_document, file:
                 application_form.pdf, attempts: 3, completed_steps: [], message: "The document reader
                 (Document Intelligence) didn't answer for application_form.pdf after 3 attempts. ..."};
                 system_event "workflow.work_queue"; no outcome; status failed_to_queue; steps_used 1

TESTS (tests/agents/test_workflow.py, stand-ins as D3c/D3d):
  - all 28 scenarios the runner runs (A1 to A8 and V01 to V22, without A7 and V15) end as their trajectories say
    (status, work queue, outcome, citations), with the tool calls trajectories.yaml lists plus the documented
    extras (eval/agent_runs.py expected_tools); A5: activity_coverage unclear, no recommendation, work queue
    activity_not_covered (D-095); V21 (budget 1) stops after intake with step_budget_exceeded; V22 (rules
    search down) goes to the work queue after 3 attempts with no findings;
  - every run, stopped or not, ends with one workflow.run_ended row that matches work.case_runs (D-096);
  - all 105 packs: status, completeness, tier, reviewer and recommendation equal the labels; trail_problems 0;
  - each stop reason: permanent tool error, unreadable rule, database refusal, edited prompt, risk config, budget;
    none leaves an outcome row; each has exactly one work-queue item and one system_event (a stopped case
    reaches Finish once: each step passes on its own copy of the state);
  - a precedents failure doesn't stop the case (context only);
  - Part E: every scenario's draft is the one its trajectory names (decision_pack / rfi_letter / none), plus a
    decision letter when the pack has a recommendation (Part F, D-113), and the generate_pack calls are in the trail (tests/agents/test_drafting.py has the drafting details).
  - when the local database runs: A4 and A5 written to the real tables (A5: the work-queue reason
    activity_not_covered passes the CHECK, cost NULL, D-095, D-099), then removed.
Exercise content: fictional data.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field, replace
from typing import Any, Never

from agent_framework import Executor, WorkflowBuilder, WorkflowContext, handler

from src.agents import compliance as cmp
from src.agents import drafting, records, risk
from src.agents import run_metrics
from src.agents.intake import CLASSIFY, IntakeResult, run_intake, suggest_types
from src.agents.model_client import ModelClient
from src.agents.tool_client import ToolCallFailed, ToolClient
from src.common.audit_trail import AuditTrail
from src.prompts.registry import PromptRefused

log = logging.getLogger("uc1.workflow")
STEP_BUDGET = 12                                       # brief §3.8; a step = a supervisor stage (A-35)
PROMPTS = (CLASSIFY, cmp.ASSESS, cmp.COVERAGE, drafting.SUMMARY)
# work.case_runs.prompt_bundle_ver is VARCHAR(20): the bundle's name; its members are listed here, and every model
# call's audit row names its own prompt and version (D-072).
PROMPT_BUNDLE = "uc1-agents-1.2.0"      # = intake.classify 1.0.0, compliance.assess 1.0.0, compliance.coverage 1.1.0
                                        #   (D-094), drafting.summary 1.0.0 (Part E, D-102)
SERVICE = {"extract_document": "the document reader (Document Intelligence)",
           "list_case_documents": "the document store (SharePoint)",
           "search_rules": "the rules search (AI Search)", "buffer_check": "the protected-area check",
           "get_applicant_history": "the registry database", "check_completeness": "the completeness check",
           "find_precedents": "the precedents search (AI Search)",
           "generate_pack": "the drafting tool (SharePoint Templates and Drafts)"}


@dataclass
class Runtime:
    store: Any
    sink: Any
    transport: Any
    backend: Any
    prompts: Any
    catalogue: Any
    config: Any
    cases: Any
    faults: dict = field(default_factory=dict)
    sleep: Any = time.sleep
    budget: int = STEP_BUDGET


@dataclass
class Stop:
    reason: str                     # work_queue reason
    code: str                       # what failed, e.g. upstream_unavailable / PromptRefused
    message: str                    # plain language, for the officer
    tool: str | None = None
    file_name: str | None = None
    attempts: int | None = None


@dataclass
class RunState:
    case_id: str
    run_id: Any
    case: Any
    steps: list[str] = field(default_factory=list)
    intake: IntakeResult | None = None
    history: dict | None = None
    compliance: cmp.ComplianceResult | None = None
    precedents: list[dict] = field(default_factory=list)
    risk: risk.RiskResult | None = None
    draft: dict | None = None                       # generate_pack's answer (Part E)
    letter: dict | None = None                      # the decision letter's answer (Part F, D-113)
    stop: Stop | None = None
    notes: list[str] = field(default_factory=list)


@dataclass
class RunSummary:
    case_id: str
    run_id: Any
    status: str
    steps_used: int
    work_queue_reason: str | None
    outcome: dict | None
    stop: Stop | None
    state: RunState


# ---------- why a run stops ----------
def stop_for(e: Exception, done: list[str]) -> Stop:
    if isinstance(e, ToolCallFailed):
        what = SERVICE.get(e.tool, f"the tool {e.tool}")
        on = f" for {e.file_name}" if e.file_name else ""
        if e.retryable:
            msg = (f"{what[0].upper()}{what[1:]} didn't answer{on} after {e.attempts} attempts. ")
            reason = "dependency_failure"
        elif e.code == "rule_unreadable":
            msg, reason = f"A rule or setting couldn't be read{on}: {e.message} ", "validation_failure"
        else:
            msg, reason = f"{what[0].upper()}{what[1:]} refused the request{on} ({e.code}): {e.message} ", "other"
        return Stop(reason, e.code, msg + _after(done), tool=e.tool, file_name=e.file_name, attempts=e.attempts)
    if isinstance(e, risk.RiskConfigUnreadable):
        return Stop("validation_failure", "risk_config_unreadable", f"{e} " + _after(done))
    if isinstance(e, PromptRefused):
        return Stop("other", "prompt_refused", f"A prompt failed its register check: {e}. No AI call was made. "
                                               + _after(done))
    if _is_db_refusal(e):
        return Stop("validation_failure", "database_refused",
                    f"The database refused to store a result ({type(e).__name__}). " + _after(done))
    return Stop("other", type(e).__name__, f"The run failed unexpectedly ({type(e).__name__}). " + _after(done))


def _is_db_refusal(e: Exception) -> bool:
    return isinstance(e, ValueError) and str(e).startswith("work.") or type(e).__name__ in ("IntegrityError", "DataError")


def _after(done: list[str]) -> str:
    finished = ", ".join(done) if done else "none"
    return (f"Steps finished before it stopped: {finished}. No findings were judged final and no recommendation "
            "was made. Re-run the case once the cause is fixed (a re-run is a new run).")


# ---------- the steps ----------
class _Step(Executor):
    """Runs one stage; a failure becomes `state.stop` and the edges send the case to Finish."""

    name = ""

    def __init__(self, rt: Runtime, tools: ToolClient, model: ModelClient):
        super().__init__(id=self.name)
        self.rt, self.tools, self.model = rt, tools, model

    async def work(self, s: RunState) -> None:          # pragma: no cover - overridden
        raise NotImplementedError

    @handler
    async def run(self, s: RunState, ctx: WorkflowContext[RunState]) -> None:
        # Work on a copy: the framework tests an edge's condition when it delivers the message, so a state shared
        # with the previous step would let a later stop re-open an earlier edge (the case reaching Finish twice).
        s = replace(s, steps=list(s.steps), notes=list(s.notes))
        if len(s.steps) >= self.rt.budget:
            s.stop = Stop("step_budget_exceeded", "step_budget",
                          f"The run reached its limit of {self.rt.budget} steps before {self.name}. " + _after(s.steps))
        else:
            try:
                await self.work(s)
                s.steps.append(self.name)
            except Exception as e:                      # noqa: BLE001 - every failure goes to a person
                s.stop = stop_for(e, s.steps)
        await ctx.send_message(s)


class IntakeStep(_Step):
    name = "intake"

    async def work(self, s):
        s.intake = run_intake(self.tools, self.rt.store, s.run_id)
        if s.intake.unknown:
            await suggest_types(self.model, s.intake)


class RecordsStep(_Step):
    name = "records"

    async def work(self, s):
        s.history = records.history(self.tools)


class ComplianceStep(_Step):
    name = "compliance"

    async def work(self, s):
        s.compliance = await cmp.run_compliance(self.tools, self.model, self.rt.store, s.run_id, s.case, s.intake,
                                                s.history, self.rt.catalogue, self.rt.config.threshold("low_conf_field"))
        try:                                            # context only (FR-1.12): its failure never stops the case
            s.precedents = records.precedents(self.tools, s.intake, s.case.permit_type,
                                              [{"requirement": f.requirement, "verdict": f.verdict}
                                               for f in s.compliance.findings],
                                              monitoring_condition=bool(s.compliance.conditions))
        except ToolCallFailed as e:
            s.notes.append(f"Similar past decisions unavailable ({e.code}); the case continues without them.")


class RiskStep(_Step):
    name = "risk"

    async def work(self, s):
        c, h = s.compliance, s.history["counts"]
        s.risk = risk.assess(risk.RiskInputs(
            permit_type=s.case.permit_type, prior_refusals=h["prior_refusals"],
            open_enforcement_cases=h["open_enforcement_cases"], within_buffer=c.within_buffer, verdicts=c.verdicts,
            declared_abstraction=(s.intake.field("C1", "declared") or {}).get("abstraction_m3_per_year"),
            low_confidence=s.intake.low_confidence, conditions=tuple(c.conditions),
            injection_suspected=bool(s.intake.injection_files),
            activity_not_covered=c.activity_not_covered), self.rt.config)


class DraftStep(_Step):
    name = "drafting"

    async def work(self, s):
        s.draft = await drafting.run_drafting(self.tools, self.model, self.rt.store, s, self.rt.config)


class Finish(Executor):
    def __init__(self, rt: Runtime, trail: AuditTrail):
        super().__init__(id="finish")
        self.rt, self.trail = rt, trail

    def _queue(self, s: RunState, reason: str, context: dict) -> None:
        self.rt.store.add_work_queue(s.case_id, s.run_id, reason, context)
        self.trail.system_event("workflow.work_queue", "agent-runtime",
                                output_ref={"table": "work.work_queue", "run_id": str(s.run_id), "reason": reason})

    @handler
    async def run(self, s: RunState, ctx: WorkflowContext[Never, RunState]) -> None:
        store = self.rt.store
        if s.stop is None:
            try:
                if s.intake.verdict == "incomplete":
                    store.add_outcome(s.run_id, **risk.incomplete_outcome(self.rt.config))
                else:
                    risk.record(store, s.run_id, s.risk)
            except Exception as e:                      # noqa: BLE001
                s.stop = stop_for(e, s.steps)
        if s.stop is not None:
            st = s.stop
            self._queue(s, st.reason, {"case_id": s.case_id, "failed_tool": st.tool, "file": st.file_name,
                                       "attempts": st.attempts, "error": st.code, "completed_steps": s.steps,
                                       "partial_decision": False, "message": st.message})
        elif s.intake.injection_files:                  # first if both: a possible attack outranks a gap (D-095)
            self._queue(s, "injection_suspected", {
                "case_id": s.case_id, "files": s.intake.injection_files, "detector": "prompt_shields",
                "message": ("Text in " + ", ".join(s.intake.injection_files) + " looks like an instruction to the AI. "
                            "It was treated as data and not followed; the case was assessed, but no recommendation "
                            "was made. Please review the findings and decide."
                            + (" Also, no rule could be confirmed to cover the activity." if not_covered(s) else ""))})
        elif not_covered(s):
            self._queue(s, "activity_not_covered", {
                "case_id": s.case_id, "requirement": cmp.COVERAGE_CODE,
                "message": ("No rule could be confirmed to cover the activity on the application form, so the AI "
                            "made no recommendation. The other requirements were assessed. Please decide whether "
                            "and how the rules apply, and record your reason.")})
        await ctx.yield_output(s)


def not_covered(s: RunState) -> bool:
    return s.compliance is not None and s.compliance.activity_not_covered


def status_of(s: RunState) -> str:
    if s.stop is not None:
        return "failed_to_queue"
    if s.intake.injection_files or not_covered(s):     # D-087, D-095
        return "routed_to_officer"
    if s.intake.verdict == "incomplete" and s.draft:    # the RFI letter exists (Part E)
        return "rfi_drafted"
    return "awaiting_review"


def queue_reason(s: RunState) -> str | None:
    if s.stop is not None:
        return s.stop.reason
    if s.intake and s.intake.injection_files:
        return "injection_suspected"
    return "activity_not_covered" if not_covered(s) else None


def build(rt: Runtime, tools: ToolClient, model: ModelClient, trail: AuditTrail):
    intake, rec, comp = IntakeStep(rt, tools, model), RecordsStep(rt, tools, model), ComplianceStep(rt, tools, model)
    rsk, drf, fin = RiskStep(rt, tools, model), DraftStep(rt, tools, model), Finish(rt, trail)
    go = lambda s: s.stop is None
    stopped = lambda s: not go(s)
    return (WorkflowBuilder(start_executor=intake, name="uc1-case-run", max_iterations=STEP_BUDGET + 4)
            .add_edge(intake, rec, condition=lambda s: go(s) and s.intake.verdict == "complete")
            .add_edge(intake, drf, condition=lambda s: go(s) and s.intake.verdict != "complete")
            .add_edge(intake, fin, condition=stopped)
            .add_edge(rec, comp, condition=go).add_edge(rec, fin, condition=stopped)
            .add_edge(comp, rsk, condition=go).add_edge(comp, fin, condition=stopped)
            .add_edge(rsk, drf, condition=go).add_edge(rsk, fin, condition=stopped)
            .add_edge(drf, fin)
            .build())


async def start_run(case_id: str, rt: Runtime) -> RunSummary:
    case = rt.cases.get(case_id)
    try:                                                # BF-V27, D-138: end other runs whose container died
        rt.store.close_stalled()
    except Exception:                                   # noqa: BLE001 - housekeeping must never stop a run
        log.warning("close_stalled_runs failed; the next run will try again", exc_info=True)
    run_id = rt.store.start_run(case_id, PROMPT_BUNDLE)
    trail = AuditTrail(rt.sink, case_id, run_id, prompts=rt.prompts)
    tally = run_metrics.Tally()
    tools = ToolClient(rt.transport, trail, case_id, run_id, faults=rt.faults, sleep=rt.sleep, tally=tally)
    model = ModelClient(rt.backend, trail, rt.prompts)
    s = RunState(case_id, run_id, case)
    try:
        for pid, ver in PROMPTS:                        # preflight: refused before any work or cost
            rt.prompts.check(pid, ver, cmp.DEPLOYMENT)
    except PromptRefused as e:
        s.stop = stop_for(e, [])
    try:
        if s.stop is None:
            s = (await build(rt, tools, model, trail).run(s)).get_outputs()[0]
        else:
            await build_finish_only(rt, trail, s)
    except Exception as e:                              # noqa: BLE001 - a crash outside a step (e.g. the framework)
        s.stop = stop_for(e, s.steps)
        await build_finish_only(rt, trail, s)
    status = status_of(s)
    rt.store.finish_run(run_id, status, len(s.steps), model.tokens_in, model.tokens_out)
    outcome = None
    if s.stop is None:
        outcome = (risk.incomplete_outcome(rt.config) if s.intake.verdict == "incomplete" else
                   {"completeness_verdict": "complete", "risk_tier": s.risk.tier, "total_risk_score": s.risk.score,
                    "recommendation": s.risk.recommendation, "route_to_role": s.risk.route_to_role})
    reason = queue_reason(s)
    try:                                                # BF-V34, D-136: this run replaces earlier runs' queue items
        n = rt.store.supersede_queue(case_id, run_id)
        if n:
            trail.system_event("workflow.queue_superseded", "agent-runtime",
                               output_ref={"table": "work.work_queue", "run_id": str(run_id), "superseded": n})
    except Exception:                                   # noqa: BLE001 - housekeeping must never change the run
        pass
    trail.system_event(RUN_ENDED, "agent-runtime", output_ref=run_ended(s, status, reason, outcome, model))
    try:                                                # dashboard figures (D-135): never change the run
        run_metrics.emit(run_metrics.run_metrics(s, status, reason, outcome, model, tally))
    except Exception:                                   # noqa: BLE001
        pass
    return RunSummary(case_id, run_id, status, len(s.steps), reason, outcome, s.stop, s)


RUN_ENDED = "workflow.run_ended"        # D-096 (not "*.finished": that suffix marks a tool call's end in the trail)


def run_ended(s: RunState, status: str, reason: str | None, outcome: dict | None, model) -> dict:
    """The last ledger row of every run (D-096): how it ended, read from the trail alone. Codes and counts only,
    no applicant text (the message for the officer is in work.work_queue)."""
    o = outcome or {}
    return {"table": "work.case_runs", "run_id": str(s.run_id), "status": status,
            "completeness": o.get("completeness_verdict"), "recommendation": o.get("recommendation"),
            "risk_tier": o.get("risk_tier"), "route_to_role": o.get("route_to_role"), "work_queue_reason": reason,
            "steps": list(s.steps), "tokens_in": model.tokens_in, "tokens_out": model.tokens_out}


async def build_finish_only(rt: Runtime, trail: AuditTrail, s: RunState) -> None:
    fin = Finish(rt, trail)
    await WorkflowBuilder(start_executor=fin, name="uc1-case-stop").build().run(s)
