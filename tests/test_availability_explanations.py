"""Synthetic provenance states; no real source data in fixtures."""
from packages.assessment_trends.service import _value_json


def test_absent_and_matched_blank_are_distinct():
    missing = _value_json(None)
    assert missing["availability_kind"] == "missing_result"
    assert "No matching district result" in missing["explanation"]
    row = dict(numeric=None, display=None, status="unavailable", count=None,
               source_kind="statewide_district", source_filename="synthetic.xlsx",
               district_code="10001", assessment="M-STEP", subject="ELA", grade="All Grades", school_year="2025-26")
    blank = _value_json(row)
    assert blank["availability_kind"] == "source_unavailable"
    assert "matching source record exists" in blank["explanation"]
    assert "10001" in blank["explanation"] and "synthetic.xlsx" in blank["explanation"]
    assert blank["numeric"] is None


def test_suppression_bound_and_zero_keep_source_meaning():
    base = dict(numeric=None, display="*", status="suppressed", count=None,
                source_kind="statewide_district", source_filename="synthetic.xlsx")
    hidden = _value_json(base)
    assert "does not establish the exact reason" in hidden["explanation"]
    assert hidden["display"] == "*" and hidden["numeric"] is None
    bound = _value_json({**base, "status": "qualified", "display": "<5%"})
    assert bound["display"] == "<5%" and "bounded result" in bound["explanation"]
    zero = _value_json({**base, "status": "reported", "display": None, "numeric": 0})
    assert zero["display"] == "0%" and zero["numeric"] == 0
