# ══════════════════════════════════════════════════════════════════════
# notify.py — P28-M1: 텔레그램 상태 전환 푸시 (Python 판정 → 기존 봇 재사용)
#
# GAS 봇(시트 MDD·급락 경보·메뉴)과 공존 — 발신자만 collect_all(Python 판정).
# **전환 시에만** 발송 (무전환 = 침묵, 스팸 금지). 실패해도 수집 비차단.
#
# secrets.json (G드라이브, gitignore) 에 추가:
#   "TELEGRAM_BOT_TOKEN": "...", "TELEGRAM_CHAT_ID": "..."
# ⚠️ 토큰을 코드/저장소에 절대 기록 금지 (2026-07-05 노출 사고 후 재발급 전제).
# ══════════════════════════════════════════════════════════════════════

import json
import os

from database import database_directory, get_connection

# 감시 대상 regime_log 컬럼 → (라벨, 이모지)
_WATCH_FIELDS = [
    ("light_4tier",     "🚦 신호등",       None),
    ("gear_state",      "⚙️ 기어",         None),
    ("scenario_type",   "🎯 Crisis Type",  None),
    ("cutloss_mode",    "✂️ 컷로스 모드",   None),
    ("priority",        "👑 우선순위",      None),
]
# 0/1 격발 플래그 (0→1 발동, 1→0 해제 둘 다 알림)
_WATCH_FLAGS = [
    ("golden_signal",   "🥇 골든 시그널"),
    ("panic_release",   "🔵 패닉 해소 격발"),
    ("skew_divergence", "⚠️ §4-2 SKEW 다이버전스"),
    ("vix_move_joint",  "🚨 §4-3 VIX+MOVE 동시방어"),
]


def get_telegram_creds() -> tuple[str, str] | None:
    """secrets.json 에서 (token, chat_id) — 없으면 None (기능 비활성)."""
    try:
        p = os.path.join(database_directory(), "secrets.json")
        if not os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as f:
            s = json.load(f)
        tok, cid = s.get("TELEGRAM_BOT_TOKEN"), s.get("TELEGRAM_CHAT_ID")
        return (tok, str(cid)) if tok and cid else None
    except Exception:
        return None


def build_transition_alerts(prev: dict | None, cur: dict) -> list[str]:
    """직전/당일 regime_log dict 비교 → 전환 알림 줄 목록 (순수 함수).

    prev 가 None(첫 기록)이면 알림 없음 — 전환만 알린다.
    """
    if not prev or not cur:
        return []
    out = []
    for col, label, _ in _WATCH_FIELDS:
        a, b = prev.get(col), cur.get(col)
        if a is not None and b is not None and a != b:
            out.append(f"{label}: <b>{a} → {b}</b>")
    for col, label in _WATCH_FLAGS:
        a, b = int(prev.get(col) or 0), int(cur.get(col) or 0)
        if a != b:
            out.append(f"{label}: <b>{'발동 🔥' if b else '해제 ✅'}</b>")
    return out


def send_telegram(text: str, creds: tuple[str, str] | None = None) -> bool:
    """단문 발송 — 실패 시 False (수집 비차단, 토큰 로그 노출 금지)."""
    creds = creds or get_telegram_creds()
    if not creds:
        return False
    token, chat_id = creds
    try:
        import requests
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                  "disable_web_page_preview": True},
            timeout=10)
        return bool(r.ok)
    except Exception as e:
        print(f"  [notify] 텔레그램 발송 실패(무시): {type(e).__name__}")
        return False


def _load_last_two_regime_rows() -> tuple[dict | None, dict | None]:
    cols = (["date", "label"] + [c for c, _, _ in _WATCH_FIELDS]
            + [c for c, _ in _WATCH_FLAGS])
    con = get_connection()
    try:
        rows = con.execute(
            f"SELECT {', '.join(cols)} FROM regime_log "
            f"ORDER BY date DESC LIMIT 2").fetchall()
    finally:
        con.close()
    d = [dict(zip(cols, r)) for r in rows]
    return (d[1] if len(d) > 1 else None), (d[0] if d else None)


def notify_regime_transitions() -> dict:
    """collect_all 말미 호출 — 직전 대비 판정 전환 시에만 1통 발송."""
    creds = get_telegram_creds()
    if not creds:
        print("  [notify] 텔레그램 미설정 (secrets TELEGRAM_* 없음) — 스킵")
        return {"sent": False, "reason": "no_creds"}
    prev, cur = _load_last_two_regime_rows()
    alerts = build_transition_alerts(prev, cur)
    if not alerts:
        return {"sent": False, "reason": "no_transition"}
    msg = ("🐺 <b>[크로노스 판정 전환 보고]</b>\n"
           f"📅 {cur.get('date')} — {cur.get('label', '')}\n"
           "━━━━━━━━━━━━━━━\n" + "\n".join("• " + a for a in alerts)
           + "\n\n대시보드에서 지시서를 확인하세요.")
    ok = send_telegram(msg, creds)
    print(f"  [notify] 전환 {len(alerts)}건 → 텔레그램 {'✅' if ok else '❌'}")
    return {"sent": ok, "alerts": len(alerts)}
