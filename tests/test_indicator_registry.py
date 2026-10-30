"""Registry compatibility, caller snapshot reads and no candidate promotion."""
from dataclasses import FrozenInstanceError, replace
from datetime import date
import sqlite3

import pytest

import indicator_registry as registry
from indicator_observations import read_effective_observation as read


def test_single_source_projections_and_exact_wage_series():
    import config
    import manual_observations
    assert config.MANUAL_INDICATORS == registry.legacy_manual_config()
    assert manual_observations.INDICATORS == registry.manual_validation_specs()
    assert set(manual_observations.INDICATORS) == set(registry.HISTORICAL_MANUAL_KEYS)
    wage = next(s for s in config.FRED_INDICATORS if s['keyword'] == 'ATLANTA_WAGE')
    assert wage['series'] == 'FRBATLWGT3MMAUMHWGO' and wage['limit'] == 1
    assert registry.get_indicator('Bull-Bear Spread').unit == '%p'
    # Existing API compatibility spelling does not silently change.
    assert manual_observations.INDICATORS['Bull-Bear Spread']['unit'] == '%'
    for alias in ('ATL_WAGE', 'AAII_BULL_BEAR', 'VIXCLS', 'CFNAIMA3'):
        with pytest.raises(KeyError):
            registry.get_indicator(alias)


def test_registry_is_immutable_and_projection_changes_do_not_change_source():
    spec = registry.get_indicator('Bull-Bear Spread')
    with pytest.raises(FrozenInstanceError):
        spec.input_mode = 'AUTO_PRIMARY'
    with pytest.raises(TypeError):
        registry._SPECS['new'] = spec
    copy = registry.manual_validation_specs()
    copy[spec.keyword]['minimum'] = -1
    assert registry.manual_validation_specs()[spec.keyword]['minimum'] == -100
    with pytest.raises(ValueError):
        replace(spec, input_mode='UNKNOWN')


def test_future_retirement_keeps_historical_validation_keys(monkeypatch):
    specs = dict(registry._SPECS)
    specs['Bull-Bear Spread'] = replace(specs['Bull-Bear Spread'], input_mode='AUTO_PRIMARY')
    monkeypatch.setattr(registry, '_SPECS', specs)
    assert 'Bull-Bear Spread' not in registry.editable_manual_specs()
    assert 'Bull-Bear Spread' in registry.manual_validation_specs()


@pytest.fixture
def observations(temp_db):
    con = sqlite3.connect(temp_db.path)
    for k in registry.HISTORICAL_MANUAL_KEYS:
        con.execute('INSERT INTO manual_indicators(date,keyword,value) VALUES(?,?,?)', ('2020-01-01', k, 1.25))
        con.execute('INSERT INTO manual_indicators(date,keyword,value) VALUES(?,?,?)', ('2026-01-21', k, 9.25))
    con.commit()
    con.close()
    con = sqlite3.connect('file:' + str(temp_db.path).replace('\\', '/') + '?mode=ro', uri=True)
    con.execute('PRAGMA query_only=ON')
    con.execute('BEGIN')
    yield con
    con.close()


@pytest.mark.parametrize('keyword', registry.HISTORICAL_MANUAL_KEYS)
def test_same_snapshot_manual_cutoff_no_new_ttl_or_auto_queries(observations, monkeypatch, keyword):
    calls = []
    observations.set_trace_callback(calls.append)
    def forbidden(*a, **k):
        raise AssertionError('Must use caller connection')
    monkeypatch.setattr(sqlite3, 'connect', forbidden)
    before = observations.total_changes
    out = read(observations, keyword, as_of='2026-01-20', purpose='DECISION')
    assert out['usable'] and out['value'] == 1.25
    assert out['recorded_date'] == '2020-01-01' and out['observation_date'] is None
    assert out['publication_at'] is None and out['retrieved_at'] is None and out['evidence_sha256'] is None
    assert out['provenance_state'] == 'NOT_LOADED' and not out['candidate_used']
    assert observations.in_transaction and observations.total_changes == before
    assert len(calls) == 1 and 'manual_indicators' in calls[0] and 'market_indicators' not in calls[0]


def test_candidate_mode_still_reads_manual_and_primary_cannot_fallback(observations, monkeypatch):
    specs = dict(registry._SPECS)
    key = 'Bull-Bear Spread'
    specs[key] = replace(specs[key], input_mode='AUTO_CANDIDATE')
    monkeypatch.setattr(registry, '_SPECS', specs)
    assert read(observations, key, as_of='2026-01-20')['value'] == 1.25
    specs[key] = replace(specs[key], input_mode='AUTO_PRIMARY')
    out = read(observations, key, as_of='2026-01-20')
    assert out['value'] is None and not out['usable'] and out['reason'] == 'AUTO_ROUTE_NOT_ACTIVATED'


def test_missing_date_and_purpose_errors(observations):
    assert read(observations, 'ISM_SERVICES', as_of='2019-01-01')['reason'] == 'MANUAL_MISSING'
    for day in ('2026-1-2', 'bad', None):
        with pytest.raises(ValueError):
            read(observations, 'ISM_SERVICES', as_of=day)
    with pytest.raises(ValueError):
        read(observations, 'ISM_SERVICES', as_of='2026-01-20', purpose='ORDER')


def test_regime_known_key_and_legacy_alias_preserve_date_cutoff(temp_db, monkeypatch):
    from analyzers import regime
    monkeypatch.setattr(regime, 'kst_today', lambda: date(2026, 1, 20))
    with sqlite3.connect(temp_db.path) as con:
        for key in (*registry.HISTORICAL_MANUAL_KEYS, 'AAII_BULL_BEAR'):
            con.execute('INSERT INTO manual_indicators(date,keyword,value) VALUES(?,?,?)', ('2026-01-19', key, 1.25))
            con.execute('INSERT INTO manual_indicators(date,keyword,value) VALUES(?,?,?)', ('2026-01-21', key, 9.25))
    for key in (*registry.HISTORICAL_MANUAL_KEYS, 'AAII_BULL_BEAR'):
        assert regime._get_manual(key) == 1.25
