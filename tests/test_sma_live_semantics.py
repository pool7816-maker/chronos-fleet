import pandas as pd

from analyzers import sma


class _FakeTicker:
    def __init__(self, ticker):
        self.ticker = ticker

    def history(self, period):
        if self.ticker == "QQQ":
            return pd.DataFrame({"Close": [100.0] * 19 + [101.0]})
        return pd.DataFrame({"Close": [26.0, 14.0]})


def test_low_vix_is_supporting_evidence_not_immediate_trigger(monkeypatch):
    monkeypatch.setattr(sma.yf, "Ticker", _FakeTicker)
    result = sma.check_qqq_sma()
    assert result is not None
    assert "격발" not in result["status"]
    assert "1/3" in result["status"]
    assert "VIX 안정 14.0" in result["status"]
