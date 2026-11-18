"""Settlement replay retains intervening committed days after a later collection."""
from copy import deepcopy
from pathlib import Path

import pytest

import broker_meritz_api_source as source

ACCOUNT = 'a' * 64


@pytest.fixture
def committed(monkeypatch, tmp_path):
    def frame(lo, hi, rows, status='COMPLETE'):
        return [(name, {'status': status}, {'rows': rows}, {'from_day': lo, 'to_day': hi}, 'b' * 64)
                for name in ('meritz.overseas_orders', 'meritz.transactions')]
    frames = {'newest': frame('2026-11-13','2026-11-14',[]),
              'middle': frame('2026-11-11','2026-11-13',['middle']),
              'oldest': frame('2026-11-11','2026-11-11',['obsolete'],'FAILED')}
    previous = {'newest': b'middle', 'middle': b'oldest', 'oldest': None}
    history = {'scope': {'from_date': '2026-11-10', 'to_date': '2026-11-10'},
               'resources': {name: {'rows': ['baseline']} for name in ('orders','details','transactions')}}
    monkeypatch.setattr(source.state, '_root', lambda *a, **k: tmp_path)
    monkeypatch.setattr(source.state, '_read_bound', lambda *a, **k: b'seed')
    requests = [{'scope': {'resource': r,'account_scope_sha256': ACCOUNT}}
                for r in ('meritz.overseas_orders','meritz.transactions')]
    monkeypatch.setattr(source.state, '_load_seed', lambda *a: (None, requests))
    monkeypatch.setattr(source.state, '_read_pointer', lambda *a: b'newest')
    monkeypatch.setattr(source.state, '_parse_pointer', lambda raw, _: {'run_folder': raw.decode(), 'manifest_sha256': 'b'*64})
    monkeypatch.setattr(source.state, '_bundle', lambda folder,*a: (
        {'name':folder.name,'finished_at':'2026-11-15T01:00:00+00:00'},previous[folder.name],{}))
    monkeypatch.setattr(source, '_run_windows', lambda result,*a: iter(frames[result['name']]))
    return history, frames


def test_intervening_committed_days_remain_after_a_newer_empty_day(committed):
    history, _ = committed
    before = deepcopy(history)
    result = source._with_latest_resources(history, ACCOUNT)
    assert history == before
    parts = result['resources']['transactions']
    assert [part['from_day'] for part in parts] == ['2026-11-10','2026-11-11','2026-11-13']
    days = {}
    from datetime import date
    for part in parts:
        for ordinal in range(date.fromisoformat(part['from_day']).toordinal(), date.fromisoformat(part['to_day']).toordinal()+1):
            days[date.fromordinal(ordinal).isoformat()] = part['resource']['rows']
    assert days['2026-11-11'] == days['2026-11-12'] == ['middle']
    assert days['2026-11-13'] == days['2026-11-14'] == []
    assert len(days) == 5  # no apparent gap between trade and settlement windows


def test_unreplaced_failed_intermediate_window_cannot_fall_back_to_old_success(committed):
    history, frames = committed
    for row in frames['middle']:row[1]['status'] = 'PARTIAL'
    with pytest.raises(ValueError, match='LATEST_INCOMPLETE'):
        source._with_latest_resources(history, ACCOUNT)


def test_partitioned_windows_keep_native_parts_and_newest_whole_day_order(committed):
    history, frames = committed
    resource, observed, raw, window, pin = frames['middle'][1]
    frames['middle'][1] = (resource, observed, {'contract':source.PARTITION_CONTRACT,'segments':[
        {'from_day':'2026-11-11','to_day':'2026-11-11','result':{'rows':['first']}},
        {'from_day':'2026-11-12','to_day':'2026-11-13','result':{'rows':['second']}}]},window,pin)
    parts = source._with_latest_resources(history, ACCOUNT)['resources']['transactions']
    assert [part['resource']['rows'] for part in parts] == [['baseline'],['first'],['second'],[]]


def test_pointer_change_during_replay_never_certifies_mixed_sources(committed, monkeypatch):
    history, _ = committed
    values = iter([b'newest', b'different'])
    monkeypatch.setattr(source.state, '_read_pointer', lambda *a: next(values))
    with pytest.raises(ValueError, match='SOURCE_CHANGED'):
        source._with_latest_resources(history, ACCOUNT)


def test_repeated_collections_do_not_hide_the_ninth_intervening_settlement(committed,monkeypatch):
    history,frames=committed
    names=['retry'+str(i) for i in range(10)]+['middle','oldest']
    for name in names[:10]:frames[name]=deepcopy(frames['newest'])
    monkeypatch.setattr(source.state,'_read_pointer',lambda *_:names[0].encode())
    def bundle(folder,*_):
        index=names.index(folder.name)
        prior=names[index+1].encode() if index+1<len(names) else None
        return {'name':folder.name,'finished_at':'2026-11-15T01:00:00+00:00'},prior,{}
    monkeypatch.setattr(source.state,'_bundle',bundle)
    parts=source._with_latest_resources(history,ACCOUNT)['resources']['transactions']
    assert any(part['resource']['rows']==['middle'] for part in parts)
