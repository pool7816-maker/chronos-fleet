from datetime import date

from analyzers import regime


def _result(seed: float) -> dict:
    return {
        "date": date.today().isoformat(),
        "priority": int(seed),
        "label": f"label-{seed}",
        "active_rule": f"rule-{seed}",
        "qqq_mdd": seed + 0.01,
        "vix": seed + 0.02,
        "vix_ma5": seed + 0.03,
        "vix_weather": f"weather-{seed}",
        "move": seed + 0.04,
        "hy_spread": seed + 0.05,
        "ig_spread": seed + 0.06,
        "sahm": seed + 0.07,
        "real_rate": seed + 0.08,
        "t10y2y": seed + 0.09,
        "tnx": seed + 0.10,
        "skew": seed + 0.11,
        "pc_equity": seed + 0.12,
        "fear_greed": seed + 0.13,
        "usdkrw_zscore": seed + 0.14,
        "qqq_sma20_status": f"sma20-{seed}",
        "qqq_sma60_status": f"sma60-{seed}",
        "macro_light": f"macro-{seed}",
        "gear_state": f"gear-{seed}",
        "action_items": [{"seed": seed}],
    }


def test_same_day_upsert_replaces_all_raw_inputs_together(temp_db):
    assert regime._save_regime_log(_result(1.0)) is True
    latest = _result(2.0)
    assert regime._save_regime_log(latest) is True

    columns = (
        "priority", "label", "active_rule", "qqq_mdd", "vix", "vix_ma5",
        "vix_weather", "move", "hy_spread", "ig_spread", "sahm",
        "real_rate", "t10y2y", "tnx", "skew", "pc_equity", "fear_greed",
        "usdkrw_zscore", "qqq_sma20_status", "qqq_sma60_status",
        "macro_light", "gear_state",
    )
    with temp_db.conn() as con:
        row = con.execute(
            f"SELECT {','.join(columns)} FROM regime_log WHERE date=?",
            (latest["date"],),
        ).fetchone()

    expected = tuple(latest[column] for column in columns)
    assert row == expected


def test_hysteresis_and_regime_log_roll_back_as_one_authority_bundle(
    temp_db, monkeypatch,
):
    def _fail_regime_write(*_args, **_kwargs):
        raise RuntimeError("injected regime_log failure")

    monkeypatch.setattr(regime, "_save_regime_log", _fail_regime_write)
    result = _result(3.0)

    assert regime._persist_regime_authority(
        result, {"VIX": "ACTIVE", "MOVE": "INACTIVE"}
    ) is False
    with temp_db.conn() as con:
        assert con.execute("SELECT COUNT(*) FROM hysteresis_state").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM regime_log").fetchone()[0] == 0
