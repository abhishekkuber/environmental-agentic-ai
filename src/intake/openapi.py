"""Build the intake API's OpenAPI document from its Pydantic models (Part B; brief §3.7 FR-1.1 "REST with OpenAPI").

WHAT: writes func-intake/openapi.json: `POST /submissions` with its request, its 200/201 response and every
      error status.
        python -m src.intake.openapi --write    # regenerate (refuses a changed contract under an unchanged version)
        python -m src.intake.openapi --check    # exit 1 if the file is out of date (used by the tests)
WHY:  the portal team (and the assessors) read this file to know exactly what to send. Generated from the same
      models the code validates with, so it can't drift from the behaviour. Same pattern as the tools
      (src/tools/openapi.py).
TESTS (tests/intake/test_intake.py):
  - func-intake/openapi.json equals what the models generate today (fails if someone forgot --write).
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic.json_schema import models_json_schema

from src.intake.contracts import HTTP_STATUS, INTAKE_VERSION, IntakeError, SubmissionRequest, SubmissionResponse

OUT = Path(__file__).resolve().parents[2] / "func-intake" / "openapi.json"
REF = "#/components/schemas/{model}"


def build() -> dict:
    _, top = models_json_schema([(SubmissionRequest, "validation"), (SubmissionResponse, "serialization"),
                                 (IntakeError, "serialization")], ref_template=REF)

    def body(model, text):
        return {"description": text, "content": {"application/json": {"schema": {"$ref": REF.format(model=model.__name__)}}}}

    errors = {str(s): body(IntakeError, f"`{c}`" + (" (retryable)" if c == "upstream_unavailable" else ""))
              for c, s in sorted(HTTP_STATUS.items(), key=lambda kv: kv[1])}
    return {
        "openapi": "3.1.0",
        "info": {"title": "Permits intake API (UC1)", "version": INTAKE_VERSION,
                 "description": ("Submit an application pack; get a case. Sending the same submission ID again with the "
                                 "same content returns the same case. Exercise content: fictional data.")},
        "servers": [{"url": "/api"}],
        # D-062: callers present an Entra ID token; the platform checks it before the code runs.
        "components": {"schemas": top.get("$defs", {}),
                       "securitySchemes": {"entra": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}}},
        "security": [{"entra": []}],
        "paths": {"/submissions": {"post": {
            "operationId": "submit_application",
            "summary": "Submit an application pack and create a case",
            "requestBody": {"required": True, "content": {"application/json": {
                "schema": {"$ref": REF.format(model="SubmissionRequest")}}}},
            "responses": {"201": body(SubmissionResponse, "Case created"),
                          "200": body(SubmissionResponse, "Already received with the same content: the existing case"),
                          "401": {"description": "No valid Entra token for this API: refused by the platform's "
                                                 "sign-in check before the code runs (no body)"},
                          **errors},
        }}},
    }


def render(doc: dict) -> str:
    return json.dumps(doc, indent=2, sort_keys=True) + "\n"


def write(path: Path = OUT) -> str:
    new = build()
    if path.exists():
        old = json.loads(path.read_text())
        same_version = old["info"]["version"] == new["info"]["version"]
        strip = lambda d: {**d, "info": {k: v for k, v in d["info"].items() if k != "version"}}   # noqa: E731
        if same_version and strip(old) != strip(json.loads(render(new))):
            raise SystemExit(f"The intake contract changed but INTAKE_VERSION is still {INTAKE_VERSION}. "
                             "Bump it in src/intake/contracts.py, then run --write again.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(new))
    return str(path)


def is_current(path: Path = OUT) -> bool:
    return path.exists() and path.read_text() == render(build())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.write:
        print("wrote", write())
    elif not is_current():
        sys.exit("func-intake/openapi.json is out of date: run `python -m src.intake.openapi --write`.")
    else:
        print("openapi.json is current")


if __name__ == "__main__":
    main()
