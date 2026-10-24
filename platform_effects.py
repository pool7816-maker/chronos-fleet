"""Explicit derived-only recovery. Never replays the financial mutation or calls a collector."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import json
import re

import platform_api_core as core
from write_authority import service_writer


@contextmanager
def refresh_lock(principal, source_id):
    from database import require_database_path
    from collect_runtime import _file_lock, _RuntimeBusy
    path = Path(require_database_path()).parent/'.derived-refresh-locks'/(
        core.digest([principal, source_id])+'.lock')
    try:
        with _file_lock(path, wait=False): yield
    except _RuntimeBusy:
        raise core.APIError('REFRESH_IN_PROGRESS', '같은 기록의 계산 갱신이 진행 중입니다. 상태를 먼저 확인하세요.') from None


def _source(con, principal, source_id):
    capability = core._capability(con)
    if not capability['record_receipts_available']:
        raise core.APIError('OPTIONAL_MIGRATION_REQUIRED', '기록 확인서용 선택 이관이 필요합니다.', 503)
    receipt = core._receipt(con, principal, source_id)
    if receipt is None:
        raise core.APIError('RECEIPT_NOT_FOUND', '이 요청의 저장 확인서가 없습니다.', 404)
    if receipt[2].get('contract') == 'chronos.platform.command.v1':
        return 'platform_command_effect', receipt
    if not capability['record_effects_available']:
        raise core.APIError('OPTIONAL_MIGRATION_REQUIRED', '원래 기록은 저장돼 있습니다. 계산 재개에는 선택 이관 14가 필요합니다.', 503)
    return 'platform_record_effect', receipt


def record_effect(con, principal, source_id, status, result):
    attempt = con.execute('SELECT COALESCE(MAX(attempt_no),-1)+1 FROM platform_record_effect '
                          'WHERE principal=? AND request_id=?', (principal, source_id)).fetchone()[0]
    con.execute('INSERT INTO platform_record_effect VALUES(?,?,?,?,?,?,?,?)',
                (principal, source_id, attempt, result['scope'], status, datetime.now(timezone.utc).isoformat(),
                 core.canonical(result), core.digest(result)))


def _append(con, principal, source_id, status, result):
    table, _ = _source(con, principal, source_id)
    if table == 'platform_record_effect':
        return record_effect(con, principal, source_id, status, result)
    import platform_commands as commands
    return commands._effect(con, principal, source_id, status, result)


def latest(con, principal, source_id):
    table, receipt = _source(con, principal, source_id)
    row = con.execute('SELECT attempt_no,scope,status,recorded_at,result_json,result_sha256 FROM '+table+' '
                      'WHERE principal=? AND request_id=? ORDER BY attempt_no DESC LIMIT 1', (principal, source_id)).fetchone()
    if row is None and table == 'platform_record_effect':
        # Historical v12 outcomes were never durable. Do not infer success, insert
        # history during a GET, or migrate a v12 receipt into the command namespace.
        value = ({'status': 'complete', 'scope': 'NONE', 'reason': 'NOT_REQUIRED'} if receipt[0] == 'DECISION' else
                 {'status': 'pending', 'scope': 'PORTFOLIO', 'reason': 'ORIGINAL_REFRESH_NOT_RECORDED'})
        return {'request_id': source_id, 'recorded_at': receipt[2]['recorded_at'], **value,
                'effect_token': core.digest(['UNOBSERVED_V12', receipt, input_token(con)])}
    try:
        value = json.loads(row[4])
        if (core.digest(value) != row[5] or value.get('status') != row[2]
                or row[1] not in {'NONE', 'POLICY', 'PORTFOLIO'} or value.get('scope', 'PORTFOLIO') != row[1]):
            raise ValueError('effect')
        return {'request_id': source_id, 'recorded_at': row[3], **value,
                'effect_token': core.digest([list(row), input_token(con)])}
    except (TypeError, ValueError, KeyError):
        raise core.APIError('RECEIPT_INTEGRITY', '파생 갱신 이력 검증이 필요합니다.', 503) from None


def input_token(con):
    """Personal source inputs, excluding the output tables rewritten by refresh."""
    values = {'ledger': core.record_state(con)}
    for table in ('manual_indicators', 'satellite_asset_metadata'):
        present = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        values[table] = (sorted(con.execute('SELECT * FROM "'+table+'"').fetchall(), key=core.canonical) if present else None)
    return core.digest(values)


def refresh(scope, *, day=None, prices=None):
    from analyzers.mutation_sync import synchronize_policy_dependents, synchronize_portfolio_dependents
    try:
        result = (synchronize_policy_dependents() if scope == 'POLICY' else
                  synchronize_portfolio_dependents(day, **({'executed_prices': prices} if prices is not None else {})))
        complete = result.get('status') == 'complete'
        if scope == 'POLICY':
            scopes = {'POLICY': 'complete' if complete else 'partial'}
        else:
            portfolio_ok = result.get('portfolio', {}).get('status') == 'complete'
            scopes = {'PORTFOLIO': 'complete' if portfolio_ok or complete else 'partial',
                      'POLICY': 'complete' if complete else 'partial'}
        return {'status': 'complete' if complete else 'partial', 'scope': scope, 'scopes': scopes,
                'reason': 'DERIVED_REFRESH_COMPLETE' if complete else 'DERIVED_REFRESH_INCOMPLETE'}
    except Exception:
        return {'status': 'partial', 'scope': scope, 'scopes': {k: 'partial' for k in
                (['POLICY'] if scope == 'POLICY' else ['PORTFOLIO', 'POLICY'])}, 'reason': 'DERIVED_REFRESH_FAILED'}


def _previous(con, principal, retry_id, source_id, request_hash):
    rows = []
    for table in ('platform_command_effect', 'platform_record_effect'):
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            rows.extend(con.execute('SELECT request_id,result_json,result_sha256 FROM '+table+' WHERE principal=? '
                         "AND json_extract(result_json,'$.retry_request_id')=? ORDER BY attempt_no",
                         (principal, retry_id)).fetchall())
    for source, raw, checksum in rows:
        value = json.loads(raw)
        if core.digest(value) != checksum:
            raise core.APIError('RECEIPT_INTEGRITY', '계산 재개 이력을 확인하세요.', 503)
        if core.digest({'source_id': source, **value['retry_request']}) != value.get('retry_request_sha256'):
            raise core.APIError('RECEIPT_INTEGRITY', '계산 재개 요청 근거를 확인하세요.', 503)
        if source != source_id or value.get('retry_request_sha256') != request_hash:
            raise core.APIError('REQUEST_ID_REUSED', '같은 계산 재개 ID의 대상·내용이 다릅니다.')
    return json.loads(rows[-1][1]) if rows else None


def get_retry(principal, source_id, retry_id):
    principal, source_id, retry_id = core._principal(principal), core._request_id(source_id), core._request_id(retry_id)
    with core.readonly_snapshot() as snapshot:
        con = snapshot.connection
        table, _ = _source(con, principal, source_id)
        row = con.execute('SELECT result_json FROM '+table+' WHERE principal=? AND request_id=? '
                          "AND json_extract(result_json,'$.retry_request_id')=? ORDER BY attempt_no DESC LIMIT 1",
                          (principal, source_id, retry_id)).fetchone()
        if row is None: raise core.APIError('RETRY_NOT_FOUND', '계산 요청 근거가 아직 없습니다. 처리 중일 수 있습니다.', 404)
        value = json.loads(row[0])
        result = _previous(con, principal, retry_id, source_id, value.get('retry_request_sha256'))
        return {'request_id': source_id, 'retry_request_id': retry_id, 'replayed': True, 'refresh': result}


@service_writer('API')
def retry(principal, source_id, body, *, writes_enabled=False, new_record_guard=None):
    if writes_enabled is not True:
        raise core.APIError('WRITES_DISABLED', '운영 기록 API는 아직 활성화되지 않았습니다.', 403)
    principal, source_id = core._principal(principal), core._request_id(source_id)
    try:
        core._fields(body, ('retry_request_id', 'expected_state_token', 'expected_effect_token', 'confirmed'))
        retry_id = core._request_id(body['retry_request_id'])
        if (retry_id == source_id or body['confirmed'] is not True
                or any(not isinstance(body[key], str) or not re.fullmatch('[0-9a-f]{64}', body[key])
                       for key in ('expected_state_token', 'expected_effect_token'))):
            raise ValueError('계산 재개 ID·최신 상태·명시 확인이 필요합니다.')
        request_hash = core.digest({'source_id': source_id, **body})
    except (TypeError, ValueError) as exc:
        raise core.APIError('INVALID_COMMAND', str(exc), 422) from None
    from decision_journal import _write_session
    from record_admission import deny_new_record
    guard = new_record_guard or deny_new_record
    # Retry IDs are one namespace across both receipt formats and source records.
    # A separate OS lock prevents simultaneous claims for different sources.
    with refresh_lock(principal, 'retry:'+retry_id), refresh_lock(principal, source_id):
        with _write_session() as con:
            _source(con, principal, source_id)
            previous = _previous(con, principal, retry_id, source_id, request_hash)
            if previous is not None:
                return {'request_id': source_id, 'retry_request_id': retry_id, 'replayed': True, 'refresh': previous}
            current = latest(con, principal, source_id)
            scope = current.get('scope', 'PORTFOLIO')
            if scope == 'NONE' or current['status'] == 'complete':
                raise core.APIError('REFRESH_NOT_REQUIRED', '이 기록에는 남은 계산 갱신이 없습니다.')
            if current['effect_token'] != body['expected_effect_token']:
                raise core.APIError('STALE_EFFECT_STATE', '계산 갱신 상태가 변경됐습니다. 다시 확인하세요.')
            if core.record_state(con)['state_token'] != body['expected_state_token']:
                raise core.APIError('STALE_RECORD_STATE', '원장이 변경됐습니다. 최신 자료를 확인하세요.')
            if not isinstance(guard(con), dict):
                raise core.APIError('BACKUP_NOT_READY', '백업 확인 근거가 필요합니다.', 503)
            claim = {'status': 'pending', 'scope': scope, 'reason': 'EXPLICIT_REFRESH_PENDING',
                     'retry_request_id': retry_id, 'retry_request_sha256': request_hash,
                     'retry_request': body,
                     'source_state_token': body['expected_state_token'], 'personal_inputs_sha256': input_token(con)}
            _append(con, principal, source_id, 'pending', claim)
            if not isinstance(guard(con), dict):
                raise core.APIError('BACKUP_NOT_READY', '마지막 백업 확인 근거가 필요합니다.', 503)
        # Rebuild from CURRENT authoritative ledger/prices. Do not reseed with a
        # historical receipt's trade price, or invoke the original mutation.
        result = refresh(scope)
        try:
            with _write_session() as con:
                current = latest(con, principal, source_id)
                if current.get('retry_request_id') != retry_id or current['status'] != 'pending':
                    raise core.APIError('STALE_EFFECT_STATE', '다른 계산 갱신이 기록됐습니다.')
                if input_token(con) != claim['personal_inputs_sha256']:
                    result = {**result, 'status': 'partial', 'reason': 'SOURCE_CHANGED_DURING_REFRESH',
                              'scopes': {k: 'partial' for k in result['scopes']}}
                final = {**claim, **result}
                if not isinstance(guard(con), dict):
                    raise core.APIError('BACKUP_NOT_READY', '백업 확인 근거가 필요합니다.', 503)
                _append(con, principal, source_id, final['status'], final)
                if not isinstance(guard(con), dict):
                    raise core.APIError('BACKUP_NOT_READY', '마지막 백업 확인 근거가 필요합니다.', 503)
        except Exception:
            # Original fact+receipt are safe; claim remains pending if final
            # bookkeeping/ACK fails. Same retry ID never runs work again.
            final = {**claim, 'reason': 'EFFECT_STATUS_UNAVAILABLE'}
        return {'request_id': source_id, 'retry_request_id': retry_id, 'replayed': False, 'refresh': final}


def automatic_record_refresh(principal, source_id, day, prices):
    """After the fact commits, share the original source lock with explicit recovery."""
    from decision_journal import _write_session
    try:
        with refresh_lock(principal, source_id):
            with core.readonly_snapshot() as snapshot:
                current = latest(snapshot.connection, principal, source_id)
            if current.get('retry_request_id'):
                return current
            result = refresh('PORTFOLIO', day=day, prices=prices)
            with _write_session() as con:
                record_effect(con, principal, source_id, result['status'], result)
            return result
    except Exception:
        return {'status': 'partial', 'scope': 'PORTFOLIO', 'reason': 'EFFECT_STATUS_UNAVAILABLE'}
