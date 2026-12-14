"""The copilot connector's Swagger 2.0 description (Part G step G3): see powerplatform/copilot_openapi.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import json

from powerplatform.copilot_openapi import HOST, OUT, build, render

REJECTED = {"$defs", "anyOf", "oneOf", "allOf", "const", "$schema", "prefixItems"}


def walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield path, k, v
            yield from walk(v, f"{path}/{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, f"{path}/{i}")


def test_only_the_three_copilot_operations():
    doc = build()
    assert doc["swagger"] == "2.0"
    ops = {p["post"]["operationId"]: p["post"] for p in doc["paths"].values()}
    assert set(ops) == {"get_case_summary", "get_finding_evidence", "submit_review"}
    assert all(o["summary"] and o["description"] for o in ops.values())


def test_no_keyword_swagger2_rejects_and_every_ref_resolves():
    doc = build()
    bad = [(p, k) for p, k, _ in walk(doc) if k in REJECTED]
    assert not bad, bad
    refs = {v for _, k, v in walk(doc) if k == "$ref"}
    assert refs and all(r.removeprefix("#/definitions/") in doc["definitions"] for r in refs)


def test_optional_fields_are_nullable():
    d = build()["definitions"]
    assert d["SubmitReviewInput"]["properties"]["reason"]["x-nullable"] is True
    assert d["CaseSummaryOutput"]["properties"]["recommendation"]["x-nullable"] is True
    assert d["FeedbackItem"]["properties"]["action"]["enum"] == ["accept", "edit", "reject"]


def test_repo_copy_is_current_and_keeps_the_placeholder_host():
    assert OUT.read_text() == render(build())
    assert json.loads(OUT.read_text())["host"] == HOST
