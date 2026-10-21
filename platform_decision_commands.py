"""Read-only decision management and transaction-joining journal commands."""
import re

import decision_journal as journal
import platform_api_core as core

COMMANDS = frozenset({'DECISION_TRADE_LINK', 'DECISION_REVIEW_RECORD'})


def event_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'de_[0-9a-f]{32}', value):
        raise ValueError('검토할 판단을 선택하세요.')
    return value


def detail(con, key):
    event_id(key)
    try:
        journal._require(con)
        if not con.execute('SELECT 1 FROM decision_event WHERE event_id=?', (key,)).fetchone():
            raise core.APIError('TARGET_NOT_FOUND', '선택한 판단을 찾을 수 없습니다.', 404)
        return journal.read_event(con, key)
    except journal.JournalUnavailable as exc:
        raise core.APIError('JOURNAL_UNAVAILABLE', str(exc), 503) from exc


def _review(value):
    if value is None:
        return None
    links = value['trade_links_at_review']
    return {k: v for k, v in value.items() if k != 'trade_links_at_review'} | {
        'reviewed_link_count': len(links), 'reviewed_links_sha256': journal.digest(links)}


def audit_state(event, command, trade_id=None):
    """Bind complete immutable history by hash without duplicating it into bounded v13 audit rows."""
    links, reviews = event['trade_link_history'], event['review_history']
    state = {'event_id': event['event_id'], 'event_sha256': event['sha256'],
             'link_history_count': len(links), 'link_history_sha256': journal.digest(links),
             'review_history_count': len(reviews), 'review_history_sha256': journal.digest(reviews),
             'active_link_count': len(event['active_trade_links']), 'active_links_sha256': journal.digest(event['active_trade_links'])}
    if command == 'DECISION_TRADE_LINK':
        state['link_change'] = next((x for x in reversed(links) if x['trade_id'] == trade_id), None)
    else:
        state['latest_review'] = _review(event['latest_review'])
    return state


def _optional_id(value):
    if value is not None and (type(value) is not int or value <= 0):
        raise ValueError('원래 기록의 선택 상태를 다시 확인하세요.')


def prepare(con, command, target, body):
    if target.get('kind') != 'DECISION_EVENT' or command not in COMMANDS:
        raise ValueError('검토할 판단과 처리 종류를 선택하세요.')
    event = detail(con, target['event_id'])
    if command == 'DECISION_TRADE_LINK':
        core._fields(body, ('event_id', 'trade_id', 'operation', 'expected_link_id'), ('expected_trade_sha256', 'memo'))
        if type(body['trade_id']) is not int or body['trade_id'] <= 0:
            raise ValueError('실제 자산 거래를 선택하세요.')
        _optional_id(body['expected_link_id'])
        if body['operation'] == 'LINK' and (not isinstance(body.get('expected_trade_sha256'), str)
                or not re.fullmatch('[0-9a-f]{64}', body['expected_trade_sha256'])):
            raise ValueError('조회한 거래의 확인 hash가 필요합니다.')
        if body['operation'] == 'UNLINK' and body.get('expected_trade_sha256') is not None:
            raise ValueError('연결 해제에는 기존 연결의 snapshot을 사용합니다.')
        fn = journal.prepare_trade_link
    else:
        core._fields(body, ('event_id', 'review_date', 'expected_review_id', 'expected_links_sha256'),
            ('process_grade', 'outcome_grade', 'process_note', 'outcome_note', 'metric', 'metric_value',
             'measurement_start', 'measurement_end', 'source_ref'))
        _optional_id(body['expected_review_id'])
        if not isinstance(body['expected_links_sha256'], str) or not re.fullmatch('[0-9a-f]{64}', body['expected_links_sha256']):
            raise ValueError('평가 대상 연결의 확인 hash가 필요합니다.')
        fn = journal.prepare_review
    if body['event_id'] != target['event_id']:
        raise ValueError('판단 대상이 서로 다릅니다.')
    try:
        payload = fn(con, **body)
    except journal.StaleSelection as exc:
        raise core.APIError('STALE_TARGET', str(exc)) from exc
    except journal.JournalUnavailable as exc:
        raise core.APIError('JOURNAL_UNAVAILABLE', str(exc), 503) from exc
    before = audit_state(event, command, body.get('trade_id'))
    after = {**before, **({'link_change': payload} if command == 'DECISION_TRADE_LINK' else {'latest_review': _review(payload)})}
    return {'scope': 'NONE', 'day': None, 'prices': None, 'before': before, 'after': after, 'body': body,
            'reason': body.get('memo', '') if command == 'DECISION_TRADE_LINK' else body.get('process_note', '')}


def apply(con, command, target, plan):
    try:
        if command == 'DECISION_TRADE_LINK':
            key = journal.change_trade_link_in_transaction(con, **plan['body'])
            table, column = 'decision_trade_link', 'link_id'
        else:
            key = journal.record_review_in_transaction(con, **plan['body'])
            table, column = 'decision_review', 'review_id'
        state = detail(con, target['event_id'])
        sha = con.execute(f'SELECT sha256 FROM {table} WHERE id=?', (key,)).fetchone()[0]
        return {'event_id': target['event_id'], column: key, 'journal_sha256': sha, 'execution_authority': False}, audit_state(state, command, plan['body'].get('trade_id'))
    except journal.StaleSelection as exc:
        raise core.APIError('STALE_TARGET', str(exc)) from exc
    except journal.JournalUnavailable as exc:
        raise core.APIError('JOURNAL_UNAVAILABLE', str(exc), 503) from exc


def _paging(query, *, trades=False):
    core._fields(query, ('event_id',) if trades else (), ('ticker', 'start', 'end', 'offset'))
    offset = query.get('offset', '0')
    if not isinstance(offset, str) or not offset.isdecimal() or int(offset) > 200000:
        raise ValueError('조회 페이지를 확인하세요.')
    from database import validate_kst_iso_date
    clauses, args = [], []
    for key, sign in [('start', '>='), ('end', '<=')]:
        if query.get(key):
            clauses.append(('date' if trades else 'decision_date') + sign + '?')
            args.append(validate_kst_iso_date(query[key], field_name='decision query date'))
    if query.get('start') and query.get('end') and query['start'] > query['end']:
        raise ValueError('조회 기간을 확인하세요.')
    if query.get('ticker'):
        tk = query['ticker']
        if not isinstance(tk, str) or not re.fullmatch('[A-Z][A-Z0-9.-]{0,11}', tk):
            raise ValueError('티커를 확인하세요.')
        clauses.append('ticker=?'); args.append(tk)
    return clauses, args, int(offset)


def list_records(query, *, trades=False):
    try:
        clauses, args, offset = _paging(query, trades=trades)
        with core.readonly_snapshot() as scope:
            con = scope.connection
            core._capability(con)
            journal._require(con)
            if trades:
                detail(con, query['event_id'])
                clauses.extend(["UPPER(ticker)<>'CASH'", "(leg_type='ASSET' OR leg_type IS NULL OR leg_type='')", "action IN ('BUY','SELL')"])
            where = ' WHERE ' + ' AND '.join(clauses) if clauses else ''
            table, order, columns = ('trades', 'date DESC,id DESC', journal.TRADE_COLUMNS) if trades else ('decision_event', 'recorded_at DESC,event_id DESC', '*')
            count = con.execute(f'SELECT COUNT(*) FROM {table}' + where, args).fetchone()[0]
            rows = journal._rows(con, f'SELECT {columns} FROM {table}' + where + f' ORDER BY {order} LIMIT 50 OFFSET ?', (*args, offset))
            items = [{**r, 'sha256': journal.digest(r)} for r in rows] if trades else [
                {k: v for k, v in journal._decode(r).items() if k in {'event_id','decision_date','recorded_at','ticker','intention','timing','thesis','sha256'}} for r in rows]
            return {'items': items, 'matched_count': count, 'offset': offset, 'limit': 50,
                    'next_offset': offset+50 if count > offset+50 else None, 'record_state': core.record_state(con)}
    except (ValueError, TypeError, OverflowError) as exc:
        raise core.APIError('INVALID_QUERY', str(exc), 422) from exc
    except journal.JournalUnavailable as exc:
        raise core.APIError('JOURNAL_UNAVAILABLE', str(exc), 503) from exc
