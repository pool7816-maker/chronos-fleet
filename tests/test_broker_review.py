"""Synthetic broker evidence, no files/credentials/network/DB access."""
from copy import deepcopy
import json

import pytest

import broker_meritz_readonly as meritz
import broker_toss_readonly as toss
from broker_review import BrokerReviewError, build_review

AT = "2026-11-06T03:00:00Z"


def fixtures():
    def mcall(path, params):
        if path.endswith('/valuation'):
            rows = {"aset_vltn_amt": "1234"}
        elif path.endswith('/holdings'):
            rows = [{"iscd": "QLD.P", "ovrs_stck_symb_iscd": "QLD", "crcd": "USD",
                "rmnd_clcd": "1", "ovrs_exch_vndr_idno": "0537", "rmnd_dqty": "203.0000000000",
                "seln_able_dqty": "203", "avrg_unpr": "50", "frcr_vltn_amt": "10150", "exrt": "1400"}]
        else:
            rows = [{"crcd": "USD", "frcr_amt": "123.45", "estm_frcr_amt": "234.56", "vltn_exrt": "1400"}]
        return {"data": {"rsp_cd": "5766", "tr_cont": "0", "data": rows, "rsp_msg": "PRIVATE_MESSAGE"},
                "headers": {"authorization": "PRIVATE_TOKEN"}, "http_status": 200, "read_at": AT}
    def tcall(path, params, *, headers=None):
        if path.endswith('/accounts'):
            data = [{"accountSeq": 7, "accountNo": "PRIVATE_ACCOUNT", "accountType": "BROKERAGE"}]
        elif path.endswith('/holdings'):
            data = {"items": [{"symbol": "NVDA", "name": "PRIVATE_COMPANY_NAME", "marketCountry": "US",
                "currency": "USD", "quantity": "1.000194", "lastPrice": "100", "averagePurchasePrice": "90",
                "marketValue": {}, "profitLoss": {}, "dailyProfitLoss": {}, "cost": {}}],
                "totalPurchaseAmount": {}, "marketValue": {}, "profitLoss": {}, "dailyProfitLoss": {}}
        elif path.endswith('/buying-power'):
            data = {"currency": params["currency"], "cashBuyingPower": "12.34"}
        else:
            key = "transactions" if path.endswith('/transactions') else "orders"
            data = {key: [], "nextCursor": None, "hasNext": False}
        return {"data": {"result": data}, "headers": {}, "http_status": 200, "read_at": AT}
    from datetime import date
    ms = meritz.collect_snapshot(mcall)
    ts = toss.collect_snapshot(tcall, account_seq=7, from_date="2026-10-01", to_date="2026-11-20", today=date(2026,11,6))
    ledger = {"positions": [{"ticker": "QLD", "quantity": "190"}, {"ticker": "NVDA", "quantity": "1"}],
              "error_count": 15, "observed_at": AT, "state_token": "PRIVATE_LEDGER_TOKEN"}
    return ms, [ts], ledger


def make_review(*, at=AT):
    return build_review(*fixtures(), observed_at=at)


def test_projection_keeps_exact_quantities_without_raw_metadata_or_mutation():
    inputs = fixtures()
    original = deepcopy(inputs)
    result = build_review(*inputs, observed_at=AT, source_refs={"manifest_sha256": "a" * 64})
    assert inputs == original
    rows = {row['ticker']: row for row in result['comparison']}
    assert rows['QLD']['delta'] == '13.0000000000'
    assert rows['NVDA']['delta'] == '0.000194'
    assert result['ledger_error_count'] == 15 and result['holdings_traversal_complete']
    assert not result['financial_import_allowed'] and not result['db_writes'] and not result['original_startpoint_changed']
    encoded = json.dumps(result)
    for sentinel in ('PRIVATE_ACCOUNT', 'PRIVATE_MESSAGE', 'PRIVATE_TOKEN', 'PRIVATE_COMPANY_NAME', 'PRIVATE_LEDGER_TOKEN', 'account_seq'):
        assert sentinel not in encoded
    assert result['source_sha256'] == ['a' * 64]


def test_cash_kinds_remain_distinct_and_not_settled():
    review = make_review()
    assert {row['kind'] for row in review['cash']} == {
        'RAW_BALANCE_UNCERTIFIED', 'ESTIMATED_BALANCE_UNCERTIFIED', 'BUYING_POWER_UNCERTIFIED'}
    assert all(row['settled_cash_certified'] is False for row in review['cash'])
    assert not review['settled_cash_certified'] and not review['market_scope_certified']
    assert not review['accounts'][0]['market_scope_certified']


def test_duplicate_toss_account_fails_instead_of_double_counting():
    m, t, ledger = fixtures()
    with pytest.raises(BrokerReviewError, match='DUPLICATE_ACCOUNT'):
        build_review(m, t + deepcopy(t), ledger, observed_at=AT)


def test_partial_meritz_cannot_be_promoted_by_a_complete_status_only():
    m, t, ledger = fixtures()
    page = m['resources']['holdings']['raw_pages'][0]['data']
    page.update(rsp_cd='5762', tr_cont='1', tr_cont_key='next')
    result = build_review(m, t, ledger, observed_at=AT)
    assert not result['holdings_traversal_complete']
    assert all(row['state'] == 'INCOMPLETE' for row in result['comparison'])
    assert all(row['broker_quantity'] is None and row['delta'] is None for row in result['comparison'])


def test_duplicate_holdings_fail_and_negative_or_nonfinite_numbers_fail_safely():
    for quantity in ('NaN', '-1', 'Infinity'):
        m, t, ledger = fixtures()
        ledger['positions'][0]['quantity'] = quantity
        with pytest.raises(BrokerReviewError, match='NUMBER'):
            build_review(m, t, ledger, observed_at=AT)
    m, t, ledger = fixtures()
    page = m['resources']['holdings']['raw_pages'][0]['data']['data']
    page.append(deepcopy(page[0]))
    m['resources']['holdings']['row_count'] = 2
    with pytest.raises(BrokerReviewError, match='DUPLICATE_HOLDING'):
        build_review(m, t, ledger, observed_at=AT)


def test_old_and_future_sources_are_distinguished():
    assert make_review(at='2026-11-06T04:00:00Z')['stale_at_review']
    with pytest.raises(BrokerReviewError, match='FUTURE_SOURCE'):
        make_review(at='2026-11-06T02:00:00Z')


def test_non_us_toss_positions_excluded_without_adding_to_usd_comparison():
    m, t, ledger = fixtures()
    holdings = next(r for r in t[0]['raw_responses'] if r['path'].endswith('/holdings'))['data']['result']['items']
    holdings[0].update(currency='KRW', marketCountry='KR')
    result = build_review(m, t, ledger, observed_at=AT)
    assert result['accounts'][1]['excluded_rows'] == 1
    assert all(row['provider'] != 'TOSS' for row in result['positions'])


def test_history_projection_only_contains_safe_counts_and_source_reference_rejects_arbitrary_text():
    m, t, ledger = fixtures()
    result = build_review(m, t, ledger, observed_at=AT, history={
        'scope': {'from_date':'2026-10-01','to_date':'2026-11-06','orders_date_basis':'ORDER_DATE',
                  'transactions_date_basis':'BROKER_TRANSACTION_DATE'},
        'summary': {'status':'PARTIAL','resources':{'orders':{'row_count':3},'details':{'row_count':2}}},
        'raw': {'PRIVATE_SECRET':'PRIVATE_VALUE'}})
    assert result['history'] == {'provided':True,'status':'PARTIAL','row_count':5}
    with pytest.raises(BrokerReviewError, match='SOURCE_REFERENCE') as exc:
        build_review(m, t, ledger, observed_at=AT, source_refs={'path':'PRIVATE_VALUE'})
    assert 'PRIVATE_VALUE' not in str(exc.value)


def test_bad_account_binding_and_unknown_metadata_do_not_leak():
    m, t, ledger = fixtures()
    t[0]['private_scope']['account_seq'] = '123'
    with pytest.raises(BrokerReviewError, match='ACCOUNT_SCOPE'):
        build_review(m, t, ledger, observed_at=AT)
    m, t, ledger = fixtures()
    t[0]['summary']['history_complete'] = None
    with pytest.raises(BrokerReviewError, match='TOSS'):
        build_review(m, t, ledger, observed_at=AT)


def test_query_windows_keep_each_date_basis_and_allow_a_future_end():
    m, t, ledger = fixtures()
    history = {'summary':{'status':'COMPLETE','resources':{}},
        'scope':{'from_date':'2026-10-01','to_date':'2026-11-06','orders_date_basis':'ORDER_DATE',
                 'transactions_date_basis':'BROKER_TRANSACTION_DATE'}}
    result = build_review(m, t, ledger, observed_at=AT, history=history)
    periods = result['query_periods']
    assert len(periods) == 5
    assert periods[0] == {'alias':'M','resource':'orders','from_date':'2026-10-01',
                          'to_date':'2026-11-06','date_basis':'ORDER_DATE'}
    assert periods[1]['date_basis'] == 'BROKER_TRANSACTION_DATE'
    assert periods[2]['date_basis'] == 'KST_SETTLEMENT_DATE'
    assert periods[3]['date_basis'] == periods[4]['date_basis'] == 'KST_ORDERED_AT'
    assert all(row['to_date'] == '2026-11-20' for row in periods[2:])
    assert 'PRIVATE' not in json.dumps(periods)


@pytest.mark.parametrize('key,value', [('from','2026-1-01'),('from','2026-02-30'),
    ('from','2026-11-21'),('to',None),('orders_date_basis','PRIVATE_VALUE')])
def test_malformed_or_reversed_periods_fail_without_echoing_metadata(key, value):
    m, t, ledger = fixtures()
    t[0]['summary']['scope'][key] = value
    with pytest.raises(BrokerReviewError, match='PERIOD') as exc:
        build_review(m, t, ledger, observed_at=AT)
    assert 'PRIVATE_VALUE' not in str(exc.value)


def test_scope_cannot_claim_a_different_window_than_recorded_toss_requests():
    m, t, ledger = fixtures()
    t[0]['summary']['scope']['from'] = '2026-09-01'
    with pytest.raises(BrokerReviewError, match='PERIOD'):
        build_review(m, t, ledger, observed_at=AT)
    m, t, ledger = fixtures()
    with pytest.raises(BrokerReviewError, match='PERIOD'):
        build_review(m, t, ledger, observed_at=AT, history={'summary':{'status':'COMPLETE','resources':{}}})
