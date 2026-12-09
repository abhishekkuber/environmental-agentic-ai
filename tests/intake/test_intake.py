"""Tests for the intake API (Phase 3 Part B, step B2; FR-1.1; D-060 to D-066).
Offline: the 105 generated packs (their portal_payload + PDFs), an in-memory ledger, a fake store, a fake Graph and
a fake SQL connection. The live checks against Azure are B5 and B7.
Exercise content: fictional data.
"""
from __future__ import annotations

import base64
import json
import logging
from datetime import date
from pathlib import Path

import pytest

from src.common.audit import INSERT_SQL as AUDIT_SQL
from src.common.audit import AuditStep
from src.intake import openapi
from src.intake.ledger import AlreadyExists, MemoryLedger, SqlLedger
from src.intake.store import LocalStore, SharePointStore
from src.intake.submit import IntakeDeps, run_intake
from src.tools.config_source import SeedConfig
from src.tools.contracts import CaseContext
from src.tools.document_source import SharePointDocuments

PACKS = Path(__file__).resolve().parents[2] / "data" / "output" / "packs"
FACTS = {p.name: json.loads((p / "facts.json").read_text()) for p in sorted(PACKS.iterdir()) if (p / "facts.json").exists()}
TODAY = date(2026, 12, 9)
CONFIG = SeedConfig()


class FakeStore:
    def __init__(self, fail_after: int | None = None):
        self.files: dict[str, bytes] = {}
        self.fail_after = fail_after

    def put(self, department, case_id, file_name, data):
        if self.fail_after is not None and len(self.files) >= self.fail_after:
            from src.intake.contracts import IntakeFailure
            raise IntakeFailure("upstream_unavailable", "SharePoint is busy; send the pack again shortly.")
        self.files[f"{department}/{case_id}/{file_name}"] = data


def deps(ledger=None, store=None):
    return IntakeDeps(ledger=ledger or MemoryLedger(), store=store or FakeStore(), config=CONFIG, today=lambda: TODAY)


def payload(pack_id: str, parent_map: dict | None = None) -> dict:
    """The portal's request for a pack: portal_payload minus contact_email (not part of our contract), plus files."""
    f = FACTS[pack_id]
    p = {k: v for k, v in f["portal_payload"].items() if k != "contact_email"}
    p["documents"] = [{"file_name": d["filename"], "declared_type": d["declared_type"],
                       "content_base64": base64.b64encode((PACKS / pack_id / d["filename"]).read_bytes()).decode()}
                      for d in p["documents"]]
    if p["parent_case_id"]:
        p["parent_case_id"] = (parent_map or {})[p["parent_case_id"]]
    return p


def send(body, d, channel="portal_api"):
    status, text = run_intake(json.dumps(body) if isinstance(body, dict) else body, channel, d)
    return status, json.loads(text)


# ---------- the whole replay: all 105 generated packs ----------
@pytest.fixture(scope="module")
def replay():
    """Submit every pack, parents before resubmissions (what eval/replay_intake.py will do against Azure in B7)."""
    d = deps()
    allocated, results = {}, {}
    order = sorted(FACTS, key=lambda k: bool(FACTS[k]["portal_payload"]["parent_case_id"]))
    for pack in order:
        status, out = send(payload(pack, allocated), d)
        results[pack] = (status, out)
        if status == 201:
            allocated[FACTS[pack]["case_id"]] = out["case_id"]
    return d, results


def test_every_generated_pack_becomes_one_case(replay):
    d, results = replay
    assert {s for s, _ in results.values()} == {201}, {k: v for k, v in results.items() if v[0] != 201}
    assert len(d.ledger.rows) == len(FACTS) == 105 and len(d.ledger.audit) == 105
    ids = [o["case_id"] for _, o in results.values()]
    assert len(set(ids)) == 105


def test_department_and_case_number_follow_the_permit_type(replay):
    _, results = replay
    for pack, (_, out) in results.items():
        pt = FACTS[pack]["permit_type"]
        assert out["department"] == {"PT-1": "air_industrial", "PT-2": "groundwater"}[pt]
        assert out["case_id"].startswith({"PT-1": "UC1-PT1-", "PT-2": "UC1-PT2-"}[pt])
    pt1 = sorted(o["case_id"] for _, o in results.values() if o["case_id"].startswith("UC1-PT1"))
    assert pt1[0] == "UC1-PT1-000001" and pt1[-1] == f"UC1-PT1-{len(pt1):06d}"   # no gaps, no reuse


def test_rows_equal_the_generated_facts(replay):
    d, results = replay
    for pack, (_, out) in results.items():
        row, f = d.ledger.rows[f"SUB-{pack}"], FACTS[pack]
        assert (row["applicant_id"], row["site_id"], row["application_date"].isoformat(), row["channel"]) == \
               (f["applicant"]["applicant_id"], f["site"]["site_id"], f["application_date"], "portal_api")
        assert row["sharepoint_path"] == f"Applications/{out['department']}/{out['case_id']}"


def test_files_are_stored_byte_for_byte(replay):
    d, results = replay
    for pack, (_, out) in results.items():
        for doc in out["documents"]:
            stored = d.store.files[f"{out['department']}/{out['case_id']}/{doc['file_name']}"]
            assert stored == (PACKS / pack / doc["file_name"]).read_bytes()


def test_audit_row_for_each_case(replay):
    d, results = replay
    a = next(s for s in d.ledger.audit if s.case_id == results["P1-001"][1]["case_id"])
    assert (a.step_name, a.actor_type, a.actor_id) == ("intake.received", "system", "func-intake")
    assert a.input_hash == d.ledger.rows["SUB-P1-001"]["pack_sha256"]
    ref = json.loads(a.output_ref)
    assert ref["channel"] == "portal_api" and len(ref["files"]) == 5
    assert "Bray" not in a.output_ref        # IDs and hashes only, no names


def test_resubmissions_point_at_their_parent(replay):
    d, results = replay
    rs = [p for p in FACTS if FACTS[p]["portal_payload"]["parent_case_id"]]
    assert len(rs) == 15
    for pack in rs:
        parent_pack = FACTS[pack]["portal_payload"]["parent_case_id"].removeprefix("UC1-")
        assert d.ledger.rows[f"SUB-{pack}"]["parent_case_id"] == results[parent_pack][1]["case_id"]


# ---------- the same pack twice (FR-1.1 idempotency) ----------
def test_same_pack_twice_gives_one_case():
    d = deps()
    s1, a = send(payload("P1-001"), d)
    s2, b = send(payload("P1-001"), d)
    assert (s1, s2) == (201, 200) and a["case_id"] == b["case_id"] and b["duplicate"] is True
    assert len(d.ledger.rows) == 1 and len(d.ledger.audit) == 1 and d.ledger.numbers["PT-1"] == 1


def test_same_files_in_another_order_is_still_the_same_pack():
    d = deps()
    p = payload("P1-001")
    send(p, d)
    p["documents"].reverse()
    assert send(p, d)[0] == 200


def test_same_id_changed_pack_is_a_conflict():
    d = deps()
    p = payload("P1-001")
    send(p, d)
    p["documents"][1] = payload("P1-002")["documents"][1]
    status, out = send(p, d)
    assert (status, out["code"], out["retryable"]) == (409, "conflict", False)
    assert len(d.ledger.rows) == 1


def test_two_identical_requests_at_once():
    """Both pass the 'seen before?' check; the second insert hits the primary key and is answered as a resend."""
    class RacingLedger(MemoryLedger):
        def create(self, row, audit):
            other = dict(row, case_id="UC1-PT1-000099")
            super().create(other, audit)          # the other request wins the race ...
            raise AlreadyExists                   # ... so ours finds the key taken
    d = deps(ledger=RacingLedger())
    status, out = send(payload("P1-001"), d)
    assert (status, out["case_id"], out["duplicate"]) == (200, "UC1-PT1-000099", True)


# ---------- every check refuses with a 400 that names the field (and never echoes the value) ----------
def _bad(change):
    p = payload("P2-004")
    change(p)
    status, out = send(p, deps())
    assert (status, out["code"]) == (400, "invalid_input"), out
    return " | ".join(out["details"])


@pytest.mark.parametrize("change, where", [
    (lambda p: p.update(contact_email="x@example.test"), "contact_email"),             # not in the contract
    (lambda p: p.update(department="air_industrial"), "department"),                    # can't choose (D-018)
    (lambda p: p.update(case_id="UC1-PT2-000001"), "case_id"),                          # can't choose (D-061)
    (lambda p: p.update(submission_id="P2-004"), "submission_id"),
    (lambda p: p.update(applicant_id="APP-12"), "applicant_id"),
    (lambda p: p.update(site_id="SITE-x"), "site_id"),
    (lambda p: p.update(permit_type="PT-3"), "permit_type"),
    (lambda p: p.update(language="ar"), "language"),                                     # D-020
    (lambda p: p.update(application_date="2026-12-10"), "application_date: in the future"),  # D-060
    (lambda p: p.update(documents=[]), "documents: List should have at least 1 item"),
    (lambda p: p.update(documents=p["documents"] * 4), "documents: List should have at most 15 items"),
    (lambda p: p["documents"][0].update(file_name="../P1-001/application_form.pdf"), "documents.0.file_name"),
    (lambda p: p["documents"][0].update(file_name="form.docx"), "documents.0.file_name"),
    (lambda p: p["documents"][1].update(file_name=p["documents"][0]["file_name"].upper().replace(".PDF", ".pdf")),
     "documents[1].file_name: the same name appears twice"),
    (lambda p: p["documents"][0].update(content_base64="not base64!!"), "documents[0].content_base64: not valid base64"),
    (lambda p: p["documents"][0].update(content_base64=base64.b64encode(b"MZ\x90\x00 an exe").decode()),
     "documents[0].content_base64: not a PDF"),
    (lambda p: p["documents"][0].update(declared_type="P1-1"), "documents[0].declared_type: not a PT-2 checklist"),
])
def test_bad_packs_are_refused(change, where):
    assert where in _bad(change)


def test_refusals_never_echo_the_submitted_value():
    details = _bad(lambda p: p.update(applicant_id="APP-<script>"))
    assert "<script>" not in details


def test_too_large_file(monkeypatch):
    monkeypatch.setattr("src.intake.validate.MAX_FILE_BYTES", 1000)
    assert "larger than 20 MB" in _bad(lambda p: None)


# ---------- resubmission rules ----------
def _with_parent(parent_pack, child_change):
    d = deps()
    _, parent = send(payload(parent_pack), d)
    p = payload("P2-004")
    p["submission_id"] = "SUB-RS-TEST"
    p["parent_case_id"] = parent["case_id"]
    child_change(p)
    return send(p, d)


def test_resubmission_needs_an_existing_parent():
    p = payload("P2-004")
    p["parent_case_id"] = "UC1-PT2-000777"
    status, out = send(p, deps())
    assert status == 400 and "parent_case_id: no such case" in out["details"]


def test_resubmission_must_match_applicant_permit_and_date():
    status, out = _with_parent("P2-005", lambda p: None)          # P2-005 is another applicant
    assert status == 400 and "parent_case_id: belongs to a different applicant" in out["details"]
    status, out = _with_parent("P2-004", lambda p: p.update(application_date="2026-01-01"))
    assert status == 400 and "application_date: earlier than the parent case's" in out["details"]
    status, out = _with_parent("P2-004", lambda p: None)
    assert status == 201


# ---------- failures ----------
def test_upload_failure_writes_no_case_and_can_be_resent():
    d = deps(store=FakeStore(fail_after=2))
    status, out = send(payload("P1-001"), d)
    assert (status, out["code"], out["retryable"]) == (503, "upstream_unavailable", True)
    assert d.ledger.rows == {} and d.ledger.audit == []
    d.store.fail_after = None
    assert send(payload("P1-001"), d)[0] == 201                   # the resend works (a new number; the half folder is orphaned)


def test_unexpected_crash_is_a_safe_503(caplog):
    class Broken(MemoryLedger):
        def find(self, s):
            raise RuntimeError("driver exploded at 10.0.0.5")
    status, out = send(payload("P1-001"), deps(ledger=Broken()))
    assert status == 503 and "10.0.0.5" not in json.dumps(out)


def test_one_log_line_per_call_with_ids_only(caplog):
    caplog.set_level(logging.INFO, logger="intake")
    send(payload("P1-001"), deps())
    lines = [json.loads(r.message) for r in caplog.records if r.name == "intake"]
    assert len(lines) == 1 and lines[0]["status"] == 201 and lines[0]["submission_id"] == "SUB-P1-001"
    assert "Bray" not in caplog.text and "JVBER" not in caplog.text     # no names, no file content


# ---------- SQL: parameters only, one transaction, typed errors ----------
class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, *params):
        self.conn.calls.append((sql, params))
        if self.conn.fail_on and self.conn.fail_on in sql:
            raise RuntimeError(self.conn.fail_msg)
        return self

    def fetchone(self):
        return self.conn.result


class FakeConn:
    def __init__(self, result=None, fail_on=None, fail_msg="boom"):
        self.calls, self.result, self.fail_on, self.fail_msg = [], result, fail_on, fail_msg
        self.autocommit, self.committed, self.rolled_back = True, False, False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        pass


ROW = {"submission_id": "SUB-P1-001", "case_id": "UC1-PT1-000001", "channel": "portal_api", "permit_type": "PT-1",
       "department": "air_industrial", "applicant_id": "APP-0233", "site_id": "SITE-0292",
       "application_date": date(2026, 7, 20), "language": "en",
       "sharepoint_path": "Applications/air_industrial/UC1-PT1-000001", "parent_case_id": None, "pack_sha256": "a" * 64}
AUDIT = AuditStep(case_id="UC1-PT1-000001", step_name="intake.received", actor_type="system", actor_id="func-intake")


def test_sql_uses_parameters_and_one_transaction():
    c = FakeConn()
    SqlLedger(connect=lambda: c).create(ROW, AUDIT)
    assert c.committed and not c.autocommit
    (sql1, p1), (sql2, p2) = c.calls
    assert sql1.startswith("INSERT INTO work.submissions") and "APP-0233" not in sql1 and "APP-0233" in p1[0]
    assert sql2 == AUDIT_SQL and "intake.received" in p2[0]


def test_failed_audit_insert_rolls_the_case_back():
    c = FakeConn(fail_on="audit.agent_steps")
    with pytest.raises(Exception) as e:
        SqlLedger(connect=lambda: c).create(ROW, AUDIT)
    assert c.rolled_back and not c.committed and e.value.error.code == "upstream_unavailable"


def test_duplicate_key_becomes_already_exists():
    c = FakeConn(fail_on="work.submissions", fail_msg="Violation of PRIMARY KEY constraint (2627)")
    with pytest.raises(AlreadyExists):
        SqlLedger(connect=lambda: c).create(ROW, AUDIT)


def test_sequence_name_never_comes_from_input():
    c = FakeConn(result=(7,))
    assert SqlLedger(connect=lambda: c).next_number("PT-2") == 7
    assert c.calls[0][0] == "SELECT NEXT VALUE FOR work.case_seq_pt2"
    with pytest.raises(KeyError):
        SqlLedger(connect=lambda: c).next_number("PT-2; DROP TABLE x")


def test_sql_down_is_retryable():
    def down():
        raise ConnectionError("login timeout")
    status, out = send(payload("P1-001"), deps(ledger=SqlLedger(connect=down)))
    assert (status, out["code"], out["retryable"]) == (503, "upstream_unavailable", True)


# ---------- storage: the path intake writes is the path extract_document reads (D-058) ----------
class FakeGraph:
    def __init__(self, status=201):
        self.status, self.urls = status, []

    def put(self, url, data=None, headers=None, timeout=None):
        self.urls.append(url)
        return type("R", (), {"status_code": self.status})()

    def get(self, url, headers=None, timeout=None):
        self.urls.append(url)
        return type("R", (), {"status_code": 200, "content": b"%PDF-1.7"})()


def test_sharepoint_write_path_equals_extract_document_read_path():
    g = FakeGraph()
    SharePointStore(drive_id="drv", token=lambda: {}, session=g).put("groundwater", "UC1-PT2-000004", "site_plan.pdf", b"%PDF")
    case = CaseContext(case_id="UC1-PT2-000004", permit_type="PT-2", department="groundwater", application_date="2026-10-16")
    SharePointDocuments(drive_id="drv", token=lambda: {}, session=g).read(case, "site_plan.pdf")
    assert g.urls[0] == g.urls[1] == \
        "https://graph.microsoft.com/v1.0/drives/drv/root:/groundwater/UC1-PT2-000004/site_plan.pdf:/content"


@pytest.mark.parametrize("status, code", [(403, "misconfigured"), (429, "upstream_unavailable"), (503, "upstream_unavailable")])
def test_sharepoint_errors_are_typed(status, code):
    d = deps(store=SharePointStore(drive_id="drv", token=lambda: {}, session=FakeGraph(status)))
    s, out = send(payload("P1-001"), d)
    assert out["code"] == code and d.ledger.rows == {}


def test_local_store_layout(tmp_path):
    LocalStore(tmp_path).put("air_industrial", "UC1-PT1-000001", "site_plan.pdf", b"%PDF")
    assert (tmp_path / "air_industrial" / "UC1-PT1-000001" / "site_plan.pdf").read_bytes() == b"%PDF"


# ---------- the contract file ----------
def test_openapi_is_current():
    assert openapi.is_current(), "run: python -m src.intake.openapi --write"


# ---------- caller: the role check behind Easy Auth (B4, src/intake/caller.py) ----------
from src.intake import caller  # noqa: E402


def _principal(claims, role_typ="roles"):
    raw = json.dumps({"auth_typ": "aad", "name_typ": "name", "role_typ": role_typ, "claims": claims})
    return base64.b64encode(raw.encode()).decode().rstrip("=")      # padding dropped, as some proxies do


ADMIN = [{"typ": "aud", "val": "2b2b24ec-4f16-41da-9b75-e88d80e9f4ae"}, {"typ": "roles", "val": "Submission.Submit"}]


def test_caller_with_the_role_passes():
    assert caller.check({"X-MS-CLIENT-PRINCIPAL": _principal(ADMIN)}, enforce=True) is None


@pytest.mark.parametrize("headers", [
    {"X-MS-CLIENT-PRINCIPAL": _principal([{"typ": "roles", "val": "Something.Else"}])},   # signed in, wrong role
    {},                                                                                      # no header at all
    {"X-MS-CLIENT-PRINCIPAL": "not base64 json"},                                           # garbled
])
def test_caller_without_the_role_is_refused(headers):
    status, body = caller.check(headers, enforce=True)
    assert status == 403
    assert json.loads(body)["code"] == "forbidden"


def test_role_found_under_the_long_claim_name():
    uri = "http://schemas.microsoft.com/ws/2008/06/identity/claims/role"
    hdr = _principal([{"typ": uri, "val": "Submission.Submit"}], role_typ=uri)
    assert caller.check({"x-ms-client-principal": hdr}, enforce=True) is None


def test_check_on_by_default_off_only_when_switched_off(monkeypatch):
    monkeypatch.delenv("INTAKE_REQUIRE_ROLE", raising=False)
    assert caller.check({}) is not None                      # Azure: setting absent → enforced
    monkeypatch.setenv("INTAKE_REQUIRE_ROLE", "false")
    assert caller.check({}) is None                          # laptop: func start without Easy Auth
