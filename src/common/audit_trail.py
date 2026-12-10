"""The agent runtime's audit writer: every model call, tool call, officer action and system event of a case run
becomes rows in the ledger `audit.agent_steps` (FR-1.19, BR-1.5; D-015, D-053, D-070 to D-072, D-075).

WHAT: `AuditTrail(sink, case_id, run_id, prompts)` gives the runtime one method per row kind (D-070):
        model_call(...)        one row: prompt, model, tokens, safety result, and the tools the model asked for;
        tool_call(...)         a context manager: a "started" row BEFORE the tool runs, a "finished" row after,
                               paired by `call_id`; a failure still writes the finished row, with the error code and the tool's own
                               (safe, typed) error sentence;
        human_action(...)      one row: the officer, the action (approve / edit / reject / return), the reason;
        system_event(...)      one row: anything else the platform did for the case (e.g. a refusal, D-076).
      `trail_problems(rows)` checks a case's rows are complete (D-075): every tool the model asked for started,
      every start finished, nothing finished that never started.
      Sinks: `SqlSink` commits each row on its own (a started row must survive a crash of the tool);
      `MemorySink` keeps rows in a list for tests.
WHY:  one writer, one shape: the agents can't invent their own rows, and a tool can't be called without its rows,
      because the runtime calls every tool through `tool_call` (D-070). Content rules are enforced here, not left
      to each agent (D-071): tool arguments outside an allow-list of non-personal fields are stored as a SHA-256,
      results as a hash plus the caller's pointer. Prompts are checked against the register before a model-call
      row is written (D-072), so a replay knows the exact prompt text and model.
      Staff identity is kept on purpose: `actor_id` of a human row is the officer's sign-in name, because FR-1.19
      and §3.11 ask who approved. D-071 is about applicant data and document text.

FLOW (case UC1-PT2-000014, Compliance step, values shortened):
  trail = AuditTrail(SqlSink(connect), "UC1-PT2-000014", run_id, prompts=SqlPromptRegistry(connect))
  trail.model_call("compliance", "compliance.assess", "1.0.0", "chat-large", input_text=…, tokens_in=5120,
                   tokens_out=410, latency_ms=2300, safety_result="prompt_shields:clean",
                   requested=[("call_9f2", "search_rules")])
      → row compliance.model_call, tool_calls {"requested":[{"call_id":"call_9f2","name":"search_rules"}]}
  with trail.tool_call("compliance", "search_rules", args, call_id="call_9f2") as call:
      → row compliance.search_rules.started, tool_calls {"call_id":"call_9f2","name":"search_rules",
            "args":{"call_context":{"case_id":"UC1-PT2-000014",…},"query":{"sha256":"…"},"top":5}}   (committed)
      out = run_tool(...)
      call.done(out, retrieved=["RD-02 Art.4 v1", …])
  → row compliance.search_rules.finished, same call_id, result_hash, tool_version, retrieved_chunk_ids, latency_ms

TESTS (tests/audit/test_audit.py):
  - each row kind writes the expected columns; step names follow `<agent>.<action>`;
  - the started row is written before the tool body runs; a tool that raises still gets a finished row with its
    error code (ToolFailure → its code, anything else → "unexpected") and, for a typed tool error, its safe
    sentence (at most 200 characters; never an unexpected crash's text); the error is re-raised;
  - if the started row can't be written, the tool doesn't run (no call without rows);
  - arguments: allow-listed fields kept, free text (a search query, an activity) replaced by its SHA-256,
    nested `call_context` kept; results hashed the same way whatever the key order;
  - model and tool rows need a run_id; a model-call row with an unregistered or edited prompt is refused;
  - trail_problems: a complete trail passes; a requested tool that never started, a start without a finish
    and a finish without a start are each reported; parallel calls of the same tool pair up by call_id; the same
    call_id in two runs doesn't hide a missing finish;
  - SqlSink commits once per row, with parameters (fake connection).
  The live checks are C2 (local SQL in Docker) and C3/C4 (Azure).
Exercise content: fictional data.
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from src.common.audit import AuditStep, write_step

# Tool argument names that are safe to keep as they are (D-071): IDs, codes, counts and flags. Taken from the
# Part A tool inputs (src/tools/*Input). Anything else (a search query, an activity, coordinates, a document
# list, findings) is stored as {"sha256": …}: the replay can still prove the arguments were the same.
ARG_ALLOW: frozenset[str] = frozenset({
    "call_context", "case_id", "run_id", "step_id",
    "permit_type", "department", "language", "application_date",
    "file_name", "document_type", "clause_ids",
    "top", "main_quantity", "monitoring_condition",
})


MAX_ERROR_MESSAGE = 200    # characters of a tool's error sentence kept on the finished row


class AuditWriteFailed(Exception):
    """The ledger didn't take a row. For a started row the tool is NOT run (D-070: no call without rows); the
    runtime treats it like any dependency failure (work queue, A8)."""


def canonical(obj: Any) -> str:
    """One JSON text per value, whatever the key order, so equal content gives an equal hash."""
    if isinstance(obj, BaseModel):
        obj = obj.model_dump(mode="json")
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256(obj: Any) -> str:
    data = obj if isinstance(obj, (bytes, bytearray)) else canonical(obj).encode()
    return hashlib.sha256(data).hexdigest()


def mask_args(args: dict | BaseModel) -> dict:
    """Keep allow-listed arguments, hash the rest (D-071). `call_context` is kept field by field the same way."""
    if isinstance(args, BaseModel):
        args = args.model_dump(mode="json", exclude_none=True)
    out: dict[str, Any] = {}
    for key, value in args.items():
        if key not in ARG_ALLOW:
            out[key] = {"sha256": sha256(value)}
        elif isinstance(value, dict):
            out[key] = mask_args(value)
        else:
            out[key] = value
    return out


# ---------- where rows go ----------
class MemorySink:
    """Rows in a list (tests, and the laptop runtime before Part D wires SQL)."""

    def __init__(self) -> None:
        self.rows: list[AuditStep] = []

    def append(self, step: AuditStep) -> None:
        self.rows.append(step)


class SqlSink:
    """Each row committed on its own, so a started row survives a crash of the tool that follows.
    `connect` returns a pyodbc connection (src.common.sql.connect); one connection is kept and reused."""

    def __init__(self, connect: Callable[[], Any]) -> None:
        self._connect = connect
        self._conn = None

    def append(self, step: AuditStep) -> None:
        if self._conn is None:
            self._conn = self._connect()
        cur = self._conn.cursor()
        try:
            write_step(cur, step)
            self._conn.commit()
        except Exception:
            try:
                self._conn.rollback()
            finally:
                self._conn = None   # a broken connection isn't reused
            raise


# ---------- the writer ----------
class ToolCall:
    """Handed to the body of `with trail.tool_call(...)`; the body reports the result with `done`."""

    def __init__(self) -> None:
        self.result_hash: str | None = None
        self.tool_version: str | None = None
        self.retrieved: list[str] | None = None
        self.output_ref: dict | None = None

    def done(self, output: Any, retrieved: Iterable[str] | None = None, output_ref: dict | None = None) -> None:
        """`output` is the tool's answer (hashed, never stored). `retrieved`: IDs of the passages or records it
        returned (clause references, precedent IDs). `output_ref`: a pointer, e.g. {"table": "work.findings", …}."""
        self.result_hash = sha256(output)
        meta = getattr(output, "meta", None) or (output.get("meta") if isinstance(output, dict) else None)
        if meta is not None:
            self.tool_version = getattr(meta, "tool_version", None) or (meta.get("tool_version") if isinstance(meta, dict) else None)
        self.retrieved = list(retrieved) if retrieved is not None else None
        self.output_ref = output_ref


class AuditTrail:
    """One case run's audit writer. `prompts` is a prompt register (src.prompts.registry); model-call rows are
    refused without one."""

    def __init__(self, sink, case_id: str, run_id: UUID | None, prompts=None, clock: Callable[[], float] = time.monotonic):
        self.sink, self.case_id, self.run_id, self.prompts, self._clock = sink, case_id, run_id, prompts, clock

    def _write(self, **cols) -> AuditStep:
        step = AuditStep(case_id=self.case_id, run_id=self.run_id, **cols)
        try:
            self.sink.append(step)
        except Exception as e:   # noqa: BLE001 — any sink failure means "not on record"
            raise AuditWriteFailed(f"{cols.get('step_name')}: {type(e).__name__}") from e
        return step

    def _need_run(self, what: str) -> None:
        if self.run_id is None:
            raise ValueError(f"{what} rows need a run_id (work.case_runs, D-065)")

    def model_call(self, agent: str, prompt_id: str, prompt_version: str, model_deployment: str, *,
                   input_text: str | None = None, tokens_in: int | None = None, tokens_out: int | None = None,
                   latency_ms: int | None = None, safety_result: str | None = None,
                   requested: Iterable[tuple[str, str]] = ()) -> AuditStep:
        """One row per model call. `requested`: (call_id, tool name) for each tool the model asked for."""
        self._need_run("model-call")
        if self.prompts is None:
            raise ValueError("model-call rows need a prompt register (D-072)")
        self.prompts.check(prompt_id, prompt_version, model_deployment)   # raises if unregistered or edited
        req = [{"call_id": c, "name": n} for c, n in requested]
        return self._write(step_name=f"{agent}.model_call", actor_type="agent", actor_id=agent,
                           prompt_id=prompt_id, prompt_version=prompt_version, model_deployment=model_deployment,
                           input_hash=sha256(input_text.encode()) if input_text is not None else None,
                           tool_calls=canonical({"requested": req}) if req else None,
                           safety_result=safety_result, latency_ms=latency_ms,
                           tokens_in=tokens_in, tokens_out=tokens_out)

    @contextmanager
    def tool_call(self, agent: str, tool: str, args: dict | BaseModel, call_id: str | None = None) -> Iterator[ToolCall]:
        """Started row (committed) → the body runs the tool → finished row. If the started row fails, the body
        never runs. If the body raises, the finished row carries the error code and the error goes on up."""
        self._need_run("tool-call")
        call_id = call_id or f"call_{uuid.uuid4().hex[:12]}"
        masked = mask_args(args)
        self._write(step_name=f"{agent}.{tool}.started", actor_type="tool", actor_id=tool,
                    input_hash=sha256(args), tool_calls=canonical({"call_id": call_id, "name": tool, "args": masked}))
        call, start = ToolCall(), self._clock()
        error: str | None = None
        message: str | None = None
        try:
            yield call
        except Exception as e:
            err = getattr(e, "error", None)
            error = getattr(err, "code", None) or "unexpected"
            # A typed tool error's sentence is written to be safe (T11: no names, no document text), so it is kept
            # (e.g. "Document Intelligence didn't answer in time"). An unexpected crash's text could hold anything:
            # never stored, only "unexpected".
            msg = getattr(err, "message", None) if error != "unexpected" else None
            message = msg[:MAX_ERROR_MESSAGE] if isinstance(msg, str) else None
            raise
        finally:
            took = int((self._clock() - start) * 1000)
            finished = {"call_id": call_id, "name": tool, "result_hash": call.result_hash, "tool_version": call.tool_version}
            ref = ({"error": error, **({"message": message} if message else {})} if error else call.output_ref)
            self._write(step_name=f"{agent}.{tool}.finished", actor_type="tool", actor_id=tool,
                        tool_calls=canonical({k: v for k, v in finished.items() if v is not None}),
                        retrieved_chunk_ids=canonical(call.retrieved) if call.retrieved is not None else None,
                        output_ref=canonical(ref) if ref else None, latency_ms=took)

    def human_action(self, step_name: str, officer_upn: str, action: str, reason: str | None = None,
                     output_ref: dict | None = None) -> AuditStep:
        """An officer's decision (Part F writes these). `action`: approve / edit / reject / return."""
        if action not in {"approve", "edit", "reject", "return"}:
            raise ValueError(f"unknown human action {action!r}")
        return self._write(step_name=step_name, actor_type="human", actor_id=officer_upn, human_action=action,
                           human_reason=reason, output_ref=canonical(output_ref) if output_ref else None)

    def system_event(self, step_name: str, actor_id: str, output_ref: dict | None = None) -> AuditStep:
        """Anything the platform did for this case that isn't a model, tool or person (e.g. a refusal, D-076)."""
        return self._write(step_name=step_name, actor_type="system", actor_id=actor_id,
                           output_ref=canonical(output_ref) if output_ref else None)


# ---------- the completeness check (D-075) ----------
def trail_problems(rows: Iterable[AuditStep | dict]) -> list[str]:
    """What's missing from a case's trail, in plain words; empty means complete. Rows in step_seq order."""
    def get(r, k):
        return r.get(k) if isinstance(r, dict) else getattr(r, k)

    # Calls are paired within their run: (run_id, call_id), so two runs of one case can't hide each other's gaps.
    requested: dict[tuple, str] = {}
    started: dict[tuple, str] = {}
    finished: set[tuple] = set()
    problems: list[str] = []
    for r in rows:
        name, tc, run = get(r, "step_name"), get(r, "tool_calls"), str(get(r, "run_id"))
        data = json.loads(tc) if tc else {}
        if name.endswith(".model_call"):
            for q in data.get("requested", []):
                requested[(run, q["call_id"])] = q["name"]
        elif name.endswith(".started"):
            started[(run, data["call_id"])] = data["name"]
        elif name.endswith(".finished"):
            key = (run, data["call_id"])
            if key not in started:
                problems.append(f"{data['name']} {key[1]} finished but never started")
            finished.add(key)
    for (_, cid), tool in requested.items():
        if (_, cid) not in started:
            problems.append(f"model asked for {tool} ({cid}) but it never started")
    for (_, cid), tool in started.items():
        if (_, cid) not in finished:
            problems.append(f"{tool} {cid} started but never finished")
    return problems
