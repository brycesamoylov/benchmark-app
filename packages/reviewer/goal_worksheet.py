"""Offline, printable planning document; never modifies a goal or its mappings."""
from datetime import datetime, UTC
from html import escape

from apps.api.goals import goals_response


FIELDS = (
    "Source file / system and exact metric",
    "Population, enrollment rule and eligible grades",
    "Subject(s) and whether all subjects / alternatives must meet the goal",
    "School year, testing window, baseline and comparison period",
    "Calculation / statistic, unit and rounding rule",
    "Target, comparison direction and rule for subparts",
    "Missing-data / suppression handling and additional input needed",
    "Decision, approver and review date",
)


def render_goal_worksheet(data):
    """Escape contract wording; leave every meeting decision blank."""
    sections = []
    options = ['<option value="">All schools</option>']
    for index, school in enumerate(data["schools"]):
        options.append(f'<option value="{index}">{escape(school["name"])}</option>')
        articles = []
        for goal in school["goals"]:
            fields = ''.join(f'<label>{escape(label)}<textarea rows="2" aria-label="{escape(label)}"></textarea><div class="print-notes"></div></label>' for label in FIELDS)
            articles.append(f'''<article><h3>{escape(goal['title'])}</h3>
<p class="wording">{escape(goal.get('description') or '')}</p><small>Goal reference: {escape(str(goal.get('id') or ''))}</small>
<p class="evidence"><strong>Current status: {escape(goal['status'].replace('_', ' ').title())}</strong><br>{escape(goal.get('status_reason') or '')}</p>
<div class="decisions">{fields}</div></article>''')
        sections.append(f'<section data-school="{index}"><h2>{escape(school["name"])}</h2>{"".join(articles)}</section>')
    generated = datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Benchmark — Authorizer metric review</title>
<style>body{{font-family:Arial,sans-serif;color:#252329;max-width:1000px;margin:36px auto;padding:0 20px;line-height:1.5}}h1,h2{{color:#6e2438}}header{{border-bottom:3px solid #6e2438;padding-bottom:20px}}article{{border:1px solid #e6e2de;border-radius:8px;padding:20px;margin:18px 0;break-inside:avoid}}.wording{{white-space:pre-wrap}}.evidence{{background:#f8f8f6;padding:12px;font-size:13px}}.decisions{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}label{{display:grid;font-size:12px;font-weight:bold;gap:5px}}textarea{{font:14px Arial,sans-serif;padding:8px;border:1px solid #d4cfca;border-radius:4px;resize:vertical}}.print-notes{{display:none;white-space:pre-wrap;min-height:45px;border:1px solid #aaa;padding:8px}}.toolbar{{display:flex;gap:16px;align-items:center;padding:20px 0}}select,button{{padding:10px}}[hidden]{{display:none}}@media print{{.toolbar,.instructions,textarea{{display:none}}.print-notes{{display:block}}body{{margin:0;max-width:none;font-size:11px}}article{{padding:10px}}textarea{{border:1px solid #aaa;min-height:45px}}section{{break-before:page}}}}@media(max-width:650px){{.decisions{{grid-template-columns:1fr}}}}</style></head><body>
<header><h1>Authorizer goals — metric review worksheet</h1><p>{data['summary']['goals']} evaluable goals · {data['summary']['schools']} schools · generated {generated}</p>
<p>Preserve each contract's exact wording. Decide the metric and calculation for every goal, including every subpart. The current status is supporting context; blank fields below are meeting decisions, not active mappings.</p></header>
<p class="instructions">Select a school, type meeting notes, then Print / Save as PDF before closing. Notes in this file are not saved to Benchmark and do not change evaluations. Contract headings are excluded from the goal count.</p>
<div class="toolbar"><label>School<select id="school">{''.join(options)}</select></label><button id="print">Print / Save as PDF</button></div>
{''.join(sections)}
<script>document.querySelectorAll('textarea').forEach(t=>t.addEventListener('input',()=>t.nextElementSibling.textContent=t.value));document.getElementById('school').addEventListener('change',function(){{document.querySelectorAll('section[data-school]').forEach(s=>s.hidden=this.value!==''&&s.dataset.school!==this.value)}});document.getElementById('print').addEventListener('click',()=>window.print());</script>
</body></html>'''


def goal_worksheet(session):
    return render_goal_worksheet(goals_response(session, "authorizer"))
