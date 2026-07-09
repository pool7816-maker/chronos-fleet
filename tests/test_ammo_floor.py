# ══════════════════════════════════════════════════════════════════════
# tests/test_ammo_floor.py — P29-K4 평시 탄약 하한 캡션 핀
#
# 원칙: 정보성 캡션 전용 — 격발 룰 아님. 딥바이/기어 진행 중 탄약 소진은
# 정상 작동이므로 '평시(MDD 1단계 미발동 + standby)' 밖에서는 무조건 침묵.
# ══════════════════════════════════════════════════════════════════════

from analyzers.exposure import ammo_floor_verdict


def test_peacetime_low_ammo_warns():
    v = ammo_floor_verdict(cash_pct=3.2, qqq_mdd=-0.05, gear_state="standby")
    assert v["warn"] is True
    assert "3.2%" in v["msg"] and "기동력 저하" in v["msg"]


def test_peacetime_enough_ammo_ok():
    v = ammo_floor_verdict(cash_pct=6.5, qqq_mdd=-0.02, gear_state="standby")
    assert v["warn"] is False


def test_wartime_and_gear_silent():
    """전시(MDD ≤ -10%)·기어 사이클 — 탄약 소진 정상 → 무조건 침묵(None)."""
    assert ammo_floor_verdict(0.0, -0.12, "standby") is None      # 딥바이 전개
    assert ammo_floor_verdict(0.0, -0.10, "standby") is None      # 경계 포함
    assert ammo_floor_verdict(0.0, -0.05, "scout_qqq") is None    # 선발대 진행
    assert ammo_floor_verdict(0.0, -0.05, "main_qld") is None     # 본대 진행


def test_negative_cash_margin_note():
    """미수(음수 실탄) — R1 정직 표시 결합."""
    v = ammo_floor_verdict(cash_pct=-1.4, qqq_mdd=-0.03, gear_state="standby")
    assert v["warn"] is True and "미수" in v["msg"]


def test_missing_inputs_fail_open():
    assert ammo_floor_verdict(None, -0.05, "standby") is None
    assert ammo_floor_verdict(5.0, None, "standby") is None
