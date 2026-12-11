"""The Dataverse table definitions, offline: see the TESTS section of powerplatform/dataverse_tables.py.
Exercise content: fictional data.
"""
from powerplatform.dataverse_tables import OPTION_PREFIX, PREFIX, TABLES

APPLICANT_WORDS = ("applicant", "address", "activity", "name_of", "document_text", "quote")


def test_every_component_carries_the_publisher_prefix():
    for name, t in TABLES.items():
        assert name.startswith(PREFIX + "_") and t["primary"][0].startswith(PREFIX + "_")
        assert all(c["SchemaName"].startswith(PREFIX + "_") for c in t["columns"])


def test_choice_values_are_in_the_publishers_range():
    for t in TABLES.values():
        for c in t["columns"]:
            if c["@odata.type"].endswith("PicklistAttributeMetadata"):
                values = [o["Value"] for o in c["OptionSet"]["Options"]]
                assert all(OPTION_PREFIX * 10000 <= v < (OPTION_PREFIX + 1) * 10000 for v in values)
                assert len(set(values)) == len(values)


def test_decision_and_feedback_point_to_the_case_and_the_case_has_a_key():
    assert TABLES["tm_reviewdecision"]["lookup"][0] == TABLES["tm_reviewfeedback"]["lookup"][0] == "tm_case"
    assert TABLES["tm_permitcase"]["key"][2] == ["tm_caseid"]


def test_no_column_for_applicant_text():
    for t in TABLES.values():
        for c in t["columns"]:
            assert not any(w in c["SchemaName"] for w in APPLICANT_WORDS), c["SchemaName"]


def test_outcomes_match_the_agents_recommendation_codes():
    outcome = next(c for c in TABLES["tm_reviewdecision"]["columns"] if c["SchemaName"] == "tm_outcome")
    labels = [o["Label"]["LocalizedLabels"][0]["Label"] for o in outcome["OptionSet"]["Options"]]
    assert labels == ["approve", "approve_with_conditions", "refuse", "request_information"]
