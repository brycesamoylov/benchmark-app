"""Synthetic meeting worksheet with pending definitions and preserved wording."""
from packages.reviewer.goal_worksheet import render_goal_worksheet, FIELDS


def test_worksheet_preserves_wording_and_status_but_leaves_decisions_blank():
    data = {"summary": {"goals": 1, "schools": 1}, "schools": [{"name": "Synthetic <School>", "goals": [
        {"title": "Average achievement", "description": "Reading & Math >= target <script>unsafe</script>",
         "status": "not_evaluated", "status_reason": "Exact population needs review."}
    ]}]}
    html = render_goal_worksheet(data)
    assert "Synthetic &lt;School&gt;" in html
    assert "&lt;script&gt;unsafe&lt;/script&gt;" in html
    assert "Current status: Not Evaluated" in html
    assert "Exact population needs review." in html
    assert html.count('<textarea ') == len(FIELDS)
    assert '</textarea>' in html
    assert 'not active mappings' in html
    assert 'do not change evaluations' in html
