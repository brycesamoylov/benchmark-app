"""Exact aggregate contexts and reviewed component/overall decision rules."""
from types import SimpleNamespace
import hashlib
import pytest

from packages.goals.evidence_links import AuthorizerEvidence, measure


def mapping(**changes):
    return dict(approved=True, school_year='2025-2026', season='Spring',
                population='3+ year district cohort | grades 2-8',
                subjects=['Language Arts','Mathematics'], metric='percent_meeting_contract_rit_target',
                target=50,calculator_version='2026-10-local-v2',complete_goal=True,**changes)


def evidence(rows, config=None):
    goal=dict(id='Synthetic:authorizer:1',title='Synthetic goal',description='Synthetic reviewed contract.')
    linker=object.__new__(AuthorizerEvidence)
    linker.plans={goal['id']:dict(wording_sha256=hashlib.sha256((goal['title']+'\n'+goal['description']).encode()).hexdigest(),
        nwea_metric_mapping=config or mapping())}
    linker.nwea=rows
    return linker.link(SimpleNamespace(name='Synthetic District'),goal)


def row(subject='Language Arts',numerator=10,denominator=20,**changes):
    return dict(district_name='Synthetic District',school_name=None,level='district',
                school_year='2025-2026',season='Spring',subject=subject,
                population='3+ year district cohort | grades 2-8',metric='percent_meeting_contract_rit_target',
                status='available',value=numerator/denominator*100,n=denominator,numerator=numerator,denominator=denominator,
                target_source='charter_contract',notes='Calculator version 2026-10-local-v2.',**changes)


def changed(r,**changes):
    return {**r,**changes}


def test_equality_both_subjects_and_subject_failure():
    assert evidence([row(),row('Mathematics')])['status']=='met'
    result=evidence([row(),row('Mathematics',9)])
    assert result['status']=='not_met'
    assert [r['passed'] for r in result['measures']]==[True,False]


@pytest.mark.parametrize('changes',[
    {'population':'All tested students'}, {'population':'3+ year district cohort'},
    {'population':'3+ year district cohort | grades 9-11'}, {'school_year':'2024-2025'},
    {'season':'Winter'}, {'level':'building','school_name':'Synthetic Building'},
    {'metric':'average_contract_achievement_margin'},
])
def test_never_substitute_wrong_context(changes):
    link=evidence([changed(row(),**changes),row('Mathematics')])
    assert link['status']=='not_evaluated'
    assert link['measures'][0]['passed'] is None
    assert link['measures'][1]['passed'] is True


@pytest.mark.parametrize('status',['suppressed_small_group','no_data'])
def test_missing_and_suppressed_values_do_not_fail(status):
    link=evidence([changed(row(),status=status,value=None,n=None,numerator=None,denominator=None),row('Mathematics')])
    assert link['status']=='not_evaluated'
    assert link['measures'][0]['value'] is None
    assert link['measures'][0]['n'] is None
    assert link['measures'][0]['passed'] is None


def test_known_failed_subject_fails_both_subject_goal_even_if_other_missing():
    link=evidence([row(numerator=9)])
    assert link['status']=='not_met'
    assert link['measures'][1]['passed'] is None


def test_rounded_display_does_not_pass_exact_counts():
    # 49.99975% displays as 50%, but remains below the approved threshold.
    ela=changed(row(numerator=100000,denominator=200001),value=50)
    link=evidence([ela,row('Mathematics')])
    assert link['measures'][0]['value']==50
    assert link['measures'][0]['passed'] is False
    assert link['status']=='not_met'


def test_regeneration_and_count_consistency_are_required():
    for invalid in [changed(row(),notes=None),changed(row(),value=99),changed(row(),denominator=None),
                    changed(row(),target_source=None)]:
        link=evidence([invalid,row('Mathematics')])
        assert link['status']=='not_evaluated'
        assert link['measures'][0]['passed'] is None


def test_nwea_component_is_separate_from_broader_contract_goal():
    config=changed(mapping(),complete_goal=False,remaining_input='State and local evidence pending.')
    link=evidence([row(),row('Mathematics')],config)
    assert link['component_status']=='met'
    assert link['status']=='not_evaluated'
    assert 'Only the NWEA component' in link['reason']
    link=evidence([row(numerator=9),row('Mathematics')],config)
    assert link['component_status']=='not_met'
    assert link['status']=='not_evaluated'  # Another assessment could be an alternative.
    config['failure_proves_goal']=True
    assert evidence([row(numerator=9),row('Mathematics')],config)['status']=='not_met'


def test_median_and_single_subject_contract_thresholds_preserved():
    config=changed(mapping(),metric='falltospring_median_conditional_growth_percentile',population='All tested students | grades 3-8')
    rows=[changed(row(s),metric=config['metric'],population=config['population'],value=50,
                  target_source=None,numerator=None,denominator=None) for s in ['Language Arts','Mathematics']]
    assert evidence(rows,config)['status']=='met'
    config=changed(mapping(),metric='falltospring_percent_meeting_projected_growth',target=90,
                   subjects=['Mathematics'],population='2YC earlier-Fall matched district cohort')
    r=changed(row('Mathematics',18),metric=config['metric'],population=config['population'],target_source=None)
    assert evidence([r],config)['status']=='met'
    assert evidence([changed(r,numerator=17,value=85)],config)['status']=='not_met'


def test_ambiguous_district_duplicates_do_not_select_arbitrary_value():
    duplicate=changed(row(),district_name='SYNTHETIC DISTRICT')
    assert evidence([row(),duplicate,row('Mathematics')])['status']=='not_evaluated'


def test_nwea_2025_norm_goal_never_uses_old_contract_or_percentile_values():
    config=changed(mapping(),metric='percent_meeting_nwea_2025_achievement_norm')
    assert evidence([row(),row('Mathematics')],config)['status']=='not_evaluated'
    rows=[changed(row(s),metric=config['metric'],target_source='nwea_2025_student_norms')
          for s in ['Language Arts','Mathematics']]
    assert evidence(rows,config)['status']=='met'
    rows[0]['target_source']='charter_contract'
    assert evidence(rows,config)['status']=='not_evaluated'
