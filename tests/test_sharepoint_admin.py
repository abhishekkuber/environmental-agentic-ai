"""Argument parsing of the one-off SharePoint grant script: see the TESTS section of src/sharepoint/grant_list.py.
Exercise content: fictional data.
"""
import pytest

from src.sharepoint.grant_list import GRANTS, LIBRARY, parse


def test_no_arguments_keeps_the_applications_defaults():
    assert parse([]) == (LIBRARY, GRANTS) == ("Applications", [("id-func-intake-dev", "write"),
                                                                ("id-func-tools-dev", "read")])


def test_part_e_grants():
    assert parse(["Drafts", "id-func-tools-dev:write"]) == ("Drafts", [("id-func-tools-dev", "write")])
    assert parse(["Templates", "id-func-tools-dev:read"]) == ("Templates", [("id-func-tools-dev", "read")])


@pytest.mark.parametrize("argv", [["Drafts"], ["Drafts", "id-func-tools-dev:owner"],
                                  ["Drafts", "id-func-tools-dev:fullcontrol"], ["Drafts", "someone:write"],
                                  ["Drafts", "id-func-tools-dev"]])
def test_refused(argv):
    with pytest.raises(SystemExit):
        parse(argv)
