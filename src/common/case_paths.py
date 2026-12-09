"""Where a case's documents live in the SharePoint `Applications` library: one rule, used by the writer and the reader.

WHAT: `case_folder("air_industrial", "UC1-PT1-000001")` → "air_industrial/UC1-PT1-000001"
      (a path inside the library; the library is the Graph "drive" APPLICATIONS_DRIVE_ID).
      `DROP_FOLDER` is the per-department drop folder's name ("_drop"; D-063). Case IDs start with "UC1-",
      so a case folder can never be the drop folder.
WHY:  the intake API writes here (Part B) and `extract_document` reads here (D-058). If the two built the path
      separately, a small difference would mean "file not found" for every case. The department folder comes
      first, so its permissions (only that department's group, D-033) cover every case in it.
TESTS (tests/intake/test_intake.py):
  - intake's SharePoint upload address and extract_document's read address, both built with this rule, are identical.
Exercise content: fictional data.
"""
from __future__ import annotations

DROP_FOLDER = "_drop"


def case_folder(department: str, case_id: str) -> str:
    return f"{department}/{case_id}"
