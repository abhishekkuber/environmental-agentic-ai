"""Tests for powerplatform/evidence.py (offline). Exercise content: fictional data."""
from powerplatform.evidence import clean, run_summary


def test_clean_cuts_sign_in_names_and_keeps_only_url_paths():
    row = {"tm_approver": "reviewer.air@contoso.onmicrosoft.com",
           "tm_reason": "Asked head.air@contoso.onmicrosoft.com to check",
           "tm_letterlink": "https://contoso.sharepoint.com/sites/Permits/Drafts/air_industrial/UC1-PT1-000089/letter.docx",
           "tm_outcome": 1, "tm_escalated": False}
    out = clean(row)
    assert out["tm_approver"] == "reviewer.air"
    assert out["tm_reason"] == "Asked head.air to check"
    assert out["tm_letterlink"] == "/sites/Permits/Drafts/air_industrial/UC1-PT1-000089/letter.docx"
    assert out["tm_outcome"] == 1 and out["tm_escalated"] is False
    assert "contoso" not in str(out)


def test_clean_drops_odata_keys_and_keeps_display_text():
    row = {"@odata.etag": 'W/"1"', "tm_status": 3,
           "tm_status@OData.Community.Display.V1.FormattedValue": "ready_for_review",
           "_tm_case_value@Microsoft.Dynamics.CRM.lookuplogicalname": "tm_permitcase"}
    assert clean(row) == {"tm_status": 3, "tm_status_display": "ready_for_review"}


def test_run_summary_keeps_status_error_and_failed_step():
    run = {"name": "0858", "properties": {"startTime": "2026-12-17T12:15:00Z", "endTime": "2026-12-17T12:25:46Z",
                                          "status": "Failed", "trigger": {"name": "Recurrence"},
                                          "error": {"code": "ActionFailed", "message": "x@contoso.com"}}}
    s = run_summary(run, "Add_a_new_row")
    assert s == {"run": "0858", "start": "2026-12-17T12:15:00Z", "end": "2026-12-17T12:25:46Z", "status": "Failed",
                 "trigger": "Recurrence", "error_code": "ActionFailed", "failed_step": "Add_a_new_row"}
