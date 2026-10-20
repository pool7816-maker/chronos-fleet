"""Disposable SQLite: fixed funding, stale basis, atomic notes and receipts."""
import copy
import json
from pathlib import Path
import sqlite3
import uuid

import pytest
import database
import platform_ammo_commands as ammo
import platform_api_core as core
import platform_commands as commands
import platform_portfolio_commands as manage
from analyzers.deep_buy_ammo import snapshot_hash
from tests.test_platform_api import OWNER, ORIGIN, asgi, envelope, token, write_headers
from platform_api import AccessPolicy, create_app
from tests.test_platform_portfolio_commands import request, metadata


@pytest.fixture(autouse=True)
def refresh(monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, 'synchronize_policy_dependents', lambda *a, **k: {'status': 'complete'})
    monkeypatch.setattr(sync, 'synchronize_portfolio_dependents', lambda *a, **k: {'status': 'complete'})


@pytest.fixture
def funded(temp_db):
    day = database.kst_today().isoformat()
    database.save_strategy_cash_reconciliation(day, cash_usd=100, cash_krw=0, settled_cash_available_usd=80)
    rows = [dict(ticker=t, shares=q, current_price=100., market_value_usd=q*100., weight_pct=w)
            for t, q, w in [('QLD', 9, 75), ('SGOV', 3, 25)]]
    database.publish_portfolio_snapshot(day, rows, [{'ticker': r['ticker'], 'weight_pct': r['weight_pct']} for r in rows],
        source_revision=database.get_trade_revision(), price_asof=day)
    return temp_db


def save(value, guard=lambda _: {'test': True}):
    return commands.execute(OWNER, value, writes_enabled=True, new_record_guard=guard)


def opening():
    read = ammo.read_ammo({})
    assert read['candidate'] is not None, read
    return request('AMMO_CYCLE_OPEN', {'kind': 'NEW'}, dict(snapshot=read['candidate'],
        expected_portfolio_revision=read['candidate']['portfolio_revision'],
        expected_cycle_head_sha256=read['cycle_head_sha256'], approved=True))


def note(executed=False):
    return dict(date=database.kst_today().isoformat(), suggested_action='계획한 매수 검토', executed=executed, reason='확인 원문', memo='개인 기록')


def example(code):
    if code == 'ACTION_NOTE_RECORD':
        return request(code, {'kind': 'NEW'}, note())
    if code == 'AMMO_CYCLE_OPEN':
        return opening()
    save(opening())
    target = ammo.read_ammo({})['target']
    return request(code, target, dict(amount_usd=50, approved=True) if code.endswith('SUPPLEMENT') else dict(reason='CYCLE_COMPLETED'))


@pytest.mark.parametrize('code', sorted(ammo.COMMANDS))
def test_preview_atomic_receipt_and_exact_replay(funded, code):
    value = example(code)
    before = Path(funded.path).read_bytes()
    view = manage.preview({k: v for k, v in value.items() if k not in {'contract_version', 'request_id', 'confirmed'}})
    assert Path(funded.path).read_bytes() == before
    assert view['request']['body'] == value['body']
    result = save(value)
    assert result['refresh']['status'] == 'complete'
    assert core.get_receipt(OWNER, value['request_id']) == result['receipt']
    after = Path(funded.path).read_bytes()
    assert save(value, lambda _: pytest.fail('replay guard'))['replayed']
    assert Path(funded.path).read_bytes() == after
    with database.db_session() as con:
        assert commands.find(con, OWNER, value['request_id'])
    assert commands.get_effect(OWNER, value['request_id'])['scope'] == ('NONE' if code == 'ACTION_NOTE_RECORD' else 'POLICY')


@pytest.mark.parametrize('code', sorted(ammo.COMMANDS))
@pytest.mark.parametrize('failure', ['guard', 'receipt'])
def test_expired_admission_or_receipt_failure_rolls_everything_back(funded, code, failure):
    value = example(code)
    if failure == 'receipt':
        with database.db_session(write=True) as con:
            con.execute("CREATE TRIGGER fail_receipt BEFORE INSERT ON platform_command_receipt BEGIN SELECT RAISE(ABORT,'fixture'); END")
    before = Path(funded.path).read_bytes()
    calls = []
    def guard(con):
        calls.append(1)
        if failure == 'guard' and len(calls) == 2:
            raise core.APIError('BACKUP_NOT_READY', 'expired', 503)
        return {'test': True}
    with pytest.raises((core.APIError, sqlite3.IntegrityError)):
        save(value, guard)
    assert Path(funded.path).read_bytes() == before


def test_one_fixed_denominator_not_double_cash_and_later_supplement(funded):
    value = opening()
    snap = value['body']['snapshot']
    assert snap['cash_equiv_usd'] == snap['initial_ammo_usd'] == 400
    assert snap['settled_cash_added_separately'] is False
    # Browser JSON represents whole-number USD without .0; accept same financial snapshot.
    for key in ('cash_equiv_usd', 'initial_ammo_usd', 'defensive_sale_net_usd'):
        snap[key] = int(snap[key])
    save(value)
    current = ammo.read_ammo({})
    original = current['value']['cycle']
    cash_rows = funded.count('trades')
    save(request('AMMO_CYCLE_SUPPLEMENT', current['target'], dict(amount_usd=50, approved=True)))
    after = ammo.read_ammo({})['value']
    assert after['cycle']['initial_ammo_usd'] == 400
    assert after['cycle']['snapshot_hash'] == original['snapshot_hash']
    assert after['events'][0]['amount_usd'] == 50 and funded.count('trades') == cash_rows
    value['request_id'] = str(uuid.uuid4())
    with pytest.raises(core.APIError):
        save(value)


@pytest.mark.parametrize('field,value', [('initial_ammo_usd', 999.), ('cash_equiv_usd', 401.), ('portfolio_revision', 999),
                                       ('settled_cash_added_separately', True), ('tranche_fractions', {'SCOUT': 1.})])
def test_client_cannot_invent_current_cash_or_denominator(funded, field, value):
    req = opening()
    snap = req['body']['snapshot']
    snap[field] = value
    snap['snapshot_hash'] = snapshot_hash(snap)
    with pytest.raises(core.APIError):
        save(req)
    assert funded.count('deep_buy_ammo_cycle') == 0


@pytest.mark.parametrize('source', ['cash', 'portfolio'])
def test_same_revision_evidence_change_rejects_stale_open(funded, source):
    value = opening()
    revision = database.get_trade_revision()
    with database.db_session(write=True) as con:
        if source == 'cash':
            con.execute("UPDATE manual_indicators SET memo='다른 확인 근거' WHERE keyword='BROKER_CASH_USD'")
        else:
            con.execute("UPDATE portfolio_snapshot_meta SET price_asof=date(date,'-1 day')")
    assert database.get_trade_revision() == revision
    with pytest.raises(core.APIError) as error:
        save(value)
    assert error.value.code == ('STALE_RECORD_STATE' if source == 'cash' else 'STALE_TARGET')


def test_closed_cycle_head_blocks_aba_and_old_target_hash(funded):
    old = opening()
    save(opening())
    cur = ammo.read_ammo({})
    stale_close = request('AMMO_CYCLE_CLOSE', cur['target'], {'reason': 'CYCLE_COMPLETED'})
    save(request('AMMO_CYCLE_SUPPLEMENT', cur['target'], {'amount_usd': 10, 'approved': True}))
    with pytest.raises(core.APIError, match='변경'):
        save(stale_close)
    save(request('AMMO_CYCLE_CLOSE', cur['target'], {'reason': 'CYCLE_COMPLETED'}))
    assert token() == old['expected_state_token']
    with pytest.raises(core.APIError) as error:
        save(old)
    assert error.value.code == 'STALE_TARGET'


def test_missing_authority_is_explained_without_writing(temp_db):
    before = Path(temp_db.path).read_bytes()
    read = ammo.read_ammo({})
    assert read['candidate'] is None and read['candidate_error']['code'] == 'AMMO_BASIS_NOT_READY'
    assert Path(temp_db.path).read_bytes() == before


def test_plan_reference_is_explicit_user_reference_not_recomputed_authentication(funded):
    with pytest.raises(core.APIError):
        ammo.read_ammo({'defensive_sale_net_usd': '20'})
    read = ammo.read_ammo({'defensive_sale_net_usd': '20', 'source_plan_id': 'user-plan', 'source_plan_hash': 'a'*64})
    assert read['candidate']['initial_ammo_usd'] == 420
    assert read['candidate']['evidence']['source_plan_reference_status'] == 'USER_APPROVED_REFERENCE_NOT_RECOMPUTED'


def test_invalid_active_snapshot_can_close_but_not_receive_supplement(funded):
    save(opening())
    with database.db_session(write=True) as con:
        con.execute("UPDATE deep_buy_ammo_cycle SET initial_ammo_usd=999")
    read = ammo.read_ammo({})
    assert not read['active_snapshot_valid']
    with pytest.raises(core.APIError):
        save(request('AMMO_CYCLE_SUPPLEMENT', read['target'], {'amount_usd': 10, 'approved': True}))
    save(request('AMMO_CYCLE_CLOSE', read['target'], {'reason': 'POLICY_RESET'}))
    assert ammo.read_ammo({})['value']['cycle'] is None


@pytest.mark.parametrize('executed', [False, True])
def test_action_note_is_narrative_without_financial_refresh(temp_db, monkeypatch, executed):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, 'synchronize_policy_dependents', lambda: pytest.fail('narrative refresh'))
    monkeypatch.setattr(sync, 'synchronize_portfolio_dependents', lambda *a: pytest.fail('narrative refresh'))
    before = token()
    result = save(request('ACTION_NOTE_RECORD', {'kind': 'NEW'}, note(executed)))
    assert token() == before and temp_db.count('trades') == 0
    assert result['receipt']['facts']['executed'] is executed
    assert result['receipt']['facts']['execution_authority'] is False
    assert result['receipt']['facts']['broker_fill_verified'] is False
    assert result['receipt']['facts']['record_source'] == 'USER_NOTE'
    assert result['receipt']['derived_state_at_commit'] == 'NOT_REQUIRED'
    with database.db_session() as con:
        assert con.execute('SELECT status FROM platform_command_effect').fetchall() == [('complete',)]


@pytest.mark.parametrize('cutoff', [False, True])
@pytest.mark.parametrize('attached', [False, True])
def test_new_narrative_cannot_set_gear_or_hide_legacy_execution(temp_db, monkeypatch, cutoff, attached):
    from datetime import timedelta
    from analyzers import regime
    today = database.kst_today()
    monkeypatch.setattr(regime, '_gear_cycle_window', lambda: (today.isoformat(), (today-timedelta(days=3)).isoformat() if cutoff else None))
    monkeypatch.setattr(regime, '_calc_qqq_mdd', lambda **_: -13.)
    value = {**note(True), 'suggested_action': 'BUY QQQM', 'memo': '본대 2차 main_qld scout'}
    # More than the legacy reader's LIMIT: excluded notes must not crowd out real old records.
    for _ in range(12):
        if attached:
            core.record(OWNER, envelope(body={**envelope()['body'], 'action_note': value}), writes_enabled=True)
        else:
            save(request('ACTION_NOTE_RECORD', {'kind': 'NEW'}, value))
    assert regime._get_gear_state(allow_network_fallback=False) == 'standby'
    assert database.save_action_log((today-timedelta(days=1)).isoformat(), 'BUY QQQ', 1, memo='선발대')
    assert regime._get_gear_state(allow_network_fallback=False) == 'scout_qqq'


@pytest.mark.parametrize('satellite', [False, True])
@pytest.mark.parametrize('failure', ['note', 'receipt'])
def test_attached_action_note_failure_rolls_trade_group_and_receipt_back(temp_db, satellite, failure):
    body = {**envelope()['body'], 'action_note': note(True)}
    value = (request('SATELLITE_TRADE_RECORD', {'kind': 'NEW'}, dict(
        trade={**body, 'ticker': 'NVDA', 'trade_type': 'SATELLITE', 'new_deposit': False}, metadata=metadata(),
        expected_metadata_sha256=manage.read_target({'kind': 'TICKER', 'ticker': 'NVDA'})['target_sha256']))
        if satellite else envelope(body=body))
    with database.db_session(write=True) as con:
        table = 'action_log' if failure == 'note' else 'platform_command_receipt' if satellite else 'platform_record_receipt'
        con.execute(f"CREATE TRIGGER fail_note BEFORE INSERT ON {table} BEGIN SELECT RAISE(ABORT,'fixture'); END")
    before = Path(temp_db.path).read_bytes()
    with pytest.raises(sqlite3.IntegrityError):
        save(value) if satellite else core.record(OWNER, value, writes_enabled=True)
    assert Path(temp_db.path).read_bytes() == before
    with database.db_session(write=True) as con:
        con.execute('DROP TRIGGER fail_note')
    result = save(value) if satellite else core.record(OWNER, value, writes_enabled=True)
    assert result['receipt']['facts']['action_note']['executed'] is True
    assert temp_db.count('action_log') == 1


@pytest.mark.parametrize('change', [{'approved': False}, {'approved': 'true'}, {'amount_usd': 0}, {'amount_usd': -1},
                                   {'amount_usd': True}, {'source_plan_id': 'unpaired'}, {'source_plan_id': 'x', 'source_plan_hash': 'wrong'},
                                   {'event_type': 'TRANCHE_RECORDED'}])
def test_supplement_rejects_implicit_approval_bad_funding_and_execution_events(funded, change):
    save(opening())
    current = ammo.read_ammo({})
    value = request('AMMO_CYCLE_SUPPLEMENT', current['target'], {'amount_usd': 10, 'approved': True, **change})
    with pytest.raises(core.APIError):
        save(value)
    assert funded.count('deep_buy_ammo_event') == 0


def test_policy_refresh_failure_does_not_duplicate_saved_funding(funded, monkeypatch):
    import analyzers.mutation_sync as sync
    monkeypatch.setattr(sync, 'synchronize_policy_dependents', lambda: (_ for _ in ()).throw(RuntimeError('fixture')))
    value = opening()
    result = save(value)
    assert result['receipt']['saved'] and result['refresh']['status'] == 'partial'
    assert commands.get_effect(OWNER, value['request_id'])['status'] == 'partial'
    assert save(value)['replayed'] and funded.count('deep_buy_ammo_cycle') == 1


@pytest.mark.parametrize('change', [{'executed': False}, {'date': '2026-01-01'}])
def test_attached_note_requires_real_execution_and_same_trade_day(temp_db, change):
    value = envelope()
    value['body']['action_note'] = {**note(True), **change}
    with pytest.raises(core.APIError):
        core.record(OWNER, value, writes_enabled=True)
    assert temp_db.count('trades') == temp_db.count('action_log') == 0


@pytest.mark.parametrize('body', [dict(executed='false'), dict(executed=0), dict(suggested_action=''), dict(date='2030-01-01')])
def test_invalid_action_notes_leave_no_receipt(temp_db, body):
    with pytest.raises(core.APIError):
        save(request('ACTION_NOTE_RECORD', {'kind': 'NEW'}, {**note(), **body}))
    assert temp_db.count('action_log') == temp_db.count('platform_command_receipt') == 0


def test_ammo_route_is_authenticated_and_preview_can_run_when_writes_off(funded):
    app = create_app(AccessPolicy(OWNER, ORIGIN), writes_enabled=False)
    status, _, _ = asgi(app, '/api/v1/manage/ammo', headers=[])
    assert status == 401
    status, _, raw = asgi(app, '/api/v1/manage/ammo', headers=write_headers())
    assert status == 200 and json.loads(raw)['candidate']['initial_ammo_usd'] == 400
    value = opening()
    preview = {k: v for k, v in value.items() if k not in {'contract_version', 'request_id', 'confirmed'}}
    before = Path(funded.path).read_bytes()
    assert asgi(app, '/api/v1/command-preview', method='POST', headers=write_headers(), body=json.dumps(preview).encode())[0] == 200
    assert Path(funded.path).read_bytes() == before
    assert asgi(app, '/api/v1/commands', method='POST', headers=write_headers(), body=json.dumps(value).encode())[0] == 403
