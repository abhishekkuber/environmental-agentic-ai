"""How an agent step asks a model for a judgement: a registered prompt, a checked answer, one audit row (D3b).

WHAT: `ModelClient.ask(agent, prompt_id, version, deployment, inputs, answer_model)` (async):
        1. checks the prompt is registered for that model and its file is unchanged (prompt register, D-072);
           an unregistered or edited prompt is refused BEFORE any model call (and any cost);
        2. sends the prompt file as the instructions and `inputs` as JSON data in a separate message, so document
           text never sits among the instructions (brief §3.11: separate instructions from data);
        3. asks for JSON matching `answer_model` (a pydantic model) and validates the reply against it;
        4. writes one audit row: prompt ID and version, model, input hash, tokens, latency (AuditTrail.model_call);
        5. returns the validated answer, or raises ModelAnswerInvalid carrying the raw reply. The step asks once more;
         if that fails too, the requirement is "unclear" and the raw reply is kept on the finding as an unchecked
         reference for the officer (work.findings.model_answer, D-089), never in the ledger.
      Two backends with one method, `complete(deployment, instructions, data, schema)`:
        - Foundry: Agent Framework's OpenAI chat client on our Foundry endpoint, signed in as the caller
          (Entra ID, no key, D-037): the builder on the laptop, the hosted agent's identity in D5.
          Checked live in D4 (first paid call).
        - Fake: answers from a function (tests; D3 costs nothing).
WHY:  FR-1.19 (every model call on record, replayable), D-072 (a prompt is a versioned, registered file),
      §3.11 (instructions and data kept apart), D-082 (the model only judges; its answer is checked by code).

FLOW (Compliance judging licence_validity for A1, D3d):
      ask("compliance", "compliance.assess", "1.0.0", "chat-small",
          {"requirement": "licence_validity", "clause": "...valid for at least 90 days...", "evidence": {"days_left": 291}},
          Judgement)
      → register check OK → model → {"verdict": "met", "rationale": "...", "quote": "...", "clause_ref": "RD-01 Art.4 v2"}
      → valid Judgement → audit row compliance.model_call (prompt, model, tokens) → returned

TESTS (tests/agents/test_plumbing.py): an unregistered or edited prompt is refused before the backend is
      called; instructions and data travel separately; a valid answer is parsed and one audit row written with
      tokens; an answer that isn't the model's shape raises ModelAnswerInvalid, carrying the raw reply, after its
      audit row is written (which holds only the input hash, not the reply).
Exercise content: fictional data.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from src.prompts.registry import prompt_path

T = TypeVar("T", bound=BaseModel)


class ModelAnswerInvalid(Exception):
    """The model replied, but not in the agreed shape: never used as an answer. `raw` keeps what it said, so
    the step can put it in front of the officer as an unchecked reference (work.findings.model_answer, D-089);
    it never goes into the audit ledger (only its hash, D-071)."""

    def __init__(self, message: str, raw: str):
        super().__init__(message)
        self.raw = raw


@dataclass
class Reply:
    text: str
    tokens_in: int | None = None
    tokens_out: int | None = None


class Backend(Protocol):
    async def complete(self, deployment: str, instructions: str, data: str, schema: dict) -> Reply: ...


class FakeBackend:
    """Answers with `answer(deployment, instructions, data_dict)` → dict. Records what it was sent."""

    def __init__(self, answer: Callable[[str, str, dict], dict | str]):
        self.answer, self.sent = answer, []

    async def complete(self, deployment, instructions, data, schema) -> Reply:
        self.sent.append({"deployment": deployment, "instructions": instructions, "data": data})
        out = self.answer(deployment, instructions, json.loads(data))
        text = out if isinstance(out, str) else json.dumps(out)
        return Reply(text, tokens_in=len(instructions + data) // 4, tokens_out=len(text) // 4)


# gpt-5-mini (chat-large) is a reasoning model: it accepts only the default temperature and rejects 0.
DEFAULT_TEMPERATURE_ONLY = {"chat-large"}


class FoundryBackend:
    """Agent Framework's chat client on the Foundry endpoint with an Entra credential (no key)."""

    def __init__(self, endpoint: str, credential=None, api_version: str = "2025-04-01-preview"):
        self.endpoint, self.api_version = endpoint, api_version
        if credential is None:
            # The synchronous sign-in: the client accepts it as well as the async one, and the async one needs aiohttp,
            # which isn't installed (found wiring D4b). Your `az login` on the laptop, the runtime identity in D5.
            from azure.identity import DefaultAzureCredential
            credential = DefaultAzureCredential()
        self.credential, self._clients = credential, {}

    def _client(self, deployment: str):
        if deployment not in self._clients:
            from agent_framework.openai import OpenAIChatCompletionClient
            self._clients[deployment] = OpenAIChatCompletionClient(
                model=deployment, azure_endpoint=self.endpoint, api_version=self.api_version,
                credential=self.credential)
        return self._clients[deployment]

    async def complete(self, deployment, instructions, data, schema) -> Reply:
        from agent_framework import Message
        options = {"response_format": {"type": "json_schema",
                                       "json_schema": {"name": "answer", "schema": schema, "strict": False}}}
        if deployment not in DEFAULT_TEMPERATURE_ONLY:
            options["temperature"] = 0
        resp = await self._client(deployment).get_response(
            [Message("system", [instructions]), Message("user", [data])], options=options)
        # UsageDetails is a TypedDict in agent-framework-core 1.27 (a plain dict): read keys, not attributes. Read as
        # attributes it gave 0 tokens on every run of the first AI check (found D4c, 2026-12-11).
        usage = getattr(resp, "usage_details", None) or {}
        get = usage.get if isinstance(usage, dict) else (lambda k: getattr(usage, k, None))
        return Reply(resp.text, get("input_token_count"), get("output_token_count"))


class ModelClient:
    def __init__(self, backend: Backend, trail, prompts, clock: Callable[[], float] = time.monotonic):
        self.backend, self.trail, self.prompts, self.clock = backend, trail, prompts, clock
        self.tokens_in = self.tokens_out = 0

    async def ask(self, agent: str, prompt_id: str, version: str, deployment: str, inputs: dict[str, Any],
                  answer_model: type[T]) -> T:
        rec = self.prompts.check(prompt_id, version, deployment)         # refused before any cost
        instructions = prompt_path(prompt_id, version, self.prompts.root).read_text(encoding="utf-8")
        data = json.dumps(inputs, ensure_ascii=False, sort_keys=True, default=str)
        start = self.clock()
        reply = await self.backend.complete(rec.model_deployment, instructions, data, answer_model.model_json_schema())
        took = int((self.clock() - start) * 1000)
        self.tokens_in += reply.tokens_in or 0
        self.tokens_out += reply.tokens_out or 0
        self.trail.model_call(agent, prompt_id, version, rec.model_deployment, input_text=instructions + "\n" + data,
                              tokens_in=reply.tokens_in, tokens_out=reply.tokens_out, latency_ms=took)
        try:
            return answer_model.model_validate_json(reply.text)
        except ValidationError as e:
            raise ModelAnswerInvalid(f"{prompt_id} {version}: {e.error_count()} problem(s) in the answer",
                                     raw=reply.text) from None
