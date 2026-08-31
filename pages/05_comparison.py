# ══════════════════════════════════════════════════════════════════════
# pages/05_comparison.py  v4.31 
#
# 크로노스 함대 — 포트폴리오 그룹별 현황판 + BM 비교
# ══════════════════════════════════════════════════════════════════════

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from database import (
    get_connection, kst_today, load_latest_strategy_policy_snapshot,
    reconcile_cash_ledger_balance, satellite_theme_map,
)
from config import PORTFOLIO_TICKERS, BENCHMARKS
from analyzers.adaptive_engine import satellite_envelope
from analyzers.cash_accounting import build_live_cash_accounting_view
from analyzers.mutation_sync import synchronize_portfolio_dependents

st.title("📊 포트폴리오 현황판")

if "_comparison_cash_toast" in st.session_state:
    st.toast(st.session_state.pop("_comparison_cash_toast"), icon="✅")
if "_comparison_cash_sync_warning" in st.session_state:
    st.warning(st.session_state.pop("_comparison_cash_sync_warning"))

try:
    _accounting_view = build_live_cash_accounting_view()
    _policy_weights = (
        (_accounting_view.get("accounting") or {}).get("weights_pct") or {})
    _policy_state = str(
        (load_latest_strategy_policy_snapshot() or {}).get("market_state") or "Green")
    _satellite_envelope = satellite_envelope(
        _policy_weights, market_state=_policy_state,
        theme_by_ticker=satellite_theme_map())
except Exception:
    _satellite_envelope = None

# ──────────────────────────────────────────────
# 그룹 정의 (보관된 legacy_v5 역사 비교 기준)
# ──────────────────────────────────────────────

PORTFOLIO_GROUPS = [
    {"label": "🚀 성장엔진",    "tickers": ["QLD"],               "band": (15, 40)},
    {"label": "📦 리턴스태킹",  "tickers": ["RSSB"],              "band": (16, 25)},
    {"label": "🛡️ 방어탄약",    "tickers": ["EDV"],               "band": (7,  14)},
    {"label": "🔄 대체추세캐리","tickers": ["CTA","KMLM","RSSY"], "band": (7,  14)},
    {"label": "🌋 스태그방어",  "tickers": ["GDE"],               "band": (7,  14)},
    {"label": "💎 팩터",        "tickers": ["AVUV", "QUAL"],      "band": (7,  14)},
]

TARGET_MAP  = {p["ticker"]: p["weight"] * 100 for p in PORTFOLIO_TICKERS}
LABEL_MAP   = {p["ticker"]: p["label_kr"]     for p in PORTFOLIO_TICKERS}
PORT_SET    = {p["ticker"] for p in PORTFOLIO_TICKERS if p["weight"] > 0}

CASH_TICKERS = {"CASH", "SGOV"}
LEGACY_TICKERS = {"RSST"}
PORT_SET |= {"QUAL"}

BAND_MAP: dict[str, tuple] = {}
for g in PORTFOLIO_GROUPS:
    for t in g["tickers"]:
        BAND_MAP[t] = g["band"]

def _action_label(ticker: str, current_pct: float, target_pct: float) -> str:
    band_min, band_max = BAND_MAP.get(ticker, (target_pct - 5, target_pct + 5))
    if current_pct < band_min: return "🟢 매수 필요"
    elif current_pct > band_max: return "🔴 매도 필요"
    elif current_pct < target_pct - 2: return "🟡 소폭 부족"
    elif current_pct > target_pct + 2: return "🟡 소폭 과잉"
    else: return "✅ 정상"


# ══════════════════════════════════════════════
# 데이터 로드
# ══════════════════════════════════════════════
@st.cache_data(ttl=60)
def _load_holdings_and_prices():
    try:
        con = get_connection()
        today_iso = kst_today().isoformat()
        # Phase B: FIFO 단일 진실(position_ledger) — 청산미초기화/모듈 불일치 정정.
        from analyzers.position_ledger import build_positions as _bp
        from analyzers.position_checkpoint import load_checkpoints as _lcp   # P2 보유 보정
        _tr = pd.read_sql_query(
            "SELECT rowid AS id, date, action, ticker, quantity, price "
            "FROM trades WHERE date<=?", con, params=(today_iso,))
        _res = _bp(_tr.to_dict("records"), checkpoints=_lcp(con))
        fifo_errors = _res.errors          # ③ over_sell 등 — 캐시 밖 caller 에서 경고
        holdings_raw = pd.DataFrame(
            [(tk, p.quantity, p.avg_cost_usd) for tk, p in _res.positions.items()
             if p.quantity > 1e-9],
            columns=["ticker", "net_qty", "avg_buy_usd"])
        etf_data = pd.read_sql_query("""
            SELECT ticker, price, ret_1m, ret_3m, ret_6m, mdd_52w
            FROM portfolio_etf WHERE date = (
                SELECT MAX(date) FROM portfolio_etf WHERE date<=?)
              AND (price_asof IS NULL OR price_asof<=?)
        """, con, params=(today_iso, today_iso))
        # Phase E 불변식2: portfolio_holdings MAX(date) 직접 조회 폐기 → 권위 스냅샷
        from database import load_authoritative_portfolio_snapshot
        portfolio_authority = load_authoritative_portfolio_snapshot()
        authority_usable = bool(
            portfolio_authority.get("found")
            and portfolio_authority.get("integrity_ok")
            and not portfolio_authority.get("dirty")
            and portfolio_authority.get("latest_attempt_status") in {None, "complete"}
        )
        holdings_pct = pd.DataFrame(
            list((portfolio_authority.get("holdings") or {}).items())
            if authority_usable else [],
            columns=["ticker", "weight_pct"])
        cash_raw = pd.read_sql_query("""
            SELECT
                SUM(CASE WHEN action='BUY'  THEN quantity ELSE 0 END) -
                SUM(CASE WHEN action='SELL' THEN quantity ELSE 0 END) AS cash_usd_balance
            FROM trades WHERE ticker = 'CASH' AND date<=?
        """, con, params=(today_iso,))
        # 최신 원달러 환율
        usdkrw_row = con.execute(
            "SELECT value FROM market_indicators "
            "WHERE keyword='USD/KRW' AND date<=? ORDER BY date DESC LIMIT 1",
            (today_iso,),
        ).fetchone()
        usdkrw_default = round(float(usdkrw_row[0]), 0) if usdkrw_row and usdkrw_row[0] else 1400.0
        con.close()

        cash_usd_db = float(cash_raw.iloc[0]["cash_usd_balance"] or 0) if not cash_raw.empty else 0.0

        return (
            holdings_raw, etf_data, holdings_pct, cash_usd_db,
            usdkrw_default, fifo_errors, portfolio_authority,
        )
    except Exception as e:
        st.error(f"데이터 로드 실패: {e}")
        return (
            pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), 0.0, 1400.0, [],
            {"found": False, "integrity_ok": False, "dirty": True},
        )

(holdings_raw, etf_data, holdings_pct, cash_usd_db, usdkrw_default,
 _fifo_errors, _portfolio_authority) = _load_holdings_and_prices()
_portfolio_guidance_ready = bool(
    _portfolio_authority.get("found")
    and _portfolio_authority.get("integrity_ok")
    and not _portfolio_authority.get("dirty")
    and _portfolio_authority.get("latest_attempt_status") in {None, "complete"}
)
if not _portfolio_guidance_ready:
    st.error(
        "포트폴리오 권위 스냅샷이 없거나 갱신 대기·무결성 오류 상태입니다. "
        "현재 평가 정보는 참고용으로만 표시하며 매수·매도 지침과 리밸런싱 금액은 "
        "최신 complete 스냅샷이 복구될 때까지 보류합니다."
    )
# ②: 승인(ledger_exception)된 과거 over_sell(닫힌 종목)은 현재 보유 무관 → 경고 억제.
from database import get_approved_oversell_trade_ids as _appr_os
_approved_os = _appr_os()
_unresolved_os = [e for e in (_fifo_errors or [])
                  if not (e.get("reason") == "over_sell" and e.get("trade_id") in _approved_os)]
_appr_os_cnt = len(_fifo_errors or []) - len(_unresolved_os)
if _unresolved_os:
    st.warning(f"⚠️ 매매 데이터 오류 — 보유/비중이 부정확할 수 있습니다: "
               f"{[(e.get('ticker'), e.get('reason')) for e in _unresolved_os]}")
elif _appr_os_cnt:
    st.caption(f"ℹ️ 과거 승인 over_sell {_appr_os_cnt}건(닫힌 종목) — 현재 보유 비중에는 영향 없음.")

qty_map     = {r["ticker"]: r["net_qty"] for _, r in holdings_raw.iterrows()} if not holdings_raw.empty else {}
avgbuy_map  = {r["ticker"]: r["avg_buy_usd"] for _, r in holdings_raw.iterrows()} if not holdings_raw.empty else {}
price_map   = {r["ticker"]: r["price"] for _, r in etf_data.iterrows()} if not etf_data.empty else {}
ret1m_map   = {r["ticker"]: r["ret_1m"] for _, r in etf_data.iterrows()} if not etf_data.empty else {}
pct_map     = {r["ticker"]: r["weight_pct"] for _, r in holdings_pct.iterrows()} if not holdings_pct.empty else {}
missing_price_tickers = sorted(
    ticker for ticker, quantity in qty_map.items()
    if quantity and quantity > 0 and ticker not in price_map
    and ticker not in CASH_TICKERS
)
if missing_price_tickers:
    st.warning(
        f"⚠️ 수집 가격 없음: {', '.join(missing_price_tickers)} — "
        "평단으로 임시 평가합니다. 지정 기록자에서 ‘지금 업데이트’를 실행하세요."
    )

total_market_val_usd = sum(qty * price_map.get(t, avgbuy_map.get(t, 0) or 0) for t, qty in qty_map.items() if qty and qty > 0)

# ══════════════════════════════════════════════
# ① 그룹별 포트폴리오 현황판
# ══════════════════════════════════════════════
st.subheader("⚖️ 그룹별 포트폴리오 현황")

if not qty_map:
    st.info("매매 기록이 없습니다. 04_trades에서 매매를 입력해주세요.")
else:
    grand_cost_usd = sum(qty * (avgbuy_map.get(t, 0) or 0) for t, qty in qty_map.items() if qty and qty > 0)
    grand_market_usd = sum(qty * price_map.get(t, avgbuy_map.get(t, 0) or 0) for t, qty in qty_map.items() if qty and qty > 0)
    grand_gain_usd = grand_market_usd - grand_cost_usd
    grand_ret_pct  = (grand_gain_usd / grand_cost_usd * 100) if grand_cost_usd > 0 else 0

    col1, col2, col3, col4 = st.columns(4)
    with col1: st.metric("총 매수원금", f"${grand_cost_usd:,.0f}")
    with col2: st.metric("총 평가금액", f"${grand_market_usd:,.0f}")
    with col3: st.metric("총 평가손익", f"{'🟢' if grand_gain_usd >= 0 else '🔴'} ${grand_gain_usd:+,.0f}")
    with col4: st.metric("수익률", f"{'🟢' if grand_ret_pct >= 0 else '🔴'} {grand_ret_pct:+.1f}%")

    st.markdown("---")

    def _build_group_rows(tickers: list) -> list:
        rows = []
        for ticker in tickers:
            qty = qty_map.get(ticker, 0) or 0
            avg = avgbuy_map.get(ticker, 0) or 0
            cp  = price_map.get(ticker, avg) or 0
            ret1m = ret1m_map.get(ticker)
            target = TARGET_MAP.get(ticker, 0)
            current_pct = pct_map.get(ticker, 0) or (qty * cp / total_market_val_usd * 100 if total_market_val_usd > 0 and qty > 0 and cp > 0 else 0)
            target_val = total_market_val_usd * target / 100
            current_val = qty * cp if cp else 0
            rows.append({
                "티커": ticker, "역할": LABEL_MAP.get(ticker, "-"), "수량": f"{qty:.2f}주" if qty > 0 else "-",
                "평단(USD)": f"${avg:.2f}" if avg > 0 else "-", "현재가": f"${cp:.2f}" if cp > 0 else "-",
                "1M%": f"{ret1m:+.1f}%" if ret1m is not None else "N/A", "현재비중": current_pct, "목표비중": target,
                "괴리율": current_pct - target,
                "행동지침": (
                    _action_label(ticker, current_pct, target)
                    if _portfolio_guidance_ready else "⛔ 권위 복구 대기"),
                "리밸런싱(USD)": (
                    target_val - current_val if _portfolio_guidance_ready else None),
                "_market_val": current_val,
                "_cost_val": qty * avg if qty > 0 and avg > 0 else 0,
            })
        return rows

    def _render_group(group_label: str, rows: list):
        if not rows: return
        g_mkt = sum(r["_market_val"] for r in rows)
        g_cst = sum(r["_cost_val"] for r in rows)
        g_gain = g_mkt - g_cst
        g_ret = (g_gain / g_cst * 100) if g_cst > 0 else 0
        g_wt = g_mkt / total_market_val_usd * 100 if total_market_val_usd > 0 else 0
        st.markdown(f"**{group_label}** — 비중 {g_wt:.1f}% | 평가 ${g_mkt:,.0f} | {'🟢' if g_gain >= 0 else '🔴'} {g_gain:+,.0f}$ ({g_ret:+.1f}%)")

        df = pd.DataFrame([{
            "티커": r["티커"], "역할": r["역할"], "수량": r["수량"], "평단(USD)": r["평단(USD)"], "현재가": r["현재가"],
            "1M%": r["1M%"], "현재비중": f"{r['현재비중']:.1f}%", "목표비중": f"{r['목표비중']:.0f}%",
            "괴리율": f"{r['괴리율']:+.1f}%", "행동지침": r["행동지침"],
            "리밸런싱(USD)": (
                f"${r['리밸런싱(USD)']:+,.0f}"
                if r["리밸런싱(USD)"] is not None else "—"),
        } for r in rows])

        def _style_row(row):
            s = [""] * len(row)
            idx = df.columns.tolist()
            try:
                d = float(row["괴리율"].replace("%","").replace("+",""))
                ci = idx.index("괴리율")
                if abs(d) > 5: s[ci] = "color: #D85A30; font-weight:600"
                elif d > 0: s[ci] = "color: #BA7517"
                elif d < 0: s[ci] = "color: #1D9E75"
            except (TypeError, ValueError): pass
            try:
                r_val = float(row["1M%"].replace("%","").replace("+",""))
                s[idx.index("1M%")] = "color: #1D9E75; font-weight:500" if r_val >= 0 else "color: #D85A30; font-weight:500"
            except (TypeError, ValueError): pass
            try:
                rv = float(row["리밸런싱(USD)"].replace("$","").replace(",","").replace("+",""))
                s[idx.index("리밸런싱(USD)")] = "color: #1D9E75" if rv > 0 else ("color: #D85A30" if rv < 0 else "")
            except (TypeError, ValueError): pass
            return s
        st.dataframe(df.style.apply(_style_row, axis=1), width='stretch', hide_index=True)

    for group in PORTFOLIO_GROUPS:
        rows = [r for r in _build_group_rows(group["tickers"]) if r["수량"] != "-"]
        if rows:
            _render_group(group["label"], rows)
            st.markdown("")

    legacy_tickers = [t for t in qty_map.keys() if t in LEGACY_TICKERS and qty_map.get(t, 0) > 0]
    if legacy_tickers:
        legacy_rows = [r for r in _build_group_rows(legacy_tickers) if r["수량"] != "-"]
        if legacy_rows:
            _render_group("⚠️ 보관된 legacy_v5 비교 기준 비편입 자산", legacy_rows)
            st.caption("RSST → CTA 교체 예정. 매매 타이밍 결정 후 04_trades에 기록해주세요.")
            st.markdown("")

    satellite_tickers = [t for t in qty_map.keys() if t not in PORT_SET and t not in CASH_TICKERS and t not in LEGACY_TICKERS and qty_map.get(t, 0) > 0]
    if satellite_tickers:
        sat_rows = [r for r in _build_group_rows(satellite_tickers) if r["수량"] != "-"]
        if _satellite_envelope:
            sat_total_pct = float(_satellite_envelope["total_weight_pct"])
            bucket_pct = float(_satellite_envelope["growth_bucket_weight_pct"])
            band = _satellite_envelope["growth_bucket_band_pct"]
            bucket_state = _satellite_envelope["growth_bucket_state"]
            summary = (
                f"QQQM+위성 {bucket_pct:.2f}% · 위성 {sat_total_pct:.2f}% · "
                f"{_satellite_envelope['market_state']} 목표 {band['target']:g}% · "
                f"Soft {band['soft_min']:g}~{band['soft_max']:g}% · "
                f"Hard {band['hard_floor']:g}~{band['hard_cap']:g}%")
            if bucket_state in {"ABOVE_HARD_CAP", "BELOW_HARD_FLOOR"}:
                st.error("🚨 통합 성장 버킷 Hard 이탈 — " + summary)
            elif bucket_state in {"ABOVE_SOFT_MAX", "BELOW_SOFT_MIN"}:
                st.warning("🟡 통합 성장 버킷 Soft 이탈 — " + summary)
            else:
                st.info("🟢 통합 성장 버킷 Soft 범위 — " + summary)
            if _satellite_envelope["violations"]:
                st.error(
                    "위성 개별 2% 또는 동일 집중그룹 4% 위반을 확인하세요.")
            if _satellite_envelope["unclassified_tickers"]:
                st.warning(
                    "집중그룹 미분류 — 4% 상한 확인 불가: "
                    + ", ".join(_satellite_envelope["unclassified_tickers"]))
        else:
            sat_total_pct = sum(
                r["_market_val"] / total_market_val_usd * 100
                for r in sat_rows if total_market_val_usd > 0)
            st.warning("정본 통합 성장 버킷을 계산할 수 없어 위성 합계만 표시합니다.")
        _render_group(f"🛸 위성 · QQQM 통합 버킷에 포함 (위성 {sat_total_pct:.2f}%)", sat_rows)

st.markdown("---")

# ══════════════════════════════════════════════
# ② 현금 현황 섹션 (v4.31 가독성 최적화)
# ══════════════════════════════════════════════
st.subheader("💵 현금 현황")
st.caption("파킹 실탄(SGOV) 및 원화/달러 현금 잔고를 입력합니다.")

col1, col2, col3 = st.columns(3)
with col1:
    sgov_qty_db = qty_map.get("SGOV", 0) or 0
    sgov_qty = st.number_input("SGOV 수량 (주)", min_value=0.0, step=1.0, value=float(sgov_qty_db), key="cash_sgov")
    sgov_price = price_map.get("SGOV", 100.43)
    sgov_usd = sgov_qty * sgov_price
    
    # SGOV 상세 정보 (줄바꿈 및 아이콘 최적화 구조)
    info_html = (
        f"<div style='line-height: 1.5; margin-top: -10px;'>"
        f"📦 <b>DB 역산:</b> {sgov_qty_db:.0f}주<br>"
        f"💰 <b>평가액:</b> <span style='color:#007bff; font-weight:bold;'>${sgov_usd:,.0f}</span> "
        f"<span style='font-size:0.75rem; color:#888;'>(${sgov_price:.2f}/주)</span>"
        f"</div>"
    )
    st.markdown(f"<div style='font-size: 0.82rem; color: #444;'>{info_html}</div>", unsafe_allow_html=True)

with col2:
    # R1(2026-07-05): min_value 제거 — 미수/증거금으로 현금이 음수인 실사용 허용.
    # (기존 min_value=0 + value=DB잔고 조합은 잔고 음수 시 Streamlit 예외로
    #  페이지 전체 크래시 — 실사용 적발.)
    krw_cash = st.number_input("원화 현금 (원)", step=100000, key="cash_krw")
with col3:
    usd_cash  = st.number_input("달러 현금 (USD)", step=100.0, value=float(cash_usd_db), key="cash_usd")
    fx_rate   = st.number_input("환율 (원/달러)", min_value=0.0, step=1.0, value=usdkrw_default, key="cash_fx")

# 합계 계산 및 출력
total_cash_krw = krw_cash + (usd_cash + sgov_usd) * fx_rate
if usd_cash < 0 or krw_cash < 0:
    st.caption("⚠️ 현금 음수 — 미수/증거금 상태 (실사용 정상 — R1 허용). "
               "통합 풀·실질 탄약 계산에 음수 그대로 반영됩니다.")

# ── P29-K4: 평시 탄약 하한 캡션 (정보성 — 전시/기어 진행 중 침묵) ──
try:
    from analyzers.exposure import (
        compute_exposure as _k4_ce, ammo_floor_verdict as _k4_afv,
    )
    _k4_exp = _k4_ce()
    if _k4_exp.get("available"):
        _k4_con = get_connection()
        try:
            _k4_row = _k4_con.execute(
                "SELECT qqq_mdd, gear_state FROM regime_log "
                "WHERE date<=? ORDER BY date DESC LIMIT 1",
                (kst_today().isoformat(),)).fetchone()
        finally:
            _k4_con.close()
        if _k4_row:
            _k4 = _k4_afv(_k4_exp["cash_pct"], _k4_row[0], _k4_row[1])
            if _k4 and _k4["warn"]:
                st.warning(_k4["msg"])
except Exception:
    pass
if total_cash_krw != 0 or sgov_qty > 0:
    st.markdown(f"#### 💰 현금 합계: <span style='color:#007bff;'>{total_cash_krw:,.0f}원</span>", unsafe_allow_html=True)
    
    # 하단 상세 내역 (소수점 2자리 유지 및 색상 통일)
    detail_html = (
        f"SGOV <span style='color:#28a745;'>${sgov_usd:,.0f}</span> + "
        f"달러 <span style='color:#28a745;'>${usd_cash:,.2f}</span> + "
        f"원화 <span style='color:#28a745;'>{krw_cash:,.0f}원</span>"
    )
    st.markdown(f"<p style='font-size: 0.9rem; color: #666; margin-top:-15px;'>{detail_html}</p>", unsafe_allow_html=True)

st.caption(
    "이 버튼은 실제 외부 입출금이 아니라 표시 잔고를 원장에 맞추는 감사 조정입니다. "
    "실제 입금·출금은 거래·현금 기록 화면에서 구분해 입력하세요.")
if st.button("💾 달러 현금 원장 맞추기", key="cash_save_btn"):
    event_date = kst_today().isoformat()
    try:
        save_result = reconcile_cash_ledger_balance(
            event_date,
            target_cash_usd=usd_cash,
            fx_rate=fx_rate,
            memo="포트폴리오 현황판 사용자 확인",
        )
        if not save_result.get("changed"):
            st.info("변동 없음 — 저장 생략")
        else:
            diff = float(save_result.get("ledger_adjustment_usd") or 0.0)
            sync_result = synchronize_portfolio_dependents(event_date)
            st.cache_data.clear()
            if sync_result.get("status") == "complete":
                st.session_state["_comparison_cash_toast"] = (
                    f"현금 원장 {diff:+,.2f} USD 조정·파생값 반영 완료")
            else:
                st.session_state["_comparison_cash_toast"] = (
                    f"현금 원장 {diff:+,.2f} USD 조정 저장 완료 · 파생값 반영 대기")
                st.session_state["_comparison_cash_sync_warning"] = (
                    "현금 원장 조정은 저장됐지만 포트폴리오·정책 즉시 반영은 "
                    f"대기 중입니다: {sync_result.get('reason') or '원인 미상'}")
            st.rerun()
    except Exception as e:
        st.error(f"저장 실패: {e}")

# ── R2 (2026-07-05): 배당/분배금 기록 — §2-G 금융소득 종합과세 감시 ──
with st.expander("💵 배당/분배금 기록 (§2-G 한도 감시)"):
    from config import DIVIDEND_TAX_LIMIT_KRW
    from database import save_dividend, get_dividend_summary
    _dv1, _dv2, _dv3, _dv4 = st.columns(4)
    with _dv1:
        _dv_tk = st.text_input("원천 티커", value="KMLM", key="dv_tk")
    with _dv2:
        _dv_amt = st.number_input("금액 (USD)", min_value=0.0, step=10.0,
                                  key="dv_amt")
    with _dv3:
        _dv_date = st.date_input(
            "입금일", value=kst_today(), max_value=kst_today(), key="dv_date")
    with _dv4:
        _dv_fx = st.number_input("환율 (원/달러)", min_value=0.01,
                                 value=usdkrw_default, key="dv_fx")
    if st.button("💾 배당 기록", key="dv_save"):
        if not _dv_tk.strip():
            st.warning("원천 티커를 입력하세요")
        elif _dv_amt <= 0:
            st.warning("금액을 입력하세요")
        elif save_dividend(_dv_date.isoformat(), _dv_tk.strip().upper(),
                           _dv_amt, _dv_fx):
            sync_result = synchronize_portfolio_dependents(_dv_date.isoformat())
            st.cache_data.clear()
            st.session_state["_comparison_cash_toast"] = (
                f"배당 기록: {_dv_tk.upper()} ${_dv_amt:,.2f}"
                + (
                    " · 포트폴리오 즉시 반영"
                    if sync_result.get("status") == "complete"
                    else " · 파생값 반영 대기"
                )
            )
            if sync_result.get("status") != "complete":
                st.session_state["_comparison_cash_sync_warning"] = (
                    "배당 원장은 저장됐지만 포트폴리오·정책 즉시 반영은 "
                    f"대기 중입니다: {sync_result.get('reason') or '원인 미상'}")
            st.rerun()
        else:
            st.error("저장 실패 — 콘솔 확인")
    _ds = get_dividend_summary(kst_today().year)
    _dv_pct = _ds["total_krw"] / DIVIDEND_TAX_LIMIT_KRW * 100
    st.metric(f"{_ds['year']}년 배당 합계 (§2-G 한도 2,000만원)",
              f"{_ds['total_krw']:,.0f}원", f"소진율 {_dv_pct:.1f}%",
              delta_color="inverse" if _dv_pct >= 75 else "off")
    if _ds["by_source"]:
        st.caption("원천별: " + " / ".join(
            f"{k} {v:,.0f}원" for k, v in
            sorted(_ds["by_source"].items(), key=lambda x: -x[1])))
    st.caption("현금 원장 자동 유입 (CASH BUY·leg_type=DIVIDEND) — "
               "포지션/FIFO 무영향 · 그림자 미러 제외")

st.markdown("---")


# ══════════════════════════════════════════════
# ③ 펀드 운용 성과 (TWR) 기반 BM 비교
# ══════════════════════════════════════════════
st.subheader("📈 포트폴리오 운용 성과 vs 벤치마크 (TWR)")
st.caption(
    "🎯 **목적: 내 매매 실력** — 적립·입출금 영향을 제거한 시간가중수익률(TWR)로 "
    "전략 자체의 수익률을 길게(매매 전 기간) 측정. 'BM보다 잘했나'에 답합니다. "
    "(데이터: trades 매매내역 기반)"
)

@st.cache_data(ttl=3600)
def _download_bm_history(start_date: str, tickers: tuple) -> pd.DataFrame:
    import yfinance as yf
    try:
        data = yf.download(list(tickers), start=start_date, progress=False)["Close"]
        if isinstance(data, pd.Series): return pd.DataFrame({tickers[0]: data})
        return data
    except: return pd.DataFrame()

def _calc_portfolio_curve(trades_df: pd.DataFrame, hist_df: pd.DataFrame) -> pd.Series | None:
    if hist_df.empty: return None
    hist_df = hist_df.ffill().bfill()
    events = trades_df[trades_df["ticker"] != "CASH"].copy()
    events["date"] = pd.to_datetime(events["date"])
    events = events.sort_values("date")

    daily_nav = {}
    current_nav = 100.0
    holdings: dict[str, float] = {}  
    available_tickers = set(hist_df.columns)

    for i in range(len(hist_df.index)):
        dt = hist_df.index[i]
        if i > 0 and len(holdings) > 0:
            prev_dt = hist_df.index[i-1]
            val_yesterday = sum(qty * float(hist_df.loc[prev_dt, t]) for t, qty in holdings.items() if qty > 0 and t in available_tickers)
            val_today = sum(qty * float(hist_df.loc[dt, t]) for t, qty in holdings.items() if qty > 0 and t in available_tickers)
            if val_yesterday > 0:
                current_nav = current_nav * (1 + (val_today - val_yesterday) / val_yesterday)

        if len(holdings) > 0 or current_nav > 100.0:
            daily_nav[dt] = current_nav

        today_trades = events[events["date"] == dt]
        for _, row in today_trades.iterrows():
            t = row["ticker"]
            qty = row["quantity"] or 0.0
            if qty <= 0: continue
            if row["action"] == "BUY": holdings[t] = holdings.get(t, 0.0) + qty
            elif row["action"] == "SELL": holdings[t] = max(0.0, holdings.get(t, 0.0) - qty)

    return pd.Series(daily_nav) if daily_nav else None

def _calc_bm_curve(trades_df: pd.DataFrame, hist_df: pd.DataFrame, bm: dict) -> pd.Series | None:
    """v4.32: CASH 입금 내역과 연동되는 적립식(TWR) BM 계산 엔진"""
    if hist_df.empty: return None
    df = hist_df.ffill().bfill()
    
    valid_tickers = [t for t in bm["tickers"].keys() if t in df.columns]
    if not valid_tickers: return None
    
    # 1. 외부 현금흐름(입출금)만 추출. F: leg_type='EXTERNAL_CASH' 가 진실.
    #    레거시(leg_type NULL)는 memo 정규식 폴백(자동동기화/리밸/리플레이스 제외).
    t_df = trades_df.copy()
    t_df['memo'] = t_df['memo'].fillna('')
    if 'leg_type' not in t_df.columns:
        t_df['leg_type'] = None
    _lt = t_df['leg_type']
    _legacy = _lt.isna() & ~t_df["memo"].str.contains(
        r"\[자동현금동기화\]|\[REBAL\]|\[REPLACE\]", na=False, regex=True)
    cash_events = t_df[
        (t_df["ticker"] == "CASH") &
        (_lt.isin(["EXTERNAL_CASH", "RECONCILIATION_EXTERNAL"]) | _legacy)
    ].copy()
    
    if cash_events.empty:
        # 순수 입출금 기록이 없으면 단순 가격 거치식 수익률로 표시
        normalized_prices = df[valid_tickers] / df[valid_tickers].iloc[0]
        weights = [bm["tickers"][t] for t in valid_tickers]
        norm_weights = [w / sum(weights) for w in weights]
        return (normalized_prices * norm_weights).sum(axis=1) * 100.0

    cash_events["date"] = pd.to_datetime(cash_events["date"])
    cash_events = cash_events.sort_values("date")
    
    daily_nav = {}
    current_nav = 100.0
    bm_holdings = {t: 0.0 for t in valid_tickers}
    has_investment = False

    # 2. TWR 시뮬레이션
    for i in range(len(df.index)):
        dt = df.index[i]
        
        if has_investment and i > 0:
            prev_dt = df.index[i-1]
            val_yesterday = sum(qty * float(df.loc[prev_dt, t]) for t, qty in bm_holdings.items())
            val_today = sum(qty * float(df.loc[dt, t]) for t, qty in bm_holdings.items())
            
            if val_yesterday > 0:
                # 어제 가치 대비 오늘 가치 변동률만큼 NAV에 반영
                current_nav = current_nav * (val_today / val_yesterday)
        
        # 당일 실제 외부 입출금이 있다면 BM도 비중대로 매수/매도 실행
        today_cash = cash_events[cash_events["date"].dt.date == dt.date()]
        for _, row in today_cash.iterrows():
            action = row["action"]
            cash_amount_usd = row["quantity"] or 0.0
            if cash_amount_usd <= 0: continue
            
            has_investment = True
            for t in valid_tickers:
                weight = bm["tickers"][t]
                alloc_usd = cash_amount_usd * weight
                current_price = float(df.loc[dt, t])
                
                if current_price > 0:
                    qty_to_trade = alloc_usd / current_price
                    if action == "BUY":    bm_holdings[t] += qty_to_trade
                    elif action == "SELL": bm_holdings[t] = max(0.0, bm_holdings[t] - qty_to_trade)
                        
        if has_investment:
            daily_nav[dt] = current_nav

    return pd.Series(daily_nav) if daily_nav else None

try:
    con = get_connection()
    # 💡 수정: SELECT 명령어에 amount_krw 와 memo 를 추가로 가져오도록 변경
    trades_all = pd.read_sql_query(
        "SELECT date, ticker, action, quantity, price, amount_krw, memo, leg_type "
        "FROM trades WHERE date<=? ORDER BY date ASC",
        con, params=(kst_today().isoformat(),))
    con.close()

    if trades_all.empty:
        st.info("매매 기록이 없습니다. 04_trades에서 매매를 입력해주세요.")
    else:
        trades_all["date_dt"] = pd.to_datetime(trades_all["date"])
        system_start = trades_all["date_dt"].min()
        today = pd.Timestamp(kst_today())

        months_held = (today - system_start).days / 30
        period_opts = {"올해 (YTD)": pd.Timestamp(today.year, 1, 1)}
        if months_held >= 6: period_opts["최근 6개월"] = today - pd.DateOffset(months=6)
        if months_held >= 12: period_opts["최근 1년"] = today - pd.DateOffset(years=1)
        if months_held >= 24: period_opts["최근 2년"] = today - pd.DateOffset(years=2)
        period_opts["전체 기간"] = system_start
        period_opts["📅 직접 입력"] = None

        col_sel, col_custom = st.columns([2, 3])
        with col_sel:
            selected_period = st.selectbox("기간", list(period_opts.keys()), index=len(period_opts) - 2, key="twr_bm_period")

        if selected_period == "📅 직접 입력":
            with col_custom:
                c1, c2 = st.columns(2)
                with c1:
                    custom_start = st.date_input(
                        "시작일", value=system_start.date(),
                        min_value=system_start.date(), max_value=kst_today(),
                        key="twr_custom_start")
                with c2:
                    custom_end = st.date_input(
                        "종료일", value=today.date(), min_value=custom_start,
                        max_value=kst_today(), key="twr_custom_end")
            period_start = pd.Timestamp(custom_start)
            period_end = pd.Timestamp(custom_end)
        else:
            period_start = period_opts[selected_period]
            period_end = today

        required_tickers = set(t for bm in BENCHMARKS for t in bm["tickers"].keys())
        required_tickers |= set(t for t in trades_all["ticker"].unique() if t not in CASH_TICKERS)
        _history_key = (
            system_start.strftime("%Y-%m-%d"),
            tuple(sorted(required_tickers)),
        )
        if st.button("📥 성과·벤치마크 데이터 불러오기", key="twr_load_history"):
            with st.spinner("성과·벤치마크 가격 데이터 다운로드 중..."):
                st.session_state["_twr_history_key"] = _history_key
                st.session_state["_twr_history"] = _download_bm_history(
                    _history_key[0], _history_key[1])
        all_hist = (
            st.session_state.get("_twr_history", pd.DataFrame())
            if st.session_state.get("_twr_history_key") == _history_key
            else pd.DataFrame()
        )
        if all_hist.empty:
            st.info(
                "성과 비교는 외부 가격 데이터가 필요합니다. "
                "위 버튼을 눌렀을 때만 네트워크 조회를 시작합니다."
            )
            st.stop()

        def _rebase_curve(
            curve: pd.Series,
            start_dt: pd.Timestamp,
            end_dt: pd.Timestamp,
        ) -> pd.Series | None:
            if curve is None or curve.empty: return None
            c = curve[(curve.index >= start_dt) & (curve.index <= end_dt)].copy()
            if c.empty or c.iloc[0] <= 0: return None
            return (c / c.iloc[0]) * 100.0

        port_curve_all = _calc_portfolio_curve(trades_all, all_hist)
        port_curve = _rebase_curve(port_curve_all, period_start, period_end)

        bm_curves = {}
        for bm in BENCHMARKS:
            bc_all = _calc_bm_curve(trades_all, all_hist, bm)
            bc_rebased = _rebase_curve(bc_all, period_start, period_end)
            
            if bc_rebased is not None:
                # ✅ 중복 찌꺼기 완벽 제거 & 통일성 확보
                bm_key = bm.get("label_kr", bm.get("name", "BM"))
                bm_color = bm.get("color", "#888888")
                
                bm_curves[bm_key] = {
                    "curve": bc_rebased,
                    "color": bm_color
                }

        port_ret = (port_curve.iloc[-1] - 100.0) if port_curve is not None else 0.0

        cols = st.columns(len(bm_curves) + 1)
        with cols[0]:
            st.metric("🚀 크로노스 함대", f"{'🟢' if port_ret >= 0 else '🔴'} {port_ret:+.1f}%", "포트폴리오 TWR 수익률")

        for i, (bm_name, data) in enumerate(bm_curves.items()):
            ret = data["curve"].iloc[-1] - 100.0
            with cols[i + 1]:
                vs = ret - port_ret
                st.metric(bm_name, f"{'🟢' if ret >= 0 else '🔴'} {ret:+.1f}%", f"vs 함대 {vs:+.1f}%p", delta_color="inverse")

        st.markdown("")
        st.markdown("**📈 누적 수익률 추이 (시작=100 기준)**")
        fig = go.Figure()

        if port_curve is not None:
            fig.add_trace(go.Scatter(x=port_curve.index, y=port_curve.values, mode="lines", name="🚀 크로노스 함대", line=dict(color="#4A90D9", width=2.5)))
        for bm_name, data in bm_curves.items():
            fig.add_trace(go.Scatter(x=data["curve"].index, y=data["curve"].values, mode="lines", name=bm_name, line=dict(color=data["color"], width=1.5, dash="dot")))

        if fig.data:
            fig.add_hline(y=100, line_dash="dash", line_color="#aaa", line_width=1)
            fig.update_layout(yaxis_title="누적 수익률 지수 (시작=100)", height=380, margin=dict(l=40, r=20, t=20, b=20),
                              plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)", xaxis=dict(gridcolor="#f0f0f0"),
                              yaxis=dict(gridcolor="#f0f0f0"), legend=dict(orientation="h", y=-0.15), hovermode="x unified")
            st.plotly_chart(fig, width='stretch')

except Exception as e:
    st.error(f"BM 비교 실패: {e}")

st.markdown("---")

# ══════════════════════════════════════════════
# ④ 비중 차이 바 차트 (전체 포트폴리오)
# ══════════════════════════════════════════════
st.subheader("📊 현재 비중 vs 목표 비중")

if pct_map:
    active_port = [p["ticker"] for p in PORTFOLIO_TICKERS if p["weight"] > 0]
    tickers_c   = active_port
    currents    = [pct_map.get(t, 0) for t in tickers_c]
    targets     = [TARGET_MAP.get(t, 0) for t in tickers_c]
    diffs       = [c - tg for c, tg in zip(currents, targets)]
    colors      = ["#D85A30" if abs(d) > 5 else "#BA7517" if d > 0 else "#1D9E75" for d in diffs]

    fig = go.Figure(go.Bar(x=tickers_c, y=diffs, marker_color=colors, text=[f"{d:+.1f}%" for d in diffs], textposition="outside"))
    fig.add_hline(y= 5, line_dash="dash", line_color="#D85A30", annotation_text=" +5% 밴드")
    fig.add_hline(y=-5, line_dash="dash", line_color="#D85A30", annotation_text=" -5% 밴드")
    fig.update_layout(title="현재 비중 - 목표 비중 (±5% 밴드)", yaxis_title="차이(%)", height=320,
                      margin=dict(l=40, r=20, t=40, b=20), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, width='stretch')
else:
    st.info("비중 데이터가 없습니다. 04_trades에서 매매를 입력해주세요.")

st.markdown("---")

# ══════════════════════════════════════════════
# ⑤ ETF 상관계수 현황 (63일)
# ══════════════════════════════════════════════
st.subheader("🔗 방어/대체 자산 상관계수 현황 (SPY 대비 63일 롤링)")

try:
    con = get_connection()
    target_corr_tickers = [t for t in PORT_SET if t not in ["QQQ", "QLD", "SPY", "SGOV"]]
    
    if target_corr_tickers:
        placeholders = ','.join(['?'] * len(target_corr_tickers))
        corr_df = pd.read_sql_query(f"""
            SELECT ticker, corr_21d, corr_63d, corr_252d
            FROM portfolio_etf
            WHERE ticker IN ({placeholders}) AND date = (
                SELECT MAX(date) FROM portfolio_etf WHERE date<=?)
        """, con, params=(*target_corr_tickers, kst_today().isoformat()))
        con.close()

        if not corr_df.empty:
            corr_df.columns = ["티커", "21일", "63일", "252일"]
            tickers_r = corr_df["티커"].tolist()
            corrs_63  = corr_df["63일"].tolist()
            colors_r  = ["#D85A30" if c > 0.85 else "#BA7517" if c > 0.40 else "#1D9E75" for c in corrs_63]

            fig2 = go.Figure(go.Bar(x=tickers_r, y=corrs_63, marker_color=colors_r, text=[f"{c:+.3f}" for c in corrs_63], textposition="outside"))
            fig2.add_hline(y=0.85, line_dash="dash", line_color="#D85A30", annotation_text=" 위험(0.85)")
            fig2.add_hline(y=0.40, line_dash="dash", line_color="#BA7517", annotation_text=" 주의(0.40)")
            fig2.update_layout(yaxis_title="상관계수", yaxis_range=[-1.1, 1.1], height=300,
                               margin=dict(l=40, r=20, t=40, b=20), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig2, width='stretch')

            def _color_corr(val):
                try:
                    v = float(val)
                    if v > 0.85: return "background-color: #f8d7da"
                    if v > 0.40: return "background-color: #fff3cd"
                    if v < -0.20: return "background-color: #d4edda"
                except (TypeError, ValueError): pass
                return ""
            styled_corr = corr_df.style.map(_color_corr, subset=["21일", "63일", "252일"]).format("{:.3f}", subset=["21일", "63일", "252일"]).set_properties(**{"text-align": "center"})
            st.dataframe(styled_corr, width='stretch', hide_index=True)

            # ── P29-K2: CORR_RULES 밴드 판정 (health_check 와 동일 회로) ──
            try:
                from health_check import _corr_verdict as _cv
                from config import CORR_GROUP as _CG
                _cv_lines = []
                for _, _r in corr_df.iterrows():
                    _grp = _CG.get(_r["티커"])
                    _lv, _msg = _cv(_r["252일"], _r["63일"], _grp)
                    if _lv == "warn":
                        _cv_lines.append(f"🔴 **{_r['티커']}**: {_msg}")
                    elif _lv == "info":
                        _cv_lines.append(f"🟡 {_r['티커']}: {_msg}")
                if _cv_lines:
                    st.markdown("\n".join(f"- {l}" for l in _cv_lines))
                st.caption("판정 기준 = config.CORR_RULES (1Y 정본) — 2분기 "
                           "연속 caution 이상이면 health_check 가 '축소 후보 "
                           "자동 등재' WARN (P29-K2, 정보성)")
            except Exception:
                pass
except Exception as e:
    st.error(f"상관계수 로드 실패: {e}")


# ══════════════════════════════════════════════════════════════════════
# Phase 15 — 함대 성과 리포트 (QuantStats + 누적곡선)
# portfolio_daily_state 합성 수익률 → SPY/QQQ 벤치마크 비교.
# 데이터가 쌓일수록 지표가 자동 활성화 (게이팅).
# ══════════════════════════════════════════════════════════════════════

st.markdown("---")
st.subheader("📊 함대 성과 리포트 (vs SPY / QQQ)")
st.caption(
    "🎯 **목적: 현 함대 구성의 위험-수익 프로파일** — 일별 비중 스냅샷으로 "
    "Sharpe·MDD·변동성 같은 표준 리스크 지표를 SPY/QQQ와 비교. '얼마나 효율적으로 "
    "벌었나(위험 대비)'에 답합니다. (데이터: portfolio_daily_state, 2026-05-08~ / "
    "지표는 데이터가 쌓일수록 자동 활성화)"
)

try:
    from analyzers.performance import (
        load_fleet_returns, load_benchmark_returns, align, cumulative,
        enough, MIN_DAYS,
    )

    _pc1, _pc2 = st.columns([1, 2])
    with _pc1:
        _scope_label = st.radio(
            "범위",
            ["전체", "코어만", "위성만"],
            horizontal=True,
            key="perf_scope",
        )
    _scope = {"전체": "all", "코어만": "core", "위성만": "satellite"}[_scope_label]
    with _pc2:
        _bm_sel = st.multiselect(
            "벤치마크",
            ["SPY", "QQQ"],
            default=["SPY", "QQQ"],
            key="perf_bm",
        )

    _fleet = load_fleet_returns(scope=_scope, normalize=True)

    if _fleet.empty:
        if _scope == "satellite":
            st.warning(
                "위성 종목은 일별 수익률(daily_ret_pct)이 아직 없습니다. "
                "위성은 config 코어자산이 아니라 portfolio_etf 에 가격 시계열이 "
                "쌓이지 않아 일변화율 계산이 불가합니다 (현재가만 yfinance 조회). "
                "→ 위성 곡선을 보려면 위성 가격 시계열 수집이 별도로 필요합니다."
            )
        else:
            st.info("아직 함대 수익률 데이터가 없습니다 (portfolio_daily_state 누적 대기).")
    else:
        _n = len(_fleet)
        _benches = [load_benchmark_returns(t) for t in _bm_sel]
        _aligned = align(_fleet, *_benches)

        # ── 1차: 누적수익 곡선 (길이 무관, 지금 의미) ──
        _curve_src = _aligned if not _aligned.empty else _fleet.to_frame()
        _cum = cumulative(_curve_src, base=100.0)
        _fig = go.Figure()
        _name_map = {"fleet": f"🚀 함대({_scope_label})"}
        for _col in _cum.columns:
            _fig.add_trace(go.Scatter(
                x=_cum.index, y=_cum[_col],
                name=_name_map.get(_col, _col),
                line=dict(width=3 if _col == "fleet" else 1.5),
            ))
        _fig.update_layout(
            title=f"누적수익 곡선 (시작=100, 거래일 {_n}일)",
            height=380, hovermode="x unified",
            yaxis_title="성장지수", margin=dict(t=40, b=20),
        )
        st.plotly_chart(_fig, width='stretch')

        # 기간 총수익 metric
        _mcols = st.columns(1 + len(_aligned.columns[1:]) if not _aligned.empty else 1)
        _tot = (_cum.iloc[-1] / 100.0 - 1.0) * 100.0
        _mcols[0].metric(f"함대({_scope_label}) 총수익", f"{_tot.get('fleet', 0):+.2f}%")
        for _i, _col in enumerate([c for c in _cum.columns if c != "fleet"], 1):
            if _i < len(_mcols):
                _mcols[_i].metric(f"{_col} 총수익", f"{_tot[_col]:+.2f}%")

        # ── 2차: QuantStats 지표 (데이터 게이팅) ──
        _ok_sharpe, _msg = enough(_n, MIN_DAYS["sharpe"])
        try:
            import warnings
            warnings.filterwarnings("ignore")
            import quantstats as qs

            st.markdown("##### 핵심 지표")
            if not _ok_sharpe:
                st.caption(f"{_msg} — 아래 지표는 표본이 짧아 노이즈가 큽니다. "
                           "참고용으로만 보세요. (데이터가 쌓이면 자동 신뢰도↑)")
            _rows = []
            _rows.append(("누적수익", f"{qs.stats.comp(_fleet)*100:+.2f}%"))
            if enough(_n, MIN_DAYS["mdd"])[0]:
                _rows.append(("최대낙폭(MDD)", f"{qs.stats.max_drawdown(_fleet)*100:.2f}%"))
            if enough(_n, MIN_DAYS["volatility"])[0]:
                _rows.append(("연변동성", f"{qs.stats.volatility(_fleet)*100:.1f}%"))
            if _ok_sharpe:
                _rows.append(("Sharpe", f"{qs.stats.sharpe(_fleet):.2f}"))
                _rows.append(("Sortino", f"{qs.stats.sortino(_fleet):.2f}"))
                _rows.append(("Calmar", f"{qs.stats.calmar(_fleet):.2f}"))
            _mt = st.columns(len(_rows))
            for _c, (_k, _v) in zip(_mt, _rows):
                _c.metric(_k, _v)

            # 월별 히트맵 (3개월+)
            if enough(_n, MIN_DAYS["volatility"])[0]:
                with st.expander("월별 수익률 히트맵"):
                    import matplotlib.pyplot as _plt
                    _figm = qs.plots.monthly_heatmap(_fleet, show=False)
                    st.pyplot(_figm)
                    _plt.close("all")
        except ImportError:
            st.caption("ℹ️ quantstats 미설치 — 누적곡선만 표시 중. "
                       "전체 지표를 보려면: `pip install quantstats`")
except Exception as e:
    st.warning(f"성과 리포트 로드 실패: {e}")

# ══════════════════════════════════════════════════════════════════════
# P23 — 반사실 그림자 (룰 없는 크로노스 vs 실제 함대)
# 관찰 전용 — 격발 미연결. 실제 함대와의 괴리 = §2~§4 전술 룰의 순기여.
# ══════════════════════════════════════════════════════════════════════

st.markdown("---")
st.subheader("🕯️ 반사실 그림자 — 룰 없는 크로노스 (P23)")
st.caption(
    "🎯 **목적: 룰 체계 전체의 실측 알파** — 같은 현금흐름으로 "
    "B0(무개입 buy&hold)/B1(밴드 리밸만) 그림자를 병행 기록. "
    "실제 함대와의 괴리가 전술 룰의 순기여. D0 시딩일부터 forward 축적 "
    "(소급 없음 — 결재 2026-07-04)."
)

try:
    from analyzers.shadow_portfolio import (
        load_shadow_curves, compute_rule_pnl_summary,
    )
    from analyzers.performance import (
        load_fleet_returns as _sh_fleet_loader,
        cumulative as _sh_cumulative,
    )
    import pandas as _sh_pd

    _sh = load_shadow_curves()
    if _sh.empty or len(_sh) < 2:
        st.info("그림자 데이터 축적 대기 중 — D0 시딩 후 다음 수집부터 곡선이 "
                "그려집니다 (collect_all shadow_ledger 스테이지).")
    else:
        _sh_fleet = _sh_fleet_loader(scope="core", normalize=True)
        _sh_all = _sh_pd.concat(
            [_sh_fleet.rename("fleet"), _sh], axis=1, join="inner").dropna()
        if len(_sh_all) < 2:
            st.info("함대·그림자 공통 구간 대기 중.")
        else:
            _sh_cum = _sh_cumulative(_sh_all, base=100.0)
            _sh_names = {"fleet": "🚀 실제 함대(코어)",
                         "B0_hold": "🕯️ B0 무개입",
                         "B1_band": "🕯️ B1 밴드만"}
            _sh_fig = go.Figure()
            for _c in _sh_cum.columns:
                _sh_fig.add_trace(go.Scatter(
                    x=_sh_cum.index, y=_sh_cum[_c],
                    name=_sh_names.get(_c, _c),
                    line=dict(width=3 if _c == "fleet" else 1.5,
                              dash=None if _c == "fleet" else "dot"),
                ))
            _sh_fig.update_layout(
                title=f"실제 vs 그림자 누적 (시작=100, 공통 {len(_sh_all)}일)",
                height=380, hovermode="x unified",
                yaxis_title="성장지수", margin=dict(t=40, b=20),
            )
            st.plotly_chart(_sh_fig, width='stretch')
            _sh_last = _sh_cum.iloc[-1]
            _sh_cols = st.columns(len(_sh_cum.columns))
            for _i, _c in enumerate(_sh_cum.columns):
                _sh_cols[_i].metric(
                    _sh_names.get(_c, _c), f"{_sh_last[_c] - 100:+.2f}%")
            if "B1_band" in _sh_last:
                _gap = _sh_last.get("fleet", 100) - _sh_last["B1_band"]
                st.caption(f"**룰 순기여 (실제 − B1)**: {_gap:+.2f}%p — "
                           f"공통 구간 기준. 126일 미만이면 노이즈 우세 (참고만).")
            # P24-⑤ 결정: 경로 MDD 를 공식 관찰 축으로 병기 (2026-07-04)
            _sh_dd = (_sh_cum / _sh_cum.cummax() - 1.0).min() * 100
            st.caption("**경로 MDD (공통 구간)**: " + " / ".join(
                f"{_sh_names.get(_c, _c)} {_sh_dd[_c]:.2f}%"
                for _c in _sh_cum.columns))

    # ── 룰 P&L 귀속 표 (미시층 — 전체 기간) ──
    _rp = compute_rule_pnl_summary()
    if _rp.get("available"):
        st.markdown("##### ⚖️ 룰 P&L 귀속 (에피소드 단위)")
        _rp_rows = []
        for _r in _rp["rules"]:
            _rp_rows.append({
                "룰": _r["label"],
                "에피소드": _r["episodes"],
                "측정완료": _r["measured"],
                "30d 합(%p)": _r["sum_pnl_30"] if _r["measured"] else None,
                "90d 합(%p)": _r["sum_pnl_90"] if _r["measured"] else None,
                "표본": "OK" if _r["sample_ok"] else "⚠️ n<5",
            })
        st.dataframe(_sh_pd.DataFrame(_rp_rows), hide_index=True,
                     width='stretch')
        st.caption(f"※ {_rp['caption']} / WATCH 류는 횟수만 집계(unpriceable)")
    else:
        st.caption("룰 격발 기록 대기 중 — 첫 격발부터 에피소드가 쌓입니다.")

    # ── P29-K1: 룰 발동 대비 집행률 (분기 룰 재판 표 '집행' 열) ──
    from analyzers.execution_ledger import execution_rate_summary as _ers
    _ex_rows = _ers()
    if _ex_rows:
        st.markdown("##### 📋 집행 원장 — 룰 발동 대비 집행률 (P29-K1)")
        st.dataframe(_sh_pd.DataFrame([{
            "룰": _r["label"],
            "지시(BUY/SELL) 에피소드": _r["episodes"],
            "이행": _r["executed"],
            "미이행 확정(lapsed)": _r["lapsed"],
        } for _r in _ex_rows]), hide_index=True, width='stretch')
        st.caption("※ 이행 = 매칭 윈도(5영업일) 내 동일 방향 매매 기록 존재 — "
                   "수량 미검증(부분 집행도 인정) / 정보성 (자동 매매 연결 ❌)")

    # ── Phase 35: 포트폴리오 위험예산 + 룰 재심사 준비도 ──
    from analyzers.portfolio_risk_budget import (
        load_current_risk_budget as _load_prb,
        rule_review_readiness as _rule_ready,
    )
    _prb = _load_prb()
    st.markdown("##### 🧭 포트폴리오 위험예산 그림자 (Phase 35)")
    if _prb.get("available"):
        _exp = _prb["exposure"]
        _prb_cols = st.columns(7)
        for _col, _label, _key, _suffix in zip(
            _prb_cols,
            ("주식 β", "총노출", "나스닥 환산", "듀레이션", "금", "추세", "달러 탄약"),
            ("equity_beta", "gross", "nasdaq_equivalent_pct", "duration_yr",
             "gold_pct", "trend_pct", "cash_pct"),
            ("배", "배", "%", "년", "%", "%", "%"),
        ):
            _value = _exp.get(_key)
            _col.metric(_label, "—" if _value is None else f"{_value:g}{_suffix}")
        if _prb["ammo_observation"]["below_floor"]:
            st.warning(
                f"평시 탄약 {_prb['ammo_observation']['cash_pct']:.1f}% < "
                f"정보성 하한 {_prb['ammo_observation']['information_floor_pct']:.0f}%")
        _missing = _prb["policy"]["missing"]
        if _missing:
            _risk_names = {
                "max_equity_beta": "최대 주식 베타",
                "max_gross_exposure": "최대 총노출",
                "max_portfolio_mdd_pct": "허용 최대 낙폭",
                "max_nasdaq_equivalent_pct": "최대 나스닥 환산노출",
                "min_krw_emergency_months": "원화 비상자금 개월",
                "annual_net_contribution_krw": "연간 신규 적립",
                "annual_withdrawal_krw": "연간 인출",
            }
            st.info("사령관 위험헌법 미결 — "
                    + ", ".join(_risk_names.get(key, key) for key in _missing)
                    + ". 값을 추측하지 않으며 현재는 표시 전용입니다.")
        st.caption("정적 팩터 추정 · 매매 미연결. 정책 한도와 90일 관찰 관문 통과 전 "
                   "비중·밴드 변경 금지.")
    else:
        st.info(f"위험예산 계산 대기 — {_prb.get('reason', '데이터 없음')}")

    _ready = _rule_ready(
        _rp,
        shadow_observations=0 if _sh is None else len(_sh),
    )
    if _ready["rules"]:
        st.markdown("##### 🧹 룰 재심사 준비도")
        st.dataframe(_sh_pd.DataFrame([{
            "룰": row["label"],
            "그림자 관측": row["shadow_observations"],
            "측정 에피소드": row["measured_episodes"],
            "상태": row["state"],
            "결정": "미결(자동 폐기 금지)",
        } for row in _ready["rules"]]), hide_index=True, width='stretch')
        st.caption(
            f"심사 관문: 그림자 {_ready['min_shadow_observations']}관측 + "
            f"측정 {_ready['min_measured_episodes']}에피소드. "
            "관문 통과는 심사 가능을 뜻할 뿐 유지·폐기 자동 결론이 아닙니다.")
except Exception as _sh_e:
    st.warning(f"그림자 원장 로드 실패: {_sh_e}")
