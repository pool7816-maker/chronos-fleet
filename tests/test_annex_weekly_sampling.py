from datetime import date,timedelta
from copy import deepcopy
import pytest
from annex_weekly_sampling import project
from annex_sources import COLUMNS

AT='2026-10-02T12:00:00+09:00'


def raw():
    result={'schemas':{k:list(v) for k,v in COLUMNS.items()},'rows':{k:[] for k in COLUMNS}}
    first=date(2025,9,26)
    for index in range(53):
        observed=(first+timedelta(weeks=index)).isoformat()
        result['rows']['market_indicators'].append([index+1,observed,'INDEED_POSTINGS',100+index])
        result['rows']['indicator_meta'].append([observed,'INDEED_POSTINGS','fred','IHLIDXUS',observed,AT,'real-fixture','ok',None,None])
    return result


def test_exact_53_fridays_give_52_week_yoy_and_no_authority():
    source=raw();before=deepcopy(source);result=project(source,AT)['payload']
    assert result['sampling_state']=='READY' and result['candidate_yoy']==.52
    assert result['freshness_policy']=='UNSET' and result['historical_public_availability_certified'] is False
    assert source==before


@pytest.mark.parametrize('mutation',['missing','future','naive','failed','unknown','ambiguous','not_friday'])
def test_missing_or_untrusted_friday_never_gets_filled(mutation):
    source=raw();values=source['rows']['market_indicators'];metas=source['rows']['indicator_meta']
    index=20
    if mutation=='missing':
        del values[index]
    elif mutation=='future':
        metas[index][5]='2026-10-03T12:00:00+09:00'
    elif mutation=='naive':
        metas[index][5]='2026-10-02 12:00:00'
    elif mutation=='failed':
        metas[index][7]='failed'
    elif mutation=='unknown':
        metas[index][2]='unknown'
    elif mutation=='ambiguous':
        values.append([1000,values[index][1],'INDEED_POSTINGS',200])
    else:
        metas[index][4]=(date.fromisoformat(metas[index][4])-timedelta(days=1)).isoformat()
    result=project(source,AT)['payload']
    assert result['sampling_state']=='INSUFFICIENT' and result['candidate_yoy'] is None
    assert result['missing_or_ambiguous_fridays']


def test_friday_uses_source_calendar_not_utc_or_korea_date():
    source=raw()
    values=source['rows']['market_indicators'];metas=source['rows']['indicator_meta']
    values.append([999,'2026-10-02','INDEED_POSTINGS',153])
    metas.append(['2026-10-02','INDEED_POSTINGS','fred','IHLIDXUS','2026-10-02',
                  '2026-10-02T12:00:00+09:00','real-fixture','ok',None,None])
    # Friday UTC/KST is still Thursday in the source calendar.
    result=project(source,AT)['payload']
    assert result['latest_friday']=='2026-09-25'
    assert result['source_calendar']=='America/Chicago'
    metas[-1][5]='2026-10-03T09:00:00+09:00'
    result=project(source,metas[-1][5])['payload']
    assert result['latest_friday']=='2026-10-02' and result['sampling_state']=='READY'
    assert result['historical_public_availability_certified'] is False


def test_later_known_revision_resolves_only_earlier_same_time_ambiguity():
    source=raw();values=source['rows']['market_indicators'];metas=source['rows']['indicator_meta']
    observed=values[20][1]
    values.append([999,observed,'INDEED_POSTINGS',200])
    assert project(source,AT)['payload']['sampling_state']=='INSUFFICIENT'
    # A distinct materialization carries a later actual known-at timestamp.
    metas[20][5]='2026-10-01T12:00:00+09:00'
    values.append([1000,'2026-10-02','INDEED_POSTINGS',121])
    metas.append(['2026-10-02','INDEED_POSTINGS','fred','IHLIDXUS',observed,AT,'real-fixture','ok',None,None])
    assert project(source,AT)['payload']['sampling_state']=='READY'
