"""Build the tools' OpenAPI document from the Pydantic models (design standard T2, T16).

WHAT: walks the tool list (src/tools/registry.py) and writes func-tools/openapi.json: one POST path per
      tool, its input and output schemas, and the error shape for every error status.
        python -m src.tools.openapi --write    # regenerate the file (refuses a changed contract
                                               #  under an unchanged TOOL_VERSION)
        python -m src.tools.openapi --check    # exit 1 if the file is out of date (used by the tests)
WHY:  the brief wants tools as Azure Functions with OpenAPI (§2.3, §3.10) and contract tests (§3.12).
      Foundry agents (Part D) and the Copilot Studio connector (Part G) both read this file to learn what
      each tool does and accepts. Generating it from the same models the code validates with means the
      description can never drift from the behaviour.
Note: OpenAPI 3.1 (its schemas are plain JSON Schema, which Pydantic produces). If the Copilot Studio
      connector in Part G needs Swagger 2.0, convert this file there; the source of truth stays here.
TESTS (tests/tools/test_contracts.py):
  - func-tools/openapi.json equals what the models generate today;
  - every tool is in it, with a summary and a description;
  - a changed contract under an unchanged version number is refused.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic.json_schema import models_json_schema

from src.tools.contracts import HTTP_STATUS, TOOL_VERSION, ToolError
from src.tools.registry import COPILOT_TOOLS, TOOLS

OUT = Path(__file__).resolve().parents[2] / "func-tools" / "openapi.json"
REF = "#/components/schemas/{model}"


def build() -> dict:
    """The whole OpenAPI document as a dict."""
    # Input models are described as the caller must SEND them ("validation"); outputs as the tool
    # RETURNS them ("serialization"). Pydantic collects every nested model under components/schemas.
    tools = TOOLS + COPILOT_TOOLS          # copilot tools: called with the officer's token (Part G, D-121)
    models = [(t.input_model, "validation") for t in tools] + [(t.output_model, "serialization") for t in tools]
    models.append((ToolError, "serialization"))
    _, top = models_json_schema(models, ref_template=REF)
    schemas = top.get("$defs", {})

    def ref(model) -> dict:
        return {"$ref": REF.format(model=model.__name__)}

    by_status: dict[int, list[str]] = {}          # 403 has two codes (forbidden, not_your_department)
    for code, status in sorted(HTTP_STATUS.items(), key=lambda kv: kv[1]):
        by_status.setdefault(status, []).append(
            f"`{code}`" + (" (retryable)" if code in ("rate_limited", "upstream_unavailable") else ""))
    error_responses = {str(status): {"description": " or ".join(codes),
                                     "content": {"application/json": {"schema": ref(ToolError)}}}
                       for status, codes in by_status.items()}
    paths = {}
    for t in tools:
        paths[f"/tools/{t.name}"] = {"post": {
            "operationId": t.name,
            "summary": t.summary,
            "description": t.description,
            "requestBody": {"required": True, "content": {"application/json": {"schema": ref(t.input_model)}}},
            "responses": {"200": {"description": "Result", "content": {"application/json": {"schema": ref(t.output_model)}}},
                          **error_responses},
        }}
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Permits tools (UC1)",
            "version": TOOL_VERSION,
            "description": ("Tools for the permit agents (read-only, plus drafts) and for the officer copilot (case "
                            "summary, finding evidence, submit review; signed in as the officer). Every call names a "
                            "case; the tools look up the case's facts themselves. Exercise content: fictional data."),
        },
        "servers": [{"url": "/api"}],
        # D-054: callers present an Entra ID token; the platform checks it before the code runs.
        "components": {"schemas": schemas,
                       "securitySchemes": {"entra": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}}},
        "security": [{"entra": []}],
        "paths": paths,
    }


def render(doc: dict) -> str:
    return json.dumps(doc, indent=2, sort_keys=True) + "\n"


def _without_version(doc: dict) -> dict:
    d = json.loads(json.dumps(doc))
    d["info"].pop("version", None)
    return d


def write(path: Path = OUT) -> str:
    """Write the file. Refuse if the contract changed but TOOL_VERSION didn't (T16)."""
    new = build()
    if path.exists():
        old = json.loads(path.read_text())
        if _without_version(old) != _without_version(new) and old["info"]["version"] == new["info"]["version"]:
            raise SystemExit(f"The tool contract changed but TOOL_VERSION is still {TOOL_VERSION}. "
                             "Bump it in src/tools/contracts.py, then run --write again.")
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
        sys.exit("func-tools/openapi.json is out of date: run `python -m src.tools.openapi --write`.")
    else:
        print("openapi.json is current")


if __name__ == "__main__":
    main()
