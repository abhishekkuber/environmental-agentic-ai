"""The officer copilot's connector description: Swagger 2.0 for the three copilot tools (Part G step G3; D-121).

WHAT: builds `powerplatform/copilot/tools-connector.swagger.json` from the same Pydantic models func-tools validates
      with (src/tools/registry.py COPILOT_TOOLS): one POST operation per copilot tool (get_case_summary,
      get_finding_evidence, submit_review), its body schema, its 200 result and the error shape. JSON Schema features
      Swagger 2.0 lacks are rewritten: `$defs` → `definitions`, "X or null" → X with `x-nullable`, `const` → a one-value
      `enum`. The host is the placeholder {{TOOLS_HOST}} in the repo copy.
        python -m powerplatform.copilot_openapi --write              # the repo copy (placeholder host)
        python -m powerplatform.copilot_openapi --check              # exit 1 if the repo copy is out of date
        python -m powerplatform.copilot_openapi --import-copy <file>  # a copy with the real host, for the portal import;
                                                                      # write it outside the repo (it names the Function App)
WHY:  Power Platform custom connectors import OpenAPI 2.0 (Swagger), while func-tools publishes OpenAPI 3.1
      (src/tools/openapi.py). Generating both from the models means the connector can't drift from the code (T2).
      Only the copilot's three operations are in it: the connector can't reach the agents' tools, and the copilot's
      model sees only tools it may use (D-121, D-123). Sign-in (OAuth 2.0, Microsoft Entra ID, on-behalf-of) is set
      on the connector's Security tab, so no security section is written here (the secret never enters a file, D-122).
TESTS (tests/test_copilot_swagger.py): exactly the three copilot operations, each with a summary and description;
      no JSON Schema keyword Swagger 2.0 rejects ($defs, anyOf, const, $schema) anywhere; every $ref resolves; optional
      fields marked x-nullable; submit_review as the topic sends it (reason and feedback_text required plain strings, no list
      form); the version carries the connector revision; the repo copy is current and keeps the host placeholder.
Exercise content: fictional data.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic.json_schema import models_json_schema

from src.tools.contracts import TOOL_VERSION, ToolError
from src.tools.registry import COPILOT_TOOLS

OUT = Path(__file__).resolve().parent / "copilot" / "tools-connector.swagger.json"
REF = "#/definitions/{model}"
HOST = "{{TOOLS_HOST}}"


def _swagger2(node):
    """Rewrite one JSON Schema node (recursively) into what Swagger 2.0 accepts."""
    if isinstance(node, list):
        return [_swagger2(n) for n in node]
    if not isinstance(node, dict):
        return node
    node = dict(node)
    any_of = node.pop("anyOf", None)
    if any_of is not None:
        kinds = [k for k in any_of if k.get("type") != "null"]
        if len(kinds) != 1:
            raise ValueError(f"can't express anyOf {any_of} in Swagger 2.0")
        merged = {**_swagger2(kinds[0]), **{k: v for k, v in node.items() if k != "default" or v is not None}}
        if len(kinds) < len(any_of):
            merged["x-nullable"] = True
        return {k: _swagger2(v) for k, v in merged.items()}
    if "const" in node:
        node["enum"] = [node.pop("const")]
    if node.get("default", 0) is None:
        node.pop("default")
    node.pop("examples", None)
    return {k: _swagger2(v) for k, v in node.items()}


CONNECTOR_REVISION = 1   # raised when only the connector description changes (Copilot Studio caches by version)


def _submit_for_the_topic(schema: dict) -> None:
    """What the Copilot Studio topic can send (BF-G14, BF-G15): `feedback_text` and `reason` as required plain strings;
    the list form `feedback` left out. Copilot Studio can't set a list of records from a topic, and refused an optional,
    nullable, 30,000-character string input. func-tools still accepts all three forms and enforces the limits."""
    props = schema["properties"]
    props.pop("feedback", None)
    props["feedback_text"] = {"type": "string", "title": "Feedback Text",
                              "description": "The officer's per-finding feedback as one JSON list: requirement_code, action "
                                             "and reason for each finding."}
    props["reason"] = {k: v for k, v in props["reason"].items() if k != "x-nullable"}
    schema["required"] = ["case_id", "run_id", "outcome", "reason", "feedback_text"]


def build(host: str = HOST) -> dict:
    models = [(t.input_model, "validation") for t in COPILOT_TOOLS] + \
             [(t.output_model, "serialization") for t in COPILOT_TOOLS] + [(ToolError, "serialization")]
    _, top = models_json_schema(models, ref_template=REF)
    definitions = _swagger2(top.get("$defs", {}))
    _submit_for_the_topic(definitions["SubmitReviewInput"])

    def ref(model) -> dict:
        return {"$ref": REF.format(model=model.__name__)}

    paths = {}
    for t in COPILOT_TOOLS:
        paths[f"/tools/{t.name}"] = {"post": {
            "operationId": t.name,
            "summary": t.summary,
            "description": t.description,
            "consumes": ["application/json"],
            "produces": ["application/json"],
            "parameters": [{"name": "body", "in": "body", "required": True, "schema": ref(t.input_model)}],
            "responses": {
                "200": {"description": "Result", "schema": ref(t.output_model)},
                "default": {"description": "Error: forbidden, not_your_department, not_found, not_ready, invalid_input "
                                           "or upstream_unavailable (retry)", "schema": ref(ToolError)},
            },
        }}
    return {
        "swagger": "2.0",
        "info": {"title": "Permits officer copilot tools", "version": f"{TOOL_VERSION}-{CONNECTOR_REVISION}",
                 "description": ("Case summary, finding evidence and review submission for the officer copilot, called "
                                 "as the signed-in officer. Exercise content: fictional data.")},
        "host": host,
        "basePath": "/api",
        "schemes": ["https"],
        "paths": paths,
        "definitions": definitions,
    }


def render(doc: dict) -> str:
    return json.dumps(doc, indent=2, sort_keys=True) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    g.add_argument("--import-copy", metavar="FILE")
    ap.add_argument("--host", help="the Function App host name, for --import-copy")
    a = ap.parse_args()
    if a.write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(render(build()))
        print("wrote", OUT)
    elif a.check:
        if not OUT.exists() or OUT.read_text() != render(build()):
            sys.exit("powerplatform/copilot/tools-connector.swagger.json is out of date: run with --write.")
        print("connector description is current")
    else:
        if not a.host:
            sys.exit("--import-copy needs --host <func-tools host name>")
        Path(a.import_copy).write_text(render(build(a.host)))
        print("wrote", a.import_copy)


if __name__ == "__main__":
    main()
