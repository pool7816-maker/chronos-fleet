"""Read proven native USD execution costs without changing reported fill prices."""
from decimal import Decimal, InvalidOperation
import math


def economic_price(trade):
    """FIFO unit cost/proceeds, including explicitly linked USD execution costs."""
    try:
        price = Decimal(str(trade['price']))
        if not price.is_finite() or price <= 0:
            raise ValueError()
        if 'fees_usd' not in trade:
            return float(price)  # preserve the existing manually recorded price contract
        quantity = Decimal(str(trade['quantity']))
        fees = Decimal(str(trade['fees_usd']))
        if (not quantity.is_finite() or quantity <= 0 or not fees.is_finite() or fees < 0
                or trade['action'] not in {'BUY', 'SELL'}):
            raise ValueError()
        gross=Decimal(str(trade['gross_usd'])) if 'gross_usd' in trade else quantity*price
        if not gross.is_finite() or gross<=0 or abs(gross-quantity*price)>Decimal('0.01'):
            raise ValueError()
        total = gross + (fees if trade['action'] == 'BUY' else -fees)
        result = float(total / quantity)
        if total <= 0 or not math.isfinite(result) or result <= 0:
            raise ValueError()
        return result
    except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError, ZeroDivisionError):
        raise ValueError('BROKER_NATIVE_COST_INVALID') from None


def require_settled_costs(source):
    """Keep native gross, costs and actually settled net cash consistent."""
    try:
        gross,fees,net=(Decimal(str(source[key])) for key in ('gross_usd','fees_usd','net_cash_usd'))
        if (source['currency']!='USD' or not all(v.is_finite() for v in (gross,fees,net))
                or gross<=0 or fees<0 or net<=0 or source['action'] not in {'BUY','SELL'}
                or net != gross+(fees if source['action']=='BUY' else -fees)):
            raise ValueError()
        economic_price(source)
    except (KeyError,TypeError,ValueError,InvalidOperation):
        raise ValueError('BROKER_NATIVE_NET_AMOUNT_MISMATCH') from None


def enrich(con, trades):
    """Add costs from receipt-verified active links while the caller holds its snapshot."""
    result = [dict(row) for row in trades]
    names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    wanted = {row.get('id', row.get('trade_id')): row for row in result}
    from broker_trade_read import head,model
    for provider in ('meritz','toss'):
        _,versions,link,_,_,_=model(provider)
        if not {versions,link}<=names:
            if {versions,link}&names:raise ValueError('BROKER_NATIVE_COST_SCHEMA')
            continue
        links=con.execute(f"SELECT trade_id,account_uuid,event_key FROM {link} WHERE leg_type='ASSET'").fetchall()
        for ident, account, event in links:
            if ident not in wanted:
                continue
            facts = head(con, account, event,provider=provider)
            source = facts['source']
            require_settled_costs(source)
            row = wanted[ident]
            if (row.get('ticker'), row.get('action'), float(row.get('quantity')), float(row.get('price'))) != (
                    source['ticker'], source['action'], float(source['quantity']), float(source['price'])):
                raise ValueError('BROKER_NATIVE_COST_LINK_CHANGED')
            row.update(fees_usd=source['fees_usd'],gross_usd=source['gross_usd'],broker_provider=provider,broker_account_uuid=account)
            economic_price(row)
    return result
