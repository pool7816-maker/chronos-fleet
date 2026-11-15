import pytest

from broker_native_costs import economic_price,enrich
from analyzers.position_ledger import build_positions
from analyzers.tax_estimator import build_tax_estimate,load_trades_for_tax
from tests.test_platform_broker_trades import reviewed,envelope,execute
import platform_api_core as core


def test_native_fees_change_fifo_cost_and_net_proceeds_without_fictitious_krw():
    rows=[{'id':1,'date':'2026-11-03','ticker':'TEST','action':'BUY','quantity':2,'price':10,'fees_usd':'1','amount_krw':None},
          {'id':2,'date':'2026-11-06','ticker':'TEST','action':'SELL','quantity':1,'price':14,'fees_usd':'0.25','amount_krw':None}]
    result=build_positions(rows)
    assert result.ok and result.positions['TEST'].remaining_cost_usd==10.5
    assert result.realized_events[0].realized_usd==3.25 and not result.tax_available
    tax=build_tax_estimate(2026,rows)
    assert not tax.tax_available and tax.sale_details[0].realized_usd==3.25
    assert tax.sale_details[0].realized_krw is None
    assert rows[0]['price']==10 and rows[1]['price']==14


@pytest.mark.parametrize('fees',[None,'NaN','Infinity','-1','30'])
def test_invalid_costs_never_become_zero_or_positive_proceeds(fees):
    row={'id':1,'date':'2026-11-03','ticker':'TEST','action':'SELL','quantity':1,'price':10,'fees_usd':fees}
    with pytest.raises(ValueError):economic_price(row)
    assert build_positions([row]).errors[0]['reason']=='invalid_execution_cost'


def test_receipt_bound_cost_is_reused_by_tax_and_position_readers(temp_db,reviewed):
    value=reviewed['bundle'];value['review'].update(fees_usd='1',net_cash_usd='21')
    cash=value['transactions'][0];cash.update(if_fee_excl_amt='21',frcr_tfam_nwrm='79')
    value['review']['cash_row_sha256']=core.digest(cash)
    request=envelope();receipt=execute(request)
    repeated=execute(request)
    assert repeated['replayed'] and repeated['receipt']==receipt['receipt'] and temp_db.count('trades')==2
    with temp_db.conn() as con:
        loaded=load_trades_for_tax(con)
        asset=next(t for t in loaded if t['ticker']=='QQQ')
        assert asset['fees_usd']=='1' and economic_price(asset)==10.5
        assert asset['price']==10 and asset['amount_krw'] is None
        from analyzers.portfolio_state import _get_trades_aggregated
        holdings,errors=_get_trades_aggregated(con)
        assert holdings==[('QQQ',2.0,10.5)] and not errors
        changed=[{**asset,'price':99}]
        with pytest.raises(ValueError,match='LINK_CHANGED'):enrich(con,changed)


def test_legacy_prices_remain_unchanged_without_a_broker_fee_fact(temp_db):
    row={'id':99,'date':'2026-11-03','ticker':'TEST','action':'BUY','quantity':2,'price':10}
    with temp_db.conn() as con:assert enrich(con,[row])==[row]
    assert economic_price(row)==10
