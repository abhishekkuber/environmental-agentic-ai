"""Register one prompt version in `config.prompt_versions` (D-072). Run by the builder, never by the runtime.

WHAT: `python -m src.prompts.register <prompt_id> <version> --model <deployment> [--eval-run <id>] [--apply]`
      hashes `prompts/<prompt_id>/<version>.md` and prints the INSERT it would run. With `--apply` it runs it
      against Azure SQL with your own sign-in (`az login`; the builder is the database admin).
WHY:  a prompt can only be used once it's on the register (the audit writer checks, D-072). Printing first and
      applying only on request keeps the register a deliberate step, like a release; a version, once registered,
      is never changed: edit the file → register a new version.
FLOW: python -m src.prompts.register compliance.assess 1.0.0 --model chat-large --eval-run RB-004
      → prompts/compliance.assess/1.0.0.md  sha256 9c1e…
      → INSERT INTO config.prompt_versions (…) VALUES ('compliance.assess','1.0.0','chat-large','9c1e…',<now>,'RB-004')
        (dry run: nothing written; add --apply)
TESTS (tests/audit/test_audit.py): the dry run prints the file's real hash and writes nothing; a missing file and
  a bad version are refused. `--apply` has no automated test: it's run for the first real prompts in Part D.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from src.prompts.registry import PROMPTS_DIR, PromptRefused, file_hash, prompt_path

INSERT_SQL = ("INSERT INTO config.prompt_versions "
              "(prompt_id, version, model_deployment, content_hash, released_at, eval_run_id) VALUES (?, ?, ?, ?, ?, ?)")


def plan(prompt_id: str, version: str, model: str, eval_run: str | None, root=PROMPTS_DIR) -> list:
    path = prompt_path(prompt_id, version, root)
    if not path.is_file():
        raise PromptRefused(f"{path} not found")
    return [prompt_id, version, model, file_hash(path), datetime.now(timezone.utc).replace(tzinfo=None), eval_run]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("prompt_id"); ap.add_argument("version")
    ap.add_argument("--model", required=True); ap.add_argument("--eval-run")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    try:
        values = plan(a.prompt_id, a.version, a.model, a.eval_run)
    except PromptRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    print(f"{a.prompt_id} {a.version}  sha256 {values[3]}")
    print(INSERT_SQL, values)
    if not a.apply:
        print("(dry run: nothing written; add --apply)")
        return 0
    from src.common.sql import connect
    conn = connect()
    try:
        conn.cursor().execute(INSERT_SQL, *values)
        conn.commit()
    finally:
        conn.close()
    print("registered")
    return 0


if __name__ == "__main__":
    sys.exit(main())
