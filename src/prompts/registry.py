"""The prompt register: every prompt the agents use is a file in the repo with a version, registered by its SHA-256
in `config.prompt_versions`, and checked before each model call is put on record (FR-1.19 replay; D-072).

WHAT: `prompt_path(prompt_id, version)` → `prompts/<prompt_id>/<version>.md`; `file_hash(path)` → SHA-256.
      A register (`SqlPromptRegistry` reads `config.prompt_versions`; `MemoryPromptRegistry` for tests) answers
      `check(prompt_id, version, model_deployment)`. It passes only if:
        1. that prompt version is registered;
        2. it was registered for this model deployment (one model per version: the pair that was evaluated);
        3. the file in the repo still has the registered hash.
      Otherwise it raises `PromptRefused` with the reason.
WHY:  a replay must know the exact words the model was given. If a prompt file were edited without a new
      version, the audit row would name a version whose text no longer exists, and the replay would lie.
      Prompts live in git (reviewable, diffable); the register links each version to its evaluation run
      (`eval_run_id`), the release gate. Only the builder registers (`agent_writer` can read `config`, not write).
FLOW (Part D, prompt compliance.assess v1.0.0 for chat-large):
  prompts/compliance.assess/1.0.0.md  --sha256-->  9c1e…
  config.prompt_versions: (compliance.assess, 1.0.0, chat-large, 9c1e…, released_at, RB-004)
  check("compliance.assess", "1.0.0", "chat-large") → ok;  file edited → PromptRefused("…file has changed…")
TESTS (tests/audit/test_audit.py): registered and unchanged passes; not registered, other model, edited file and
  missing file are each refused with their reason; IDs and versions outside the allowed pattern are refused (no
  path tricks such as "../"); the SQL register reads with parameters and caches what it read (fake connection).
Exercise content: fictional data.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
PROMPT_ID = re.compile(r"^[a-z][a-z0-9_.]{0,39}$")      # config.prompt_versions.prompt_id VARCHAR(40)
VERSION = re.compile(r"^\d{1,4}\.\d{1,4}\.\d{1,4}$")    # semantic version, fits VARCHAR(20)

SELECT_SQL = ("SELECT prompt_id, version, model_deployment, content_hash, released_at, eval_run_id "
              "FROM config.prompt_versions WHERE prompt_id = ? AND version = ?")


class PromptRefused(Exception):
    """The model call can't be put on record with this prompt (D-072)."""


@dataclass(frozen=True)
class PromptRecord:
    prompt_id: str
    version: str
    model_deployment: str
    content_hash: str
    released_at: datetime | None = None
    eval_run_id: str | None = None


def prompt_path(prompt_id: str, version: str, root: Path = PROMPTS_DIR) -> Path:
    if not PROMPT_ID.match(prompt_id) or ".." in prompt_id:
        raise PromptRefused(f"prompt ID {prompt_id!r} isn't allowed (lower-case letters, digits, '_' and '.')")
    if not VERSION.match(version):
        raise PromptRefused(f"version {version!r} isn't allowed (use 1.0.0)")
    return root / prompt_id / f"{version}.md"


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class _Register:
    root: Path = PROMPTS_DIR

    def get(self, prompt_id: str, version: str) -> PromptRecord | None:   # pragma: no cover - overridden
        raise NotImplementedError

    def check(self, prompt_id: str, version: str, model_deployment: str) -> PromptRecord:
        path = prompt_path(prompt_id, version, self.root)
        rec = self.get(prompt_id, version)
        if rec is None:
            raise PromptRefused(f"{prompt_id} {version} isn't registered (src/prompts/register.py)")
        if rec.model_deployment != model_deployment:
            raise PromptRefused(f"{prompt_id} {version} is registered for {rec.model_deployment}, not {model_deployment}")
        if not path.is_file():
            raise PromptRefused(f"{prompt_id} {version}: file {path.name} not found")
        if file_hash(path) != rec.content_hash:
            raise PromptRefused(f"{prompt_id} {version}: the file has changed since it was registered; "
                                "register a new version")
        return rec


class MemoryPromptRegistry(_Register):
    def __init__(self, records: list[PromptRecord] = (), root: Path = PROMPTS_DIR) -> None:
        self.records = {(r.prompt_id, r.version): r for r in records}
        self.root = root

    def get(self, prompt_id: str, version: str) -> PromptRecord | None:
        return self.records.get((prompt_id, version))


class SqlPromptRegistry(_Register):
    """Reads config.prompt_versions (agent_writer has SELECT on config). Registered rows don't change (a new text
    is a new version), so what was read is cached for the life of the process."""

    def __init__(self, connect, root: Path = PROMPTS_DIR) -> None:
        self._connect, self.root = connect, root
        self._cache: dict[tuple[str, str], PromptRecord] = {}

    def get(self, prompt_id: str, version: str) -> PromptRecord | None:
        key = (prompt_id, version)
        if key not in self._cache:
            conn = self._connect()
            try:
                row = conn.cursor().execute(SELECT_SQL, prompt_id, version).fetchone()
            finally:
                conn.close()
            if row is None:
                return None
            self._cache[key] = PromptRecord(*row)
        return self._cache[key]
