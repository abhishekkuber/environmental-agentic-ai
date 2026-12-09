"""The drop folder (src/intake/drop.py, Part B B6): a fake SharePoint filled with real generated packs.

Exercise content: fictional data.
"""
from __future__ import annotations

import pytest

from src.intake import drop
from src.intake.contracts import IntakeFailure
from src.intake.drop import (F_APPLICANT, F_DOCTYPE, F_PERMIT, F_READY, F_SITE, F_STATUS, run_once,
                             submission_id)
from src.intake.ledger import MemoryLedger
from tests.intake.test_intake import FACTS, PACKS, FakeStore, deps

NAMES = {"C1": "Application form", "C2": "Site plan", "C3": "Trade licence", "C4": "Evidence of land ownership",
         "P1-1": "Emissions and waste summary", "P2-1": "Well design statement", "P2-2": "Hydrogeological survey report"}


class FakeGraph:
    """Folders as dicts; records every status write and delete. `fail` makes one method raise."""

    def __init__(self):
        self.items: dict[str, dict] = {}        # id → item (with "parent" path or parent id)
        self.data: dict[str, bytes] = {}
        self.writes: list[tuple[str, dict]] = []
        self.deleted: list[str] = []
        self.listed: list[str] = []
        self.fail: dict[str, IntakeFailure] = {}
        self._n = 0

    def _id(self):
        self._n += 1
        return f"01FAKE{self._n:04d}"

    def drop_pack(self, department, name, pack, permit=None, ready=True, skip_type=None, **over):
        portal = FACTS[pack]["portal_payload"]
        fid = self._id()
        fields = {F_PERMIT: permit or portal["permit_type"], F_APPLICANT: portal["applicant_id"],
                  F_SITE: portal["site_id"], F_READY: ready, **over}
        self.items[fid] = {"id": fid, "name": name, "folder": True, "size": 0, "parent": f"{department}/_drop",
                           "modified": "2026-12-09T09:30:00Z", "fields": {k: v for k, v in fields.items() if v is not None}}
        for d in portal["documents"]:
            did = self._id()
            data = (PACKS / pack / d["filename"]).read_bytes()
            ftype = None if d["filename"] == skip_type else f"{d['declared_type']} {NAMES[d['declared_type']]}"
            self.items[did] = {"id": did, "name": d["filename"], "folder": False, "size": len(data), "parent": fid,
                               "modified": "", "fields": {F_DOCTYPE: ftype} if ftype else {}}
            self.data[did] = data
        return fid

    def _maybe_fail(self, method):
        if method in self.fail:
            raise self.fail.pop(method)

    def children(self, path=None, item_id=None):
        self.listed.append(path or item_id)
        key = path or item_id
        return [dict(i) for i in self.items.values() if i["parent"] == key and i["id"] not in self.deleted]

    def content(self, item_id):
        self._maybe_fail("content")
        return self.data[item_id]

    def set_fields(self, item_id, fields):
        self._maybe_fail("set_fields")
        self.writes.append((item_id, fields))
        self.items[item_id]["fields"].update(fields)

    def delete(self, item_id):
        self.deleted.append(item_id)


class CountingLedger(MemoryLedger):
    def __init__(self):
        super().__init__()
        self.calls = 0

    def find(self, submission_id):
        self.calls += 1
        return super().find(submission_id)


def status(g, fid):
    return g.items[fid]["fields"].get(F_STATUS)


def test_ready_folder_becomes_one_case_and_is_cleared():
    g, store, ledger = FakeGraph(), FakeStore(), MemoryLedger()
    fid = g.drop_pack("air_industrial", "Bray water", "P1-002")
    out = run_once(g, deps(ledger, store))
    case = out[0]["case_id"]
    assert out[0]["status"] == 201 and case == "UC1-PT1-000001"
    assert status(g, fid) == f"Submitted: {case} (5 files)" and g.items[fid]["fields"][F_READY] is False
    row = ledger.rows[submission_id(fid)]
    assert row["channel"] == "sharepoint_drop" and row["department"] == "air_industrial"
    assert row["application_date"].isoformat() == "2026-12-09"           # the day it was marked Ready (D-060)
    for d in FACTS["P1-002"]["portal_payload"]["documents"]:               # byte-identical in the case folder
        assert store.files[f"air_industrial/{case}/{d['filename']}"] == (PACKS / "P1-002" / d["filename"]).read_bytes()
    files = [i for i in g.items.values() if i["parent"] == fid]
    assert sorted(g.deleted) == sorted(i["id"] for i in files)            # cleared; the folder itself stays
    assert fid not in g.deleted


def test_groundwater_pack_in_groundwater_drop():
    g, ledger = FakeGraph(), MemoryLedger()
    g.drop_pack("groundwater", "Allen agro", "P2-001")
    out = run_once(g, deps(ledger))
    assert out[0]["case_id"] == "UC1-PT2-000001"


def test_not_ready_and_loose_files_are_left_alone_and_sql_untouched():
    g, ledger = FakeGraph(), CountingLedger()
    fid = g.drop_pack("air_industrial", "still uploading", "P1-003", ready=False)
    g.items["loose"] = {"id": "loose", "name": "note.pdf", "folder": False, "size": 10,
                        "parent": "air_industrial/_drop", "modified": "", "fields": {F_READY: True}}
    assert run_once(g, deps(ledger)) == []
    assert ledger.calls == 0 and g.writes == [] and g.deleted == []
    assert status(g, fid) is None


@pytest.mark.parametrize("kw, expect", [
    ({F_SITE: None}, "fill in Site ID"),
    ({"skip_type": "site_plan.pdf"}, "site_plan.pdf has no Document type"),
    ({"permit": "PT-2"}, "PT-2 packs don't belong in the air_industrial drop folder"),
    ({"permit": "PT-9"}, "PT-9 packs don't belong"),
])
def test_officer_mistakes_give_a_readable_status_and_no_case(kw, expect):
    g, ledger = FakeGraph(), MemoryLedger()
    fid = g.drop_pack("air_industrial", "pack", "P1-004", **kw)
    out = run_once(g, deps(ledger))
    assert out[0]["case_id"] is None and ledger.rows == {}
    assert status(g, fid).startswith("Not submitted:") and expect in status(g, fid)
    assert g.items[fid]["fields"][F_READY] is False and g.deleted == []


def test_checks_from_submit_also_reach_the_status():
    g, ledger = FakeGraph(), MemoryLedger()
    fid = g.drop_pack("air_industrial", "pack", "P1-005")
    for i in g.items.values():                                   # declare every file as a PT-2 document
        if i["parent"] == fid:
            i["fields"][F_DOCTYPE] = "P2-1 Well design statement"
    run_once(g, deps(ledger))
    assert status(g, fid).startswith("Not submitted:") and ledger.rows == {}


def test_second_tick_after_a_failed_status_write_makes_no_second_case():
    g, ledger = FakeGraph(), MemoryLedger()
    fid = g.drop_pack("air_industrial", "pack", "P1-006")
    g.fail["set_fields"] = IntakeFailure("upstream_unavailable", "SharePoint is busy.")
    first = run_once(g, deps(ledger))
    assert first[0]["status"] == 503 and g.items[fid]["fields"][F_READY] is True and g.deleted == []
    second = run_once(g, deps(ledger))
    assert second[0]["status"] == 200 and len(ledger.rows) == 1          # duplicate, same case
    assert status(g, fid).startswith("Submitted: UC1-PT1-000001")


def test_sharepoint_down_keeps_ready_for_a_retry():
    g, ledger = FakeGraph(), MemoryLedger()
    fid = g.drop_pack("air_industrial", "pack", "P1-007")
    g.fail["content"] = IntakeFailure("upstream_unavailable", "SharePoint is busy.")
    run_once(g, deps(ledger))
    assert status(g, fid).startswith("Waiting:") and g.items[fid]["fields"][F_READY] is True
    assert ledger.rows == {}
    run_once(g, deps(ledger))                                            # next tick succeeds
    assert len(ledger.rows) == 1


def test_too_large_file_refused_without_downloading(monkeypatch):
    g, ledger = FakeGraph(), MemoryLedger()
    fid = g.drop_pack("air_industrial", "pack", "P1-008")
    big = next(i for i in g.items.values() if i["parent"] == fid)
    big["size"] = drop.MAX_FILE_BYTES + 1
    g.fail["content"] = AssertionError("must not download")                # would surface if content() were called
    run_once(g, deps(ledger))
    assert "larger than 20 MB" in status(g, fid) and ledger.rows == {}


def test_submission_id_is_stable_and_fits_the_contract():
    assert submission_id("01ABCDEF") == submission_id("01ABCDEF")
    assert submission_id("01ABCDEF") != submission_id("01ABCDEG")
    import re
    assert re.fullmatch(r"SUB-[A-Z0-9-]{3,30}", submission_id("01ABCDEF"))


class SleepingConfig:
    """The checklist reader while the serverless database wakes up (B6 live test, 2026-12-09)."""
    def items(self, permit_type):
        from src.tools.contracts import ToolFailure
        raise ToolFailure.unavailable("The configuration database didn't answer; try again shortly.")


def test_sleeping_database_gives_waiting_not_a_crash():
    g, ledger = FakeGraph(), MemoryLedger()
    fid = g.drop_pack("air_industrial", "pack", "P1-009")
    d = deps(ledger)
    d._config = SleepingConfig()
    out = run_once(g, d)
    assert out[0]["status"] == 503 and status(g, fid).startswith("Waiting:")
    assert g.items[fid]["fields"][F_READY] is True and ledger.rows == {}


def test_one_broken_folder_does_not_stop_the_others(monkeypatch):
    g, ledger = FakeGraph(), MemoryLedger()
    bad = g.drop_pack("air_industrial", "a bad one", "P1-010")
    good = g.drop_pack("air_industrial", "b good one", "P1-011")
    real = drop.build_request

    def flaky(department, folder, files, graph):
        if folder["id"] == bad:
            raise KeyError("something unexpected")
        return real(department, folder, files, graph)
    monkeypatch.setattr(drop, "build_request", flaky)
    run_once(g, deps(ledger))
    assert status(g, bad).startswith("Waiting:") and status(g, good).startswith("Submitted:")
