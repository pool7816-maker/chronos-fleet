# ══════════════════════════════════════════════════════════════════════
# pages/04_trades.py  v4.4
#
# 크로노스 함대 — 매매 달력 + 투자 일지
#
# Tab 1: 📋 매매 입력 & 기록
#   - 매매 입력 폼 (01_dashboard 연동 자동 완성)
#   - 포트폴리오 매매 → 위성 매매 → 현금 입출금 순서
#   - 매매 기록 테이블 (날짜 범위 검색 포함)
#   - 현재 비중 역산 (trades 기반)
#   - 세금 계산 + TLH 게이지
#
# Tab 2: 📓 투자 일지
#   - 유형별 동적 PART 폼 (daily 8 PART, 나머지 6 PART)
#   - KIP(Key Insight Point) 태그 시스템
#   - 일지 목록: 유형/태그/날짜 필터 + 미리보기 컬럼
#   - 일지 편집/삭제: 유형/태그/날짜 필터
#
# 변경 이력:
#   v4.1  2026-04-08  gear_memo → action_log 연동
#   v4.2  2026-04-09  탭 구조 분리 + 투자일지 이전 + 현금/위성 섹션 추가
#   v4.31 2026-04-10  강제 탭 이동 시스템(Segmented Control) + 매매-일지 연동 최적화
#   v4.4  2026-04-13  PART 구조 폼 전면 교체 + body JSON 저장 + 검색 강화
# ══════════════════════════════════════════════════════════════════════

import streamlit as st
import sqlite3
import pandas as pd
import json
from datetime import date, timedelta
from database import (
    get_connection, kst_today, save_portfolio_holdings, save_action_log,
    save_trade, create_trade_group, mark_portfolio_snapshot_dirty,
    load_satellite_asset_metadata, upsert_satellite_asset_metadata,
    load_latest_strategy_policy_snapshot, save_dividend,
    load_active_deep_buy_ammo_cycle, save_deep_buy_ammo_cycle,
    add_deep_buy_ammo_event, close_deep_buy_ammo_cycle,
)
from config import (
    ADAPTIVE_GROWTH_POLICY, PORTFOLIO_TICKERS, TAX_RATE, TAX_DEDUCTION,
)
from analyzers.cash_accounting import build_live_cash_accounting_view
from analyzers.deep_buy_ammo import (
    build_ammo_snapshot,
    is_valid_portfolio_revision,
    verify_ammo_snapshot,
)
from analyzers.mutation_sync import (
    synchronize_policy_dependents,
    synchronize_portfolio_dependents,
)
from analyzers.user_constraints import (
    estimate_commission_usd,
    load_effective_user_constraints,
)
from strategy_registry import destination_strategic_tickers
from ui.cash_reconciliation_panel import render_cash_reconciliation_panel
from ui.console_components import render_page_link
from ui.input_governance import (
    parse_optional_iso_date,
    serialize_optional_iso_date,
)
from ui.satellite_metadata_state import metadata_widget_key
from satellite_taxonomy import (
    canonical_group_code,
    canonical_risk_tags,
    concentration_group_description,
    concentration_group_label,
    concentration_group_option_label,
    concentration_group_options,
    is_concentration_group_evidence,
    recommended_classification,
    risk_tag_label,
    risk_tag_option_label,
    risk_tag_options,
)
from strategy_registry import destination_strategic_tickers

# Phase 11: 투자일지/방송아카이브/리뷰결산 모두 pages/08_review_journal.py 로 이동.
# 관련 상수(BROADCAST_*, VERDICT_*, KIP_TAGS) 와 trade_journal/broadcast_log
# 테이블 보장 로직 모두 제거. 매매 입력 & 포트폴리오 현황 두 탭만 유지.

st.title("🧾 거래·현금 기록")
st.caption("실제 체결·현금 사건을 저장하는 원장입니다. 현재 비중과 밴드는 정본 포트폴리오 화면에서 확인하세요.")
render_page_link("pages/01_portfolio.py", label="포트폴리오 현황 열기", icon="💼")

# Phase 31-D: 페이지 rerun에서 DDL 금지. schema는 읽기 전용으로 확인한다.
from schema_migrations import inspect_schema
_schema = inspect_schema()
if not _schema.compatible:
    st.error(
        f"DB 스키마 업데이트 필요 "
        f"({_schema.current_version}/{_schema.expected_version}) — "
        "`python -X utf8 migrate_db.py --plan` 후 `--apply`를 실행하세요."
    )
    st.stop()

try:
    _live_accounting_view = build_live_cash_accounting_view()
except Exception:
    _live_accounting_view = {}
try:
    _latest_policy_snapshot = load_latest_strategy_policy_snapshot() or {}
except Exception:
    _latest_policy_snapshot = {}
try:
    _satellite_metadata_rows = load_satellite_asset_metadata()
except Exception:
    _satellite_metadata_rows = []
_satellite_metadata = {
    str(row.get("ticker") or "").upper(): row
    for row in _satellite_metadata_rows if row.get("ticker")
}
try:
    _execution_costs = dict(
        load_effective_user_constraints().get("execution_costs") or {})
except Exception:
    _execution_costs = {}

# 현재 화면은 원장 입력 하나만 권위가 있다. 이전 내부 포트폴리오 탭은
# pages/01_portfolio.py로, 일지는 pages/08_review_journal.py로 분리됐다.
is_tab1 = True
is_tab5 = False

# ── 토스트 알림: rerun 이후 다음 사이클에서 표시 ──
# st.toast()는 st.rerun() 직전에 호출하면 렌더 전에 페이지가 교체되어
# 표시되지 않으므로, session_state에 저장 후 다음 렌더에서 표시한다.
def _notify(msg: str, icon: str = "✅") -> None:
    """다음 rerun 후 화면에 토스트를 표시하도록 예약한다."""
    st.session_state["_pending_toast"] = {"msg": msg, "icon": icon}


def _bounded_date_default(value):
    """기존 미래값도 복구 화면을 열 수 있도록 KST 오늘로 임시 고정한다."""
    today = kst_today()
    if isinstance(value, date) and value > today:
        return today, True
    return value, False


def _render_satellite_recommendation(
    *,
    ticker: str,
    current_group: object,
    current_tags: list[object],
    recommendation: dict[str, object],
    group_widget_key: str,
    tag_widget_key: str,
    button_key: str,
) -> None:
    """추천을 저장값과 분리해 명시적으로 선택란에 불러온다."""
    recommended_group = canonical_group_code(recommendation.get("group"))
    if not recommended_group or is_concentration_group_evidence(current_group):
        return
    recommended_tags = canonical_risk_tags(
        recommendation.get("risk_tags") or [])
    tag_text = " · ".join(risk_tag_label(tag) for tag in recommended_tags) or "없음"
    st.info(
        f"{ticker} 분류 추천 · "
        f"{concentration_group_label(recommended_group)} / {tag_text}"
    )
    rationale = str(recommendation.get("rationale") or "").strip()
    if rationale:
        st.caption(f"추천 근거: {rationale}")
    source_label = str(recommendation.get("source_label") or "").strip()
    source_url = str(recommendation.get("source_url") or "").strip()
    if source_label and source_url:
        st.caption(f"공식 근거: [{source_label}]({source_url})")
    st.caption(
        "추천은 아직 확정값이 아닙니다. 아래 버튼으로 선택란에 불러온 뒤 "
        "내용을 확인하고 저장해야 반영됩니다."
    )
    if st.button("추천안을 선택란에 넣기", key=button_key):
        st.session_state[group_widget_key] = recommended_group
        st.session_state[tag_widget_key] = canonical_risk_tags(
            list(current_tags) + recommended_tags)
        st.rerun()


def _group_option_label(value: object, recommended_group: object) -> str:
    label = concentration_group_option_label(value)
    if (
        canonical_group_code(value)
        and canonical_group_code(value) == canonical_group_code(recommended_group)
    ):
        return f"⭐ 추천 · {label}"
    return label


def _risk_option_label(value: object, recommended_tags: list[object]) -> str:
    label = risk_tag_option_label(value)
    canonical_value = canonical_risk_tags([value])
    if canonical_value and canonical_value[0] in set(
        canonical_risk_tags(recommended_tags)
    ):
        return f"⭐ 추천 · {label}"
    return label


def _sync_portfolio_after_ledger_change(
    changed_date,
    *,
    executed_prices: dict[str, tuple[float, str | None]] | None = None,
) -> dict:
    """명시적 원장 변경 뒤 네트워크 없이 권위 보유를 즉시 다시 계산한다."""
    try:
        result = synchronize_portfolio_dependents(
            changed_date.isoformat()
            if hasattr(changed_date, "isoformat")
            else str(changed_date),
            executed_prices=executed_prices,
        )
    except Exception as exc:
        # 원 거래는 이미 원자 저장됐다. 파생 화면 갱신 실패를 거래 저장 실패로
        # 오인시키지 않고 dirty 상태와 다음 정기 수집의 복구 경로를 그대로 둔다.
        result = {"status": "failed", "error": str(exc)}
    finally:
        st.cache_data.clear()
    if result.get("status") != "complete":
        st.session_state["_pending_portfolio_sync_warning"] = (
            "거래 원장은 저장됐지만 포트폴리오·전환안 즉시 반영은 완료되지 않았습니다. "
            f"사유: {result.get('reason') or result.get('status') or 'failed'} · "
            "시스템 상태·복구에서 확인하거나 다음 정기 수집으로 복구하세요."
        )
    return result

if "_pending_toast" in st.session_state:
    _t = st.session_state.pop("_pending_toast")
    st.toast(_t["msg"], icon=_t["icon"])
if "_pending_portfolio_sync_warning" in st.session_state:
    st.warning(st.session_state.pop("_pending_portfolio_sync_warning"))
if "_pending_write_warning" in st.session_state:
    st.warning(st.session_state.pop("_pending_write_warning"))


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tab 1: 매매 입력 & 기록
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

if is_tab1:

    # ── 최신 원달러 환율 자동 조회 ──────────────────────────────────────
    # market_indicators 테이블에서 가장 최근 USD/KRW 값을 읽어 폼 기본값으로 사용
    _default_fx = 1400.0
    try:
        _fx_con = get_connection()
        _fx_row = _fx_con.execute(
            "SELECT value FROM market_indicators "
            "WHERE keyword='USD/KRW' AND date<=? ORDER BY date DESC LIMIT 1",
            (kst_today().isoformat(),),
        ).fetchone()
        if _fx_row and _fx_row[0]:
            _default_fx = round(float(_fx_row[0]), 0)
        _fx_con.close()
    except Exception:
        pass

    def _fx_for_date(d) -> float:
        """T4: 거래일(이하) USD/KRW 기준환율 — backdated 정확도. 없으면 최신(_default_fx)."""
        try:
            ds = d.isoformat() if hasattr(d, "isoformat") else str(d)
            _c = get_connection()
            _r = _c.execute(
                "SELECT value FROM market_indicators WHERE keyword='USD/KRW' AND date<=? "
                "ORDER BY date DESC LIMIT 1", (ds,)).fetchone()
            _c.close()
            if _r and _r[0]:
                return round(float(_r[0]), 0)
        except Exception:
            pass
        return _default_fx


    prefill = st.session_state.get("trade_prefill", {})
    if prefill:
        st.info(
            f"📡 대시보드 연동 — [{prefill.get('action')}] {prefill.get('ticker')} | "
            f"레짐: {prefill.get('regime_label')} | "
            f"VIX: {prefill.get('vix')} | QQQ MDD: {prefill.get('qqq_mdd')}"
        )

    # ══════════════════════════════════════════
    # ① 매매 입력 (포트폴리오 ETF)
    # ══════════════════════════════════════════

    st.subheader("➕ 포트폴리오 매매 입력")

    ACTIVE_TICKERS = [p["ticker"] for p in PORTFOLIO_TICKERS if p["weight"] > 0]
    ALL_TICKERS    = [p["ticker"] for p in PORTFOLIO_TICKERS]
    # 직접 입력 옵션 추가
    TICKER_OPTIONS = ALL_TICKERS + ["✏️ 직접 입력"]

    TRADE_TYPE_OPTIONS = [
        "선택 (필수)",
        "신규투자 — 입금한 돈 운용 (INVEST)",
        "비중조절 — 기존 자산 간 이동 (REBAL)",
        "종목교체 — 역할 동일 종목 변경 (REPLACE)",
    ]
    TRADE_TYPE_MAP = {
        "신규투자 — 입금한 돈 운용 (INVEST)": "INVEST",
        "비중조절 — 기존 자산 간 이동 (REBAL)": "REBAL",
        "종목교체 — 역할 동일 종목 변경 (REPLACE)": "REPLACE",
    }
    trade_type = st.selectbox("매매 유형 (필수)", TRADE_TYPE_OPTIONS)

    # 신규투자 선택 시만 즉시 표시 (form 밖이므로 선택 즉시 반응)
    is_new_deposit = False
    if trade_type == "신규투자 — 입금한 돈 운용 (INVEST)":
        is_new_deposit = st.checkbox(
            "💰 이 매수가 외부 신규 입금 자금입니다 (BM 미러링용 현금입금 자동 생성)",
            value=True,
            help="체크 시 별도 현금 입금 기록 없이 BM이 자동으로 같은 금액을 매수합니다. "
                 "기존 SGOV/현금 재배치라면 체크 해제.",
        )

    # T4: 매매일은 폼 밖 — 날짜 바꾸면 환율 기본값이 거래일 기준으로 자동 갱신
    trade_date = st.date_input(
        "매매일", value=kst_today(), max_value=kst_today(),
        key="trade_date_main")
    _fx_main = _fx_for_date(trade_date)
    with st.form("form_trade"):
        col1, col2, col3 = st.columns(3)

        with col1:
            st.caption(f"📅 {trade_date} · 환율 기본값 {_fx_main:,.0f}원/$ (거래일 기준, 수정 가능)")

            default_ticker = prefill.get("ticker", ACTIVE_TICKERS[0])
            if default_ticker not in ALL_TICKERS:
                default_ticker = ACTIVE_TICKERS[0]
            ticker_select = st.selectbox(
                "티커",
                TICKER_OPTIONS,
                index=ALL_TICKERS.index(default_ticker) if default_ticker in ALL_TICKERS else 0
            )

        with col2:
            default_action = prefill.get("action", "BUY")
            action = st.selectbox(
                "매수/매도",
                ["BUY", "SELL"],
                index=0 if default_action == "BUY" else 1
            )
            quantity = st.number_input("수량 (주)", min_value=0.0, step=1.0, value=0.0)

        with col3:
            price_usd = st.number_input("체결가 (USD)", min_value=0.0, step=0.01, value=0.0)
            fx_rate   = st.number_input("환율 (원/달러)", min_value=0.0, step=1.0,
                                        value=_fx_main, key=f"fx_main_{trade_date.isoformat()}")
            actual_fee_usd = st.number_input(
                "실제 수수료 (USD, 0이면 설정값 추정)", min_value=0.0,
                step=0.01, value=0.0, key="main_actual_fee_usd")

        # 직접 입력 처리
        ticker_custom = ""
        if ticker_select == "✏️ 직접 입력":
            ticker_custom = st.text_input("티커 직접 입력 (예: AAPL, AVDV)")

        amount_krw = quantity * price_usd * fx_rate
        estimated_fee_usd = (
            actual_fee_usd if actual_fee_usd > 0
            else estimate_commission_usd(quantity * price_usd, _execution_costs)
        )
        st.markdown(
            f"**체결금액: {amount_krw:,.0f}원 · 반영 수수료 ${estimated_fee_usd:,.2f}**")

        memo = st.text_input(
            "메모",
            value=prefill.get("regime_label", "") + (
                f" | VIX:{prefill.get('vix')} MDD:{prefill.get('qqq_mdd')}"
                if prefill else ""
            )
        )

        submitted = st.form_submit_button("💾 매매 저장")
        if submitted:
            final_ticker = ticker_custom.strip().upper() if ticker_select == "✏️ 직접 입력" else ticker_select
            if not final_ticker:
                st.error("티커를 입력해주세요.")
            elif quantity <= 0 or price_usd <= 0:
                st.error("수량과 체결가를 입력해주세요.")
            elif trade_type == "선택 (필수)":
                st.error("매매 유형을 선택해주세요.")
            else:
                type_tag = TRADE_TYPE_MAP.get(trade_type, "")
                final_memo = f"[{type_tag}] {memo}".strip() if type_tag else memo
                con = get_connection()
                try:
                    # F: 주식 본거래 + 자동현금(+신규입금)을 한 그룹으로 원자 저장
                    _d = trade_date.isoformat()
                    cash_action = "SELL" if action == "BUY" else "BUY"
                    gross_usd = quantity * price_usd
                    fee_usd = estimated_fee_usd
                    cash_qty_usd = (
                        gross_usd + fee_usd if action == "BUY"
                        else max(0.0, gross_usd - fee_usd)
                    )
                    cash_amount_krw = cash_qty_usd * fx_rate
                    fee_label = "실제" if actual_fee_usd > 0 else "설정값 추정"
                    _legs = [
                        {"date": _d, "ticker": final_ticker, "action": action,
                         "quantity": quantity, "price": price_usd,
                         "amount_krw": amount_krw, "memo": final_memo, "leg_type": "ASSET"},
                        {"date": _d, "ticker": "CASH", "action": cash_action,
                         "quantity": cash_qty_usd, "price": 1.0,
                         "amount_krw": cash_amount_krw,
                         "memo": (f"[자동현금동기화] {final_ticker} {action} ({type_tag}) "
                                  f"| 수수료 ${fee_usd:.2f} ({fee_label})"),
                         "leg_type": "AUTO_CASH"},
                    ]
                    # 신규 입금 체크 시 → 외부 현금흐름(EXTERNAL_CASH, TWR 입출금)
                    if is_new_deposit and action == "BUY":
                        _legs.append(
                            {"date": _d, "ticker": "CASH", "action": "BUY",
                             "quantity": cash_qty_usd, "price": 1.0,
                              "amount_krw": cash_amount_krw,
                             "memo": f"[현금]입금 | 신규투자 자동생성 ({final_ticker} {quantity}주)",
                             "leg_type": "EXTERNAL_CASH"})
                    create_trade_group(con, _legs)

                    # Phase A: 거래 변경 → 권위 스냅샷 dirty (같은 트랜잭션 — 롤백 동반)
                    mark_portfolio_snapshot_dirty(con=con)
                    con.commit()
                except Exception as _e:
                    con.rollback()
                    st.error(f"❌ 저장 실패 (롤백됨): {_e}")
                    con.close()
                    st.stop()
                finally:
                    con.close()

                _portfolio_sync = _sync_portfolio_after_ledger_change(
                    trade_date,
                    executed_prices={final_ticker: (price_usd, trade_date.isoformat())},
                )
                _sync_suffix = (
                    " · 포트폴리오 즉시 반영"
                    if _portfolio_sync.get("status") == "complete"
                    else " · 포트폴리오 반영 대기"
                )

                if prefill:
                    gear_memo = prefill.get("gear_memo", memo)
                    action_log_saved = save_action_log(
                        trade_date.isoformat(),
                        f"{action} {final_ticker}",
                        executed=1,
                        memo=gear_memo
                    )
                    if not action_log_saved:
                        st.session_state["_pending_write_warning"] = (
                            "거래는 저장됐지만 전술 이행 로그는 저장되지 않았습니다. "
                            "시스템 상태·복구에서 DB 상태를 확인하세요."
                        )
                    st.session_state.pop("trade_prefill", None)
                    _notify(
                        f"✅ 저장 완료 + 기어 업데이트: {action} {final_ticker} "
                        f"{quantity}주 @ ${price_usd}{_sync_suffix}", icon="✅")
                else:
                    _notify(
                        f"✅ 저장 완료: {action} {final_ticker} {quantity}주 "
                        f"@ ${price_usd} ({trade_date}){_sync_suffix}", icon="✅")
                st.rerun()

    st.markdown("---")

    # ══════════════════════════════════════════
    # ② 위성 계좌 매매
    # ══════════════════════════════════════════

    st.subheader("🛸 위성 매매")
    st.caption(
        "위성은 QQQM과 상태별 통합 성장 버킷을 1:1로 공유합니다. "
        "별도 총량 상한은 없고 개별 2%·동일 집중그룹 4%를 적용합니다. "
        "기업 적합성은 별도 평가 시스템에서 확인합니다.")
    st.caption(
        "분류 방법: 매출·이익을 가장 크게 움직이는 산업 하나를 주 집중그룹으로 "
        "고르고, 여러 사업·지역·시장 위험은 보조 태그로 남깁니다.")
    # PHASE30-T1 — 위성 1등 원칙 체크 (정성 2줄, 입력 강제 아님 — 메모 기록 권장)
    st.caption("🥇 편입 전 체크: ① 그 테마의 **대장(1등)**인가 — 아니라면 왜 차선인가? "
               "② 유동성·수수료·추적 구조는 확인했는가? → 답을 매수 메모에 한 줄 기록")

    sat_date = st.date_input(
        "날짜", value=kst_today(), max_value=kst_today(),
        key="sat_date")    # T4: 폼 밖
    sat_ticker = st.text_input(
        "위성 티커 (예: CRWD, ISRG, BTC)", key="sat_ticker").strip().upper()
    _existing_sat_meta = _satellite_metadata.get(sat_ticker) or {}
    _sat_recommended = recommended_classification(sat_ticker)
    _sat_group_default = canonical_group_code(
        _existing_sat_meta.get("concentration_group"))
    _sat_tag_default = canonical_risk_tags(
        _existing_sat_meta.get("risk_exposure_tags") or [])
    _sat_group_widget_key = metadata_widget_key("sat_group", sat_ticker, _existing_sat_meta)
    _sat_tag_widget_key = metadata_widget_key("sat_tags", sat_ticker, _existing_sat_meta)
    if sat_ticker:
        _render_satellite_recommendation(
            ticker=sat_ticker,
            current_group=_sat_group_default,
            current_tags=_sat_tag_default,
            recommendation=_sat_recommended,
            group_widget_key=_sat_group_widget_key,
            tag_widget_key=_sat_tag_widget_key,
            button_key=f"sat_apply_recommendation_{sat_ticker}",
        )
    _sat_group_options = concentration_group_options(
        _existing_sat_meta.get("concentration_group"),
        _sat_recommended.get("group"),
    )
    _sat_tag_options = risk_tag_options(
        _existing_sat_meta.get("risk_exposure_tags") or [],
        _sat_recommended.get("risk_tags") or [],
    )
    _sat_asof_default, _sat_asof_legacy = parse_optional_iso_date(
        _existing_sat_meta.get("external_evaluation_asof"))
    _sat_asof_default, _sat_asof_was_future = _bounded_date_default(
        _sat_asof_default)
    _fx_sat = _fx_for_date(sat_date)
    with st.form("form_satellite"):
        col1, col2, col3 = st.columns(3)
        with col1:
            st.caption(f"📅 {sat_date} · 환율 기본값 {_fx_sat:,.0f}원/$ (거래일 기준)")
            sat_group = st.selectbox(
                "1) 주 집중그룹 · 하나 선택 · 4% 판정",
                options=_sat_group_options,
                index=_sat_group_options.index(_sat_group_default),
                format_func=lambda value: _group_option_label(
                    value, _sat_recommended.get("group")),
                key=_sat_group_widget_key,
                help=(
                    "동일 집중그룹 4% 계산에 사용하는 하나의 표준 산업군입니다. "
                    "여러 사업이 있어도 주 수익원 하나를 고릅니다."
                ))
            st.caption(f"선택 설명: {concentration_group_description(sat_group)}")
            if not is_concentration_group_evidence(sat_group):
                st.warning(
                    "집중그룹 확인 전 상태입니다. 실제 체결은 저장되지만 4% 한도 "
                    "검사와 신규 매수 판정은 완료되지 않습니다."
                )
            sat_risk_tags = st.multiselect(
                "2) 겹치는 위험 노출 · 복수 선택 · 설명용",
                options=_sat_tag_options,
                default=_sat_tag_default,
                format_func=lambda value: _risk_option_label(
                    value, list(_sat_recommended.get("risk_tags") or [])),
                key=_sat_tag_widget_key,
                help=(
                    "주 집중그룹과 별개인 보조 노출입니다. 사업·수요·지역·시장 위험 "
                    "중 실제로 중요한 것만 여러 개 고릅니다."
                ))
            st.caption("위험 태그는 4% 집중그룹을 대신하거나 별도 한도를 만들지 않습니다.")
        with col2:
            sat_action   = st.selectbox("매수/매도", ["BUY", "SELL"], key="sat_action")
            sat_quantity = st.number_input("수량", min_value=0.0, step=0.01, value=0.0, key="sat_qty")
            sat_eval_ref = st.text_input(
                "외부 기업평가 문서·ID (선택)",
                value=str(_existing_sat_meta.get("external_evaluation_ref") or ""),
                key=metadata_widget_key("sat_eval_ref", sat_ticker, _existing_sat_meta))
            sat_eval_asof_date = st.date_input(
                "외부 평가 기준일 (선택)",
                value=_sat_asof_default,
                max_value=kst_today(),
                key=metadata_widget_key("sat_eval_asof", sat_ticker, _existing_sat_meta))
            if _sat_asof_was_future:
                st.warning(
                    "기존 외부 평가 기준일이 미래여서 KST 오늘로 임시 표시했습니다. "
                    "저장하면 선택한 정상 날짜로 교정됩니다.")
            if _sat_asof_legacy:
                st.caption(
                    f"기존 비표준 값 `{_sat_asof_legacy}`을 보존 중입니다. "
                    "날짜를 선택하면 ISO 기준일로 표준화합니다.")
        with col3:
            sat_price = st.number_input("체결가 (USD)", min_value=0.0, step=0.01, value=0.0, key="sat_price")
            sat_fx    = st.number_input("환율", min_value=0.0, step=1.0,
                                        value=_fx_sat, key=f"sat_fx_{sat_date.isoformat()}")
            sat_actual_fee_usd = st.number_input(
                "실제 수수료 (USD, 0이면 설정값 추정)", min_value=0.0,
                step=0.01, value=0.0, key="sat_actual_fee_usd")
            sat_memo  = st.text_input("메모", key="sat_memo")

        sat_amount_krw = sat_quantity * sat_price * sat_fx
        sat_fee_usd = (
            sat_actual_fee_usd if sat_actual_fee_usd > 0
            else estimate_commission_usd(sat_quantity * sat_price, _execution_costs)
        )
        st.markdown(
            f"**체결금액: {sat_amount_krw:,.0f}원 · 반영 수수료 ${sat_fee_usd:,.2f}**")
        st.caption(
            "체결과 현재 선택한 분류를 함께 저장합니다. 추천안을 불러오기만 한 "
            "상태에서는 DB가 바뀌지 않습니다."
        )

        submitted_sat = st.form_submit_button("💾 위성 매매·선택한 분류 저장")
        if submitted_sat:
            if not sat_ticker:
                st.error("티커를 입력해주세요.")
            elif sat_quantity <= 0 or sat_price <= 0:
                st.error("수량과 체결가를 입력해주세요.")
            else:
                con = get_connection()
                sat_clean_ticker = sat_ticker
                sat_cash_action  = "SELL" if sat_action == "BUY" else "BUY"
                sat_gross_usd = sat_quantity * sat_price
                sat_cash_qty_usd = (
                    sat_gross_usd + sat_fee_usd if sat_action == "BUY"
                    else max(0.0, sat_gross_usd - sat_fee_usd)
                )
                sat_cash_amount_krw = sat_cash_qty_usd * sat_fx
                _sd = sat_date.isoformat()
                try:
                    # 실제 체결은 분류 미완료·정책 이탈이어도 원장에 반드시 저장한다.
                    upsert_satellite_asset_metadata(
                        con,
                        ticker=sat_clean_ticker,
                        concentration_group=sat_group,
                        risk_exposure_tags=sat_risk_tags,
                        external_evaluation_ref=sat_eval_ref,
                        external_evaluation_asof=serialize_optional_iso_date(
                            sat_eval_asof_date, _sat_asof_legacy),
                        change_note=f"거래 기록 {sat_action} {_sd}",
                    )
                    fee_label = "실제" if sat_actual_fee_usd > 0 else "설정값 추정"
                    # F: 위성 매매 + 수수료 반영 자동현금을 한 그룹으로 원자 저장
                    create_trade_group(con, [
                        {"date": _sd, "ticker": sat_clean_ticker, "action": sat_action,
                         "quantity": sat_quantity, "price": sat_price,
                         "amount_krw": sat_amount_krw, "memo": f"[SATELLITE] {sat_memo}",
                         "leg_type": "ASSET"},
                        {"date": _sd, "ticker": "CASH", "action": sat_cash_action,
                         "quantity": sat_cash_qty_usd, "price": 1.0,
                         "amount_krw": sat_cash_amount_krw,
                         "memo": (f"[자동현금동기화] 위성({sat_clean_ticker}) {sat_action} "
                                  f"| 수수료 ${sat_fee_usd:.2f} ({fee_label})"),
                         "leg_type": "AUTO_CASH"}])
                    mark_portfolio_snapshot_dirty(con=con)   # Phase A
                    con.commit()
                except Exception as exc:
                    con.rollback()
                    st.error(f"❌ 위성 거래 저장 실패 (롤백됨): {exc}")
                    st.stop()
                finally:
                    con.close()
                _portfolio_sync = _sync_portfolio_after_ledger_change(
                    sat_date,
                    executed_prices={sat_clean_ticker: (sat_price, sat_date.isoformat())},
                )
                _sync_suffix = (
                    " · 포트폴리오 즉시 반영"
                    if _portfolio_sync.get("status") == "complete"
                    else " · 포트폴리오 반영 대기"
                )
                suffix = (
                    "" if is_concentration_group_evidence(sat_group)
                    else " · 집중그룹 확인 필요"
                )
                _notify(
                    f"✅ 위성 매매 저장: {sat_action} {sat_ticker} {sat_quantity}주 "
                    f"@ ${sat_price}{suffix}{_sync_suffix}", icon="✅")
                st.rerun()

    with st.expander("🏷️ 위성 집중그룹·외부 평가 참조 관리"):
        st.caption(
            "기존 위성의 주 집중그룹을 한 번 확인하면 이후 동일 테마 4%를 자동 "
            "검사합니다. 기업 분석 내용은 가져오지 않고 문서 위치만 선택적으로 저장합니다.")
        _metadata_ticker_set = set(_satellite_metadata)
        _accounting_weights = {
            str(key).upper(): float(value)
            for key, value in (
                ((_live_accounting_view.get("accounting") or {}).get(
                    "weights_pct") or {}).items()
            )
        }
        _strategic_tickers = destination_strategic_tickers()
        # 마이그레이션은 명시적인 [SATELLITE] 거래만 보수적으로 시드한다.
        # 현재 보유 중이지만 과거 메모가 없는 종목도 가짜 거래 없이 분류할 수 있어야 한다.
        _metadata_ticker_set.update(
            ticker for ticker, weight in _accounting_weights.items()
            if weight > 1e-9 and ticker not in _strategic_tickers
        )
        _metadata_tickers = sorted(_metadata_ticker_set)
        if not _metadata_tickers:
            st.info("등록된 위성이 없습니다. 첫 위성 거래를 기록하면 자동 등록됩니다.")
        else:
            _edit_ticker = st.selectbox(
                "분류할 위성", _metadata_tickers, key="sat_meta_edit_ticker")
            _edit_meta = _satellite_metadata.get(_edit_ticker) or {}
            _edit_recommended = recommended_classification(_edit_ticker)
            _edit_group_default = canonical_group_code(
                _edit_meta.get("concentration_group"))
            _edit_tag_default = canonical_risk_tags(
                _edit_meta.get("risk_exposure_tags") or [])
            _edit_group_widget_key = metadata_widget_key("sat_meta_group", _edit_ticker, _edit_meta)
            _edit_tag_widget_key = metadata_widget_key("sat_meta_tags", _edit_ticker, _edit_meta)
            _render_satellite_recommendation(
                ticker=_edit_ticker,
                current_group=_edit_group_default,
                current_tags=_edit_tag_default,
                recommendation=_edit_recommended,
                group_widget_key=_edit_group_widget_key,
                tag_widget_key=_edit_tag_widget_key,
                button_key=f"sat_meta_apply_recommendation_{_edit_ticker}",
            )
            _edit_group_options = concentration_group_options(
                _edit_meta.get("concentration_group"),
                _edit_recommended.get("group"),
            )
            _edit_tag_options = risk_tag_options(
                _edit_meta.get("risk_exposure_tags") or [],
                _edit_recommended.get("risk_tags") or [],
            )
            _edit_asof_default, _edit_asof_legacy = parse_optional_iso_date(
                _edit_meta.get("external_evaluation_asof"))
            _edit_asof_default, _edit_asof_was_future = _bounded_date_default(
                _edit_asof_default)
            with st.form("form_satellite_metadata"):
                _mc1, _mc2 = st.columns(2)
                with _mc1:
                    _edit_group = st.selectbox(
                        "1) 주 집중그룹 · 하나 선택 · 4% 판정",
                        options=_edit_group_options,
                        index=_edit_group_options.index(_edit_group_default),
                        format_func=lambda value: _group_option_label(
                            value, _edit_recommended.get("group")),
                        key=_edit_group_widget_key,
                    )
                    st.caption(
                        f"선택 설명: {concentration_group_description(_edit_group)}")
                    if not is_concentration_group_evidence(_edit_group):
                        st.warning(
                            "실제 산업군을 선택해야 동일 집중그룹 4% 검사가 완료됩니다."
                        )
                    _edit_tags = st.multiselect(
                        "2) 겹치는 위험 노출 · 복수 선택 · 설명용",
                        options=_edit_tag_options,
                        default=_edit_tag_default,
                        format_func=lambda value: _risk_option_label(
                            value, list(_edit_recommended.get("risk_tags") or [])),
                        key=_edit_tag_widget_key,
                    )
                    st.caption(
                        "태그는 보조 노출이며 주 집중그룹과 4% 한도를 대신하지 않습니다."
                    )
                with _mc2:
                    _edit_ref = st.text_input(
                        "외부 기업평가 문서·ID", value=str(
                            _edit_meta.get("external_evaluation_ref") or ""),
                        key=metadata_widget_key("sat_meta_ref", _edit_ticker, _edit_meta))
                    _edit_asof_date = st.date_input(
                        "외부 평가 기준일 (선택)", value=_edit_asof_default,
                        max_value=kst_today(),
                        key=metadata_widget_key("sat_meta_asof", _edit_ticker, _edit_meta))
                    if _edit_asof_was_future:
                        st.warning(
                            "기존 외부 평가 기준일이 미래여서 KST 오늘로 임시 표시했습니다. "
                            "저장하면 선택한 정상 날짜로 교정됩니다.")
                    if _edit_asof_legacy:
                        st.caption(
                            f"기존 비표준 값 `{_edit_asof_legacy}`을 보존 중입니다. "
                            "날짜를 선택하면 ISO 기준일로 표준화합니다.")
                if st.form_submit_button("💾 위성 분류 저장"):
                    con = get_connection()
                    try:
                        upsert_satellite_asset_metadata(
                            con,
                            ticker=_edit_ticker,
                            concentration_group=_edit_group,
                            risk_exposure_tags=_edit_tags,
                            external_evaluation_ref=_edit_ref,
                            external_evaluation_asof=serialize_optional_iso_date(
                                _edit_asof_date, _edit_asof_legacy),
                            change_note="거래·현금 기록 화면에서 분류 수정",
                        )
                        con.commit()
                    except Exception as exc:
                        con.rollback()
                        st.error(f"❌ 위성 분류 저장 실패: {exc}")
                        st.stop()
                    finally:
                        con.close()
                    st.cache_data.clear()
                    metadata_sync = synchronize_policy_dependents()
                    if metadata_sync["status"] != "complete":
                        st.session_state["_pending_portfolio_sync_warning"] = (
                            "위성 분류는 저장됐지만 통합 성장 버킷·전환안 갱신은 "
                            f"완료되지 않았습니다: {metadata_sync['reason']}"
                        )
                    _notify(f"✅ {_edit_ticker} 위성 분류 저장 완료")
                    st.rerun()

    st.markdown("---")

    # ══════════════════════════════════════════
    # ③ 현금 입출금
    # ══════════════════════════════════════════

    st.subheader("💵 현금 입출금")
    st.caption(
        "계좌 밖↔계좌 안의 실제 자금 이동만 기록합니다. "
        "달러 매매만 있었다면 자산 매매의 자동현금에 이미 반영되므로 "
        "여기에 다시 입력하지 않습니다."
    )
    _cash_reconciliation_view = render_cash_reconciliation_panel(
        key_prefix="trades", heading=False, show_summary=True)

    cash_date = st.date_input(
        "날짜", value=kst_today(), max_value=kst_today(),
        key="cash_date")  # T4: 폼 밖
    _fx_cash = _fx_for_date(cash_date)
    with st.form("form_cash"):
        col1, col2, col3 = st.columns(3)
        with col1:
            st.caption(f"📅 {cash_date} · 환율 기본값 {_fx_cash:,.0f}원/$ (거래일 기준)")
            cash_type = st.selectbox(
                "유형", ["계좌 외부에서 입금 후 달러 환전", "달러 매도 후 계좌 외부로 출금"])
        with col2:
            cash_amount_krw = st.number_input(
                "원화 금액 (원)", min_value=0, step=10000, value=0)
            cash_fx = st.number_input(
                "환율", min_value=0.0, step=1.0,
                value=_fx_cash, key=f"cash_fx_{cash_date.isoformat()}")
        with col3:
            cash_amount_usd = st.number_input(
                "달러 금액 (USD)", min_value=0.0, step=1.0, value=0.0)
            cash_memo = st.text_input("메모", key="cash_memo")

        submitted_cash = st.form_submit_button("💾 현금 기록 저장")
        if submitted_cash:
            if cash_amount_krw == 0 and cash_amount_usd == 0:
                st.error("금액을 입력해주세요.")
            elif cash_fx <= 0:
                st.error("환율은 0보다 커야 합니다.")
            elif (
                cash_amount_krw > 0
                and cash_amount_usd > 0
                and abs(cash_amount_krw / cash_fx - cash_amount_usd)
                > max(0.01, cash_amount_usd * 0.01)
            ):
                st.error(
                    "원화·달러 금액이 입력 환율 기준으로 1% 이상 다릅니다. "
                    "한 금액만 입력하거나 실제 환전 결과와 환율을 맞추세요."
                )
            else:
                # 원화 금액 우선, 없으면 달러×환율
                krw_val = cash_amount_krw if cash_amount_krw > 0 else cash_amount_usd * cash_fx
                usd_val = cash_amount_usd if cash_amount_usd > 0 else cash_amount_krw / cash_fx
                action_cash = "BUY" if "입금" in cash_type else "SELL"
                con = get_connection()
                try:
                    # 순수 입출금 = 외부 현금흐름(EXTERNAL_CASH) — TWR이 입출금으로 인식
                    create_trade_group(con, [
                        {"date": cash_date.isoformat(), "ticker": "CASH",
                         "action": action_cash, "quantity": usd_val, "price": 1.0,
                         "amount_krw": krw_val, "memo": f"[현금] {cash_type} | {cash_memo}",
                         "leg_type": "EXTERNAL_CASH"}])
                    mark_portfolio_snapshot_dirty(con=con)
                    con.commit()
                except Exception as exc:
                    con.rollback()
                    st.error(f"❌ 현금 기록 저장 실패 (롤백됨): {exc}")
                    st.stop()
                finally:
                    con.close()
                _portfolio_sync = _sync_portfolio_after_ledger_change(cash_date)
                _sync_suffix = (
                    " · 포트폴리오 즉시 반영"
                    if _portfolio_sync.get("status") == "complete"
                    else " · 포트폴리오 반영 대기"
                )
                _notify(
                    f"✅ 현금 기록 완료: {cash_type} {krw_val:,.0f}원{_sync_suffix}",
                    icon="✅")
                st.rerun()

    with st.expander("💸 배당·분배금 입금 기록", expanded=False):
        st.caption(
            "배당은 외부 신규자금이 아닌 계좌 성과로 기록합니다. "
            "저장 후 CASH 원장·포트폴리오·ASK에 즉시 반영됩니다."
        )
        with st.form("form_dividend"):
            dv1, dv2, dv3 = st.columns(3)
            dv_date = dv1.date_input(
                "입금일", value=kst_today(), max_value=kst_today(),
                key="dividend_date")
            dv_ticker = dv2.text_input("배당 원천 티커", key="dividend_ticker")
            dv_amount = dv3.number_input(
                "실수령 금액 (USD)", min_value=0.0, step=0.01,
                value=0.0, format="%.2f", key="dividend_amount")
            dv_fx = st.number_input(
                "입금일 환율", min_value=0.01, step=1.0,
                value=_fx_for_date(dv_date), key=f"dividend_fx_{dv_date.isoformat()}")
            dv_memo = st.text_input("메모 (선택)", key="dividend_memo")
            submitted_dividend = st.form_submit_button("💾 배당 입금 저장")
        if submitted_dividend:
            clean_ticker = dv_ticker.strip().upper()
            if not clean_ticker:
                st.error("배당 원천 티커를 입력하세요.")
            elif dv_amount <= 0:
                st.error("실수령 금액을 입력하세요.")
            elif not save_dividend(
                dv_date.isoformat(), clean_ticker, dv_amount, dv_fx, dv_memo
            ):
                st.error("배당 입금 저장에 실패했습니다. 기존 원장은 보존됩니다.")
            else:
                sync = _sync_portfolio_after_ledger_change(dv_date)
                suffix = (
                    " · 포트폴리오 즉시 반영"
                    if sync.get("status") == "complete" else " · 파생 화면 반영 대기"
                )
                _notify(
                    f"✅ 배당 입금 저장: {clean_ticker} ${dv_amount:,.2f}{suffix}",
                    icon="✅",
                )
                st.rerun()

    with st.expander("🎯 딥바이 고정 탄약 사이클 · v2", expanded=False):
        st.caption(
            "교전 승인 시점의 검증된 CASH_EQUIV와 같은 canonical plan에서 "
            "승인된 방어자산 매도 순대금만 최초 탄약으로 고정합니다. "
            "사용 가능 USD는 CASH_EQUIV에 이미 포함되므로 두 번 더하지 않습니다."
        )
        _active_ammo = load_active_deep_buy_ammo_cycle()
        if _active_ammo:
            _ammo_verified = verify_ammo_snapshot(_active_ammo)
            _active_revision_valid = is_valid_portfolio_revision(
                _active_ammo.get("portfolio_revision"))
            _am = st.columns(4)
            _am[0].metric("최초 고정 탄약", f"${float(_active_ammo['initial_ammo_usd']):,.2f}")
            _am[1].metric("CASH_EQUIV", f"${float(_active_ammo['cash_equiv_usd']):,.2f}")
            _am[2].metric("승인 매도 순대금", f"${float(_active_ammo['defensive_sale_net_usd']):,.2f}")
            _am[3].metric("보충 탄약(별도)", f"${float(_active_ammo.get('supplemental_ammo_usd') or 0):,.2f}")
            st.write(
                f"`{_active_ammo['cycle_id']}` · 기준 {_active_ammo['as_of_date']} · "
                f"해시 `{_active_ammo['snapshot_hash'][:16]}…` · "
                f"{_ammo_verified['status']}"
            )
            st.caption(
                "SCOUT 40%·MAIN1 30%·MAIN2 30%는 이 최초 분모를 계속 씁니다. "
                "보충 탄약은 최초 분모를 키우지 않으며 별도 승인 근거로만 남습니다."
            )
            if not _active_revision_valid:
                st.error(
                    "기존 탄약 사이클의 포트폴리오 revision 근거가 없어 현재 수량 "
                    "권위로 사용할 수 없습니다. 이 사이클을 종료한 뒤 최신 권위 "
                    "포트폴리오로 탄약 사이클을 다시 승인하세요."
                )
            elif not _ammo_verified["valid"]:
                st.error(
                    "기존 탄약 사이클의 무결성 검증에 실패했습니다. 이 사이클을 "
                    "종료한 뒤 최신 근거로 다시 승인하세요."
                )
            with st.form("form_deep_buy_supplement"):
                _sup1, _sup2, _sup3 = st.columns(3)
                _sup_amount = _sup1.number_input(
                    "보충 탄약 (USD)", min_value=0.0, step=10.0,
                    value=0.0, format="%.2f")
                # input-governance: allow-free-text — 외부 canonical 계획 식별자.
                _sup_plan_id = _sup2.text_input("canonical plan_id (선택)")
                # input-governance: allow-free-text — 외부 canonical 계획 해시.
                _sup_plan_hash = _sup3.text_input("canonical plan_hash (선택)")
                _sup_approved = st.checkbox(
                    "보충 탄약을 최초 40·30·30 분모와 분리해 기록함을 승인")
                _sup_submit = st.form_submit_button("➕ 보충 탄약 기록")
            if _sup_submit:
                if not _ammo_verified["valid"]:
                    st.error("무효한 기존 사이클에는 보충 탄약을 추가할 수 없습니다.")
                elif _sup_amount <= 0:
                    st.error("보충 탄약 금액을 입력하세요.")
                elif bool(_sup_plan_id.strip()) != bool(_sup_plan_hash.strip()):
                    st.error("plan_id와 plan_hash는 함께 입력해야 합니다.")
                elif not _sup_approved:
                    st.error("분리 기록 승인을 확인하세요.")
                else:
                    con = get_connection()
                    try:
                        add_deep_buy_ammo_event(
                            con, cycle_id=_active_ammo["cycle_id"],
                            event_type="SUPPLEMENTAL_AMMO",
                            amount_usd=_sup_amount,
                            source_plan_id=_sup_plan_id,
                            source_plan_hash=_sup_plan_hash,
                            evidence={"approved_in": "trades_ui"},
                        )
                        con.commit()
                    except Exception as exc:
                        con.rollback()
                        st.error(f"보충 탄약 기록 실패: {exc}")
                        st.stop()
                    finally:
                        con.close()
                    _notify("보충 탄약을 최초 분모와 분리해 기록했습니다.")
                    st.rerun()

            with st.form("form_deep_buy_cycle_close"):
                _close_reason = st.selectbox("사이클 종료 사유", (
                    "CYCLE_COMPLETED", "CYCLE_CANCELLED", "POLICY_RESET"))
                _close_confirm = st.checkbox("활성 탄약 사이클 종료를 확인")
                _close_submit = st.form_submit_button("🔒 사이클 종료")
            if _close_submit:
                if not _close_confirm:
                    st.error("사이클 종료를 확인하세요.")
                else:
                    con = get_connection()
                    try:
                        closed = close_deep_buy_ammo_cycle(
                            con, cycle_id=_active_ammo["cycle_id"],
                            reason=_close_reason)
                        con.commit()
                    except Exception as exc:
                        con.rollback()
                        st.error(f"사이클 종료 실패: {exc}")
                        st.stop()
                    finally:
                        con.close()
                    if closed:
                        _notify("딥바이 탄약 사이클을 종료했습니다.")
                        st.rerun()
                    st.error("활성 사이클을 종료하지 못했습니다.")
        else:
            _cash_equiv = (_live_accounting_view.get("cash_equiv") or {})
            _cash_status = (_live_accounting_view.get("status") or {})
            _portfolio_evidence = (_live_accounting_view.get("portfolio") or {})
            _cash_equiv_usd = _cash_equiv.get("cash_equiv_value_usd")
            _portfolio_revision_ready = is_valid_portfolio_revision(
                _portfolio_evidence.get("source_revision"))
            _snapshot_ready = bool(
                _cash_equiv.get("valid")
                and _cash_status.get("accounting_ready")
                and _portfolio_evidence.get("found")
                and not _portfolio_evidence.get("dirty")
                and _portfolio_evidence.get("integrity_ok")
                and _portfolio_revision_ready
                and _cash_equiv_usd is not None
            )
            st.metric("승인 후 고정할 현재 CASH_EQUIV",
                      f"${float(_cash_equiv_usd or 0):,.2f}")
            if not _portfolio_revision_ready:
                st.error(
                    "권위 포트폴리오 revision 근거가 없어 탄약 사이클을 만들 수 "
                    "없습니다. 포트폴리오 재발행을 완료한 뒤 다시 승인하세요."
                )
            elif not _snapshot_ready:
                st.error(
                    "현재 CASH_EQUIV·보유·현금 회계 근거가 완전하지 않아 "
                    "탄약 스냅샷을 만들 수 없습니다."
                )
            with st.form("form_deep_buy_cycle_create"):
                _ammo1, _ammo2, _ammo3 = st.columns(3)
                _defense_net = _ammo1.number_input(
                    "승인된 방어자산 매도 순대금 (USD)",
                    min_value=0.0, step=10.0, value=0.0, format="%.2f")
                # input-governance: allow-free-text — 매도 순대금을 산출한 canonical plan ID.
                _ammo_plan_id = _ammo2.text_input("canonical plan_id (매도 포함 시 필수)")
                # input-governance: allow-free-text — 매도 순대금을 산출한 canonical plan hash.
                _ammo_plan_hash = _ammo3.text_input("canonical plan_hash (매도 포함 시 필수)")
                _ammo_approved = st.checkbox(
                    "표시된 CASH_EQUIV와 승인 매도 순대금을 이 사이클의 "
                    "불변 40·30·30 분모로 고정")
                _ammo_submit = st.form_submit_button("🎯 탄약 사이클 승인·생성")
            if _ammo_submit:
                if not _portfolio_revision_ready:
                    st.error("권위 포트폴리오를 재발행한 뒤 탄약 사이클을 승인하세요.")
                elif not _snapshot_ready:
                    st.error("회계·보유 근거를 먼저 복구하세요.")
                elif _defense_net > 0 and (
                    not _ammo_plan_id.strip() or not _ammo_plan_hash.strip()
                ):
                    st.error("방어자산 매도 순대금은 plan_id/hash와 같이 승인해야 합니다.")
                elif not _ammo_approved:
                    st.error("고정 분모 승인을 확인하세요.")
                else:
                    try:
                        _portfolio_date = str(_portfolio_evidence.get("date") or "")
                        _snapshot = build_ammo_snapshot(
                            cash_equiv_usd=float(_cash_equiv_usd),
                            defensive_sale_net_usd=_defense_net,
                            as_of_date=_portfolio_date,
                            portfolio_revision=_portfolio_evidence.get("source_revision"),
                            cash_reconciliation_date=(
                                _cash_status.get("latest_cash_event_date")
                                or _portfolio_date
                            ),
                            source_plan_id=_ammo_plan_id,
                            source_plan_hash=_ammo_plan_hash,
                            evidence={
                                "cash_status": _cash_status.get("status"),
                                "cash_equiv_valid": _cash_equiv.get("valid"),
                                "portfolio_integrity_ok": _portfolio_evidence.get(
                                    "integrity_ok"),
                                "settled_cash_added_separately": False,
                            },
                        )
                        con = get_connection()
                        try:
                            save_deep_buy_ammo_cycle(con, _snapshot)
                            con.commit()
                        except Exception:
                            con.rollback()
                            raise
                        finally:
                            con.close()
                    except Exception as exc:
                        st.error(f"탄약 사이클 생성 실패: {exc}")
                        st.stop()
                    _notify("딥바이 40·30·30 고정 탄약 사이클을 생성했습니다.")
                    st.rerun()

    st.markdown("---")

    # ══════════════════════════════════════════
    # ③-b 보유 기준점 (증권사 보정) — T3
    # ══════════════════════════════════════════
    with st.expander("📋 보유 기준점 (증권사 보정) — 보유·평단·세금 한 번에 교정"):
        st.markdown(
            "증권사 명세 기준으로 **실제 보유를 직접 맞추는** 곳입니다. "
            "입력하면 그 종목의 **보유 수량·평단·비중·over_sell·세금이 한 번에 교정**됩니다."
        )
        st.markdown(
            "- **N주 보유** : 실제로 그 종목을 보유 중일 때. "
            "`평단(USD/주)`=현재 보유 교정용 · `취득원가₩`=세금용(선택). "
            "→ 누락 매수·**주식 분할/합병** 보정에 사용.\n"
            "- **보유 0** : 실제로 안 갖고 있을 때(전량 매도). 그 이전 누락분·over_sell 정리.\n"
            "- **잘못 입력했으면** : 아래 *등록된 기준점* 목록에서 **🗑 삭제** → 원래 거래 기반 "
            "계산으로 복귀. (\"보유 0\" 재입력은 삭제가 아니라 \"0주 보유\" 선언이니 주의)"
        )
        from analyzers.position_checkpoint import (
            set_checkpoint as _set_cp, delete_checkpoint as _del_cp,
            list_checkpoints as _list_cp)

        cpc1, cpc2, cpc3 = st.columns(3)
        with cpc1:
            cp_ticker = st.text_input("티커", key="cp_ticker_in", placeholder="예: TQQQ")
            cp_date = st.date_input(
                "기준일", value=kst_today(), max_value=kst_today(),
                key="cp_date_in")
        with cpc2:
            cp_kind   = st.radio("유형", ["보유 0 (오염 종료)", "N주 보유 (평단 입력)"],
                                 key="cp_kind_in")
            cp_qty    = st.number_input("보유 수량", min_value=0.0, step=1.0, value=0.0,
                                        key="cp_qty_in")
            cp_cost_usd = st.number_input("평단 (USD/주) — 현재 보유", min_value=0.0,
                                          step=0.01, value=0.0, key="cp_cost_usd_in")
        with cpc3:
            cp_cost   = st.number_input("취득원가 총액 (원) — 세금용(선택)", min_value=0.0,
                                        step=10000.0, value=0.0, key="cp_cost_in")
            cp_note   = st.text_input("메모", key="cp_note_in")

        if st.button("💾 기준점 저장", key="cp_save"):
            _is_zero = cp_kind.startswith("보유 0")
            if not cp_ticker.strip():
                st.error("티커를 입력하세요.")
            elif (not _is_zero) and (cp_qty <= 0 or cp_cost_usd <= 0):
                st.error("N주 보유는 수량과 평단($)을 입력하세요. (취득원가₩는 선택)")
            else:
                ok = _set_cp(cp_ticker, cp_date.isoformat(),
                             0.0 if _is_zero else cp_qty,
                             cost_krw=(None if _is_zero else (cp_cost or None)),
                             cost_usd=(None if _is_zero else cp_cost_usd),
                             source="manual_broker", note=cp_note)
                if ok:
                    _portfolio_sync = _sync_portfolio_after_ledger_change(cp_date)
                    _sync_suffix = (
                        " · 포트폴리오 즉시 반영"
                        if _portfolio_sync.get("status") == "complete"
                        else " · 포트폴리오 반영 대기"
                    )
                    _notify(
                        f"✅ 기준점 저장: {cp_ticker.upper()} {cp_date}{_sync_suffix}",
                        icon="✅")
                    st.rerun()
                else:
                    st.error("저장 실패")

        _cps = _list_cp()
        if _cps:
            st.markdown("##### 등록된 기준점")
            for _cp in _cps:
                _c1, _c2 = st.columns([5, 1])
                _kind = "보유 0" if (_cp["quantity"] or 0) == 0 else (
                    f"{_cp['quantity']:g}주 @ ${(_cp.get('cost_usd') or 0):,.2f}"
                    + (f" / ₩{_cp['cost_krw']:,.0f}" if _cp.get('cost_krw') else ""))
                _c1.write(f"**{_cp['ticker']}** · {_cp['as_of_date']} · {_kind}"
                          f"{(' · ' + _cp['note']) if _cp.get('note') else ''}")
                if _c2.button("🗑 삭제", key=f"cp_del_{_cp['ticker']}_{_cp['as_of_date']}"):
                    if _del_cp(_cp["ticker"], _cp["as_of_date"]):
                        _sync_portfolio_after_ledger_change(_cp["as_of_date"])
                        st.rerun()
                    else:
                        st.error("기준점 삭제에 실패했습니다. 기존 기록은 보존됩니다.")

    st.markdown("---")

    # ══════════════════════════════════════════
    # ④ 매매 기록 테이블
    # ══════════════════════════════════════════

    st.subheader("📋 매매 기록")

    # 필터 — 원장은 전 기간을 기본으로 보여주고 자동현금 짝행은 선택적으로 노출한다.
    col_f1, col_f2, col_f3, col_f4 = st.columns(4)
    with col_f1:
        filter_type = st.selectbox(
            "구분 필터",
            ["전체", "포트폴리오", "위성(SATELLITE)", "현금(CASH)",
             "잔고대사 조정",
             "신규투자(INVEST)", "비중조절(REBAL)", "종목교체(REPLACE)"],
            key="t1_filter_type"
        )
    with col_f2:
        filter_action = st.selectbox("매수/매도", ["전체", "BUY", "SELL"], key="t1_filter_action")
    with col_f3:
        filter_limit = st.selectbox(
            "표시 범위", ["전체", 50, 100, 200, 500], index=0, key="t1_filter_limit")
    with col_f4:
        include_auto_cash = st.checkbox(
            "자동현금 짝행 포함", value=False, key="t1_include_auto_cash",
            help="2026-04 이후 자산 거래와 함께 생성된 내부 현금 동기화 행입니다.")

    col_d1, col_d2 = st.columns(2)
    with col_d1:
        filter_date_from = st.date_input("시작 날짜", value=None, key="t1_date_from")
    with col_d2:
        filter_date_to   = st.date_input("종료 날짜", value=None, key="t1_date_to")

    try:
        con = get_connection()

        # 필터 조건 구성
        where_clauses = []
        params = []

        if not include_auto_cash:
            where_clauses.append("COALESCE(leg_type, '') != 'AUTO_CASH'")

        if filter_type == "포트폴리오":
            port_tickers = [p["ticker"] for p in PORTFOLIO_TICKERS]
            placeholders = ",".join(["?"] * len(port_tickers))
            where_clauses.append(f"ticker IN ({placeholders})")
            params.extend(port_tickers)
        elif filter_type == "위성(SATELLITE)":
            where_clauses.append("memo LIKE '%[SATELLITE]%'")
        elif filter_type == "현금(CASH)":
            where_clauses.append("ticker = 'CASH'")
        elif filter_type == "잔고대사 조정":
            where_clauses.append(
                "leg_type IN ('RECONCILIATION', 'RECONCILIATION_EXTERNAL')")
        elif filter_type == "신규투자(INVEST)":
            where_clauses.append("memo LIKE '%[INVEST]%'")
        elif filter_type == "비중조절(REBAL)":
            where_clauses.append("memo LIKE '%[REBAL]%'")
        elif filter_type == "종목교체(REPLACE)":
            where_clauses.append("memo LIKE '%[REPLACE]%'")

        if filter_action != "전체":
            where_clauses.append("action = ?")
            params.append(filter_action)

        if filter_date_from:
            where_clauses.append("date >= ?")
            params.append(filter_date_from.isoformat())
        if filter_date_to:
            where_clauses.append("date <= ?")
            params.append(filter_date_to.isoformat())

        where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""
        limit_sql = ""
        if filter_limit != "전체":
            limit_sql = " LIMIT ?"
            params.append(int(filter_limit))

        coverage = con.execute("""
            SELECT COUNT(*),
                   SUM(CASE WHEN COALESCE(leg_type,'')!='AUTO_CASH' THEN 1 ELSE 0 END),
                   MIN(date),MAX(date)
            FROM trades
        """).fetchone()
        cur = con.execute(f"""
            SELECT date, ticker, action, quantity, price, amount_krw, memo,
                   COALESCE(leg_type, '')
            FROM trades {where_sql}
            ORDER BY date DESC, rowid DESC{limit_sql}
        """, params)
        rows = cur.fetchall()
        con.close()

        if rows:
            df = pd.DataFrame(rows, columns=[
                "날짜", "티커", "액션", "수량", "가격(USD)", "원화금액", "메모", "원장유형"])
            df["가격(USD)"] = df["가격(USD)"].map(lambda v: f"${v:.2f}" if v else "N/A")
            df["원화금액"]  = df["원화금액"].map(lambda v: f"{v:,.0f}원" if v else "N/A")

            def _display_action(row):
                if row["원장유형"] in {"RECONCILIATION", "RECONCILIATION_EXTERNAL"}:
                    return "🔄 잔고증가" if row["액션"] == "BUY" else "🔄 잔고감소"
                if row["티커"] == "CASH":
                    return "💵 입금" if row["액션"] == "BUY" else "💸 출금"
                return row["액션"]
            df["액션"] = df.apply(_display_action, axis=1)
            df["원장유형"] = df["원장유형"].map({
                "RECONCILIATION": "잔고대사",
                "RECONCILIATION_EXTERNAL": "잔고대사·외부 입출금",
                "EXTERNAL_CASH": "외부 입출금",
                "AUTO_CASH": "매매 자동현금",
                "DIVIDEND": "배당",
                "ASSET": "자산 거래",
                "": "레거시",
            }).fillna(df["원장유형"])

            def _color_action(val):
                if val in ("BUY", "💵 입금", "🔄 잔고증가"):  return "color: #1D9E75; font-weight:500"
                if val in ("SELL", "💸 출금", "🔄 잔고감소"): return "color: #D85A30; font-weight:500"
                return ""

            styled = df.style.map(_color_action, subset=["액션"])
            st.dataframe(styled, width='stretch', hide_index=True)
            st.caption(
                f"현재 필터 {len(rows):,}건 · 전체 원장 {int(coverage[0] or 0):,}행 "
                f"(자동현금 제외 {int(coverage[1] or 0):,}행) · "
                f"{coverage[2] or '—'}~{coverage[3] or '—'}"
            )
        else:
            st.info("해당 조건의 매매 기록이 없습니다.")

    except Exception as e:
        st.error(f"매매 기록 로드 실패: {e}")

    # -----------------------------------------------------------------
    # v4.31 신규: 매매 기록 관리 (수정/삭제 통합 패널)
    # -----------------------------------------------------------------
    st.markdown("---")

    with st.expander("⚙️ 매매 기록 수정 및 삭제 (Control Panel)"):
        from database import get_connection, delete_trade, update_trade
        import pandas as pd

        # 필터
        cp_col1, cp_col2, cp_col3, cp_col4 = st.columns(4)
        with cp_col1:
            cp_ticker = st.text_input("티커 검색", placeholder="예: QQQ", key="cp_ticker")
        with cp_col2:
            cp_action = st.selectbox("매수/매도", ["전체", "BUY", "SELL"], key="cp_action")
        with cp_col3:
            cp_date_from = st.date_input("시작 날짜", value=None, key="cp_date_from")
        with cp_col4:
            cp_date_to   = st.date_input("종료 날짜", value=None, key="cp_date_to")

        try:
            cp_where = []
            cp_params = []
            if cp_ticker.strip():
                cp_where.append("ticker = ?")
                cp_params.append(cp_ticker.strip().upper())
            if cp_action != "전체":
                cp_where.append("action = ?")
                cp_params.append(cp_action)
            if cp_date_from:
                cp_where.append("date >= ?")
                cp_params.append(cp_date_from.isoformat())
            if cp_date_to:
                cp_where.append("date <= ?")
                cp_params.append(cp_date_to.isoformat())
            cp_where_sql = ("WHERE " + " AND ".join(cp_where)) if cp_where else ""

            con = get_connection()
            df_for_edit = pd.read_sql(
                f"SELECT t.rowid AS trade_id, t.date, t.action, t.ticker, "
                f"t.quantity, t.price, t.amount_krw, t.trade_group_id, t.leg_type, "
                "EXISTS(SELECT 1 FROM trades linked "
                "       WHERE linked.trade_group_id=t.trade_group_id "
                "         AND linked.leg_type='ASSET') AS has_linked_asset "
                f"FROM trades t {cp_where_sql} ORDER BY t.date DESC LIMIT 200",
                con, params=cp_params if cp_params else None
            )
            con.close()

            if not df_for_edit.empty:
                st.caption(f"{len(df_for_edit)}건 조회됨")
                # 선택 옵션 생성
                options = df_for_edit.apply(
                    lambda x: f"[{x['trade_id']}] {x['date']} | {x['action']} | {x['ticker']} | {x['quantity']}주",
                    axis=1
                ).tolist()

                selected_trade = st.selectbox("🎯 수정 또는 삭제할 기록을 선택하세요", options)
                
                # ✅ 버그 완벽 해결: [123] 형태에서 123만 정확히 추출 (리스트 에러 방지)
                target_rowid = int(selected_trade.split("]")[0].replace("[", ""))
                
                # ✅ 버그 완벽 해결: .iloc 뒤에 [0] 추가하여 정확한 1개 행 추출
                target_data = df_for_edit[df_for_edit['trade_id'] == target_rowid].iloc[0]
                
                st.markdown("##### 📝 데이터 수정")
                
                # ✅ CASH(현금) 여부 판별
                is_cash = (str(target_data['ticker']).upper() == "CASH")
                # F: 자동현금 leg 직접 편집 잠금 — 짝 주식 거래에서만 수정/삭제
                _raw_leg_type = target_data.get('leg_type')
                _raw_group_id = target_data.get('trade_group_id')
                _selected_leg_type = (
                    str(_raw_leg_type) if pd.notna(_raw_leg_type) else "")
                _selected_group_id = (
                    str(_raw_group_id).strip() if pd.notna(_raw_group_id) else "")
                is_auto_cash = _selected_leg_type == "AUTO_CASH"
                is_linked_external_cash = bool(
                    _selected_group_id
                    and _selected_leg_type == "EXTERNAL_CASH"
                    and int(target_data.get('has_linked_asset') or 0) == 1)
                is_grouped_asset = bool(
                    _selected_group_id and _selected_leg_type == "ASSET")
                is_reconciliation = _selected_leg_type in {
                    "RECONCILIATION", "RECONCILIATION_EXTERNAL"}
                is_locked_cash = (
                    is_auto_cash or is_linked_external_cash or is_reconciliation)
                if is_auto_cash:
                    st.warning("⚠️ 이 행은 **[자동현금동기화] leg** 입니다. 짝 주식 거래를 "
                               "수정/삭제하면 자동으로 함께 처리됩니다. (직접 편집·삭제 잠금)")
                elif is_linked_external_cash:
                    st.warning(
                        "⚠️ 이 행은 자산 매수와 연결된 **외부입금 leg**라 직접 수정·삭제할 수 "
                        "없습니다. 구조를 바꾸려면 같은 그룹의 자산 행을 삭제해 전체 그룹을 "
                        "함께 제거한 뒤, 올바른 자산 거래·입금을 새로 등록하세요.")
                elif is_reconciliation:
                    st.info("이 행은 사용 가능 현금 확정으로 생성된 **잔액 조정 감사 행**입니다. "
                            "직접 수정·삭제하지 않고 실제 사용 가능 USD를 다시 저장하면 반대 조정이 자동 기록됩니다.")
                elif is_grouped_asset:
                    st.warning(
                        "이 자산 행은 현금 leg와 한 그룹입니다. 수정 시 연결 현금이 함께 "
                        "재계산되고, 삭제 시 그룹 전체가 함께 삭제됩니다. 매수·매도 구조를 "
                        "바꾸려면 전체 삭제 후 올바른 거래 묶음으로 다시 등록하세요.")

                col1, col2, col3 = st.columns(3)
                
                with col1:
                    _edit_trade_date, _edit_trade_date_legacy = parse_optional_iso_date(
                        target_data['date'])
                    _edit_trade_date, _edit_trade_date_was_future = _bounded_date_default(
                        _edit_trade_date)
                    if _edit_trade_date is None:
                        st.error(
                            f"기존 거래일 `{_edit_trade_date_legacy or target_data['date']}`이 "
                            "표준 날짜가 아닙니다. 저장 전 날짜를 선택하세요.")
                    elif _edit_trade_date_was_future:
                        st.warning(
                            "기존 거래일이 미래여서 KST 오늘로 임시 표시했습니다. "
                            "저장하면 선택한 정상 날짜로 교정됩니다.")
                    edit_date = st.date_input(
                        "날짜", value=_edit_trade_date or kst_today(),
                        max_value=kst_today(),
                        key=f"edit_trade_date_{target_rowid}")
                    if is_cash:
                        action_list_cash = ["입금 (BUY)", "출금 (SELL)"]
                        idx = 0 if str(target_data['action']) == "BUY" else 1
                        sel_action = st.selectbox("구분", action_list_cash, index=idx)
                        edit_action = "BUY" if "입금" in sel_action else "SELL"
                    else:
                        action_list = ["BUY", "SELL"]
                        idx = action_list.index(str(target_data['action'])) if str(target_data['action']) in action_list else 0
                        edit_action = st.selectbox("구분 (Action)", action_list, index=idx)
                        
                with col2:
                    edit_ticker = st.text_input("티커", str(target_data['ticker']), disabled=is_cash)
                    if is_cash:
                        edit_quantity = st.number_input("달러 금액 ($)", value=float(target_data['quantity']), step=10.0, format="%.2f")
                    else:
                        edit_quantity = st.number_input("수량 (주)", value=float(target_data['quantity']), step=0.0001, format="%.4f")
                        
                with col3:
                    if is_cash:
                        edit_price = 1.0  # 현금은 단가 1.0 고정
                        qty_c = float(target_data['quantity'])
                        amt_c = (
                            float(target_data['amount_krw'])
                            if pd.notna(target_data['amount_krw']) else 0.0)
                        ex_rate = (amt_c / qty_c) if qty_c > 0 else 1500.0
                        st.text_input("당시 적용 환율 (참고용)", value=f"{ex_rate:,.2f} 원/$", disabled=True)
                        edit_amount = st.number_input(
                            "투입된 원화 총액 (원)", value=amt_c, step=1000.0,
                            disabled=is_reconciliation)
                    else:
                        edit_price = st.number_input("체결 단가 ($)", value=float(target_data['price']), step=1.0, format="%.2f")
                        edit_amount = st.number_input("투입 원화 금액 (원)", value=float(target_data['amount_krw']), step=1000.0)

                # --- v4.31: 매매 유형 및 메모 수정 필드 추가 ---
                st.markdown("---")
                con_m = get_connection()
                # rowid를 사용하여 정확한 메모 조회
                existing_memo = con_m.execute("SELECT memo FROM trades WHERE rowid=?", (target_rowid,)).fetchone()[0] or ""
                con_m.close()

                col_m1, col_m2 = st.columns([1, 2])
                with col_m1:
                    edit_type = st.selectbox("매매 유형", ["INVEST", "REBAL", "REPLACE"], 
                                             index=2 if "REPLACE" in existing_memo else (1 if "REBAL" in existing_memo else 0))
                with col_m2:
                    edit_memo_text = st.text_input("메모 내용", value=existing_memo.replace("[INVEST]","").replace("[REBAL]","").replace("[REPLACE]","").strip())

                st.markdown("<br>", unsafe_allow_html=True)
                
                col_btn1, col_btn2 = st.columns(2)
                
                with col_btn1:
                    if st.button("💾 위 내용으로 덮어쓰기 (수정)", width='stretch',
                                 disabled=is_locked_cash):
                        # 최종 메모 생성 (유형 태그 결합)
                        final_memo = f"[{edit_type}] {edit_memo_text}".strip()

                        # database.py의 update_trade 함수에 final_memo 전달
                        if update_trade(target_rowid, edit_date.isoformat(), edit_action, edit_ticker, edit_quantity, edit_price, edit_amount, final_memo):
                            _portfolio_sync = _sync_portfolio_after_ledger_change(
                                edit_date,
                                executed_prices=(
                                    {}
                                    if is_cash
                                    else {str(edit_ticker).upper(): (
                                        edit_price, edit_date.isoformat())}
                                ),
                            )
                            _sync_suffix = (
                                " · 포트폴리오 즉시 반영"
                                if _portfolio_sync.get("status") == "complete"
                                else " · 포트폴리오 반영 대기"
                            )
                            _notify(
                                f"✅ ID {target_rowid} 수정 완료{_sync_suffix}", icon="✅")
                            st.rerun()
                        else:
                            st.error("수정에 실패했습니다.")

                with col_btn2:
                    del_chk = st.checkbox(
                        "삭제 확인 (되돌릴 수 없음)",
                        key=f"del_trade_confirm_{target_rowid}",
                        disabled=is_locked_cash,
                    )
                    if st.button(
                        "🗑️ 영구 삭제",
                        type="primary",
                        width='stretch',
                        disabled=(not del_chk) or is_locked_cash,
                    ):
                        if delete_trade(target_rowid):
                            _portfolio_sync = _sync_portfolio_after_ledger_change(
                                str(target_data["date"]))
                            _sync_suffix = (
                                " · 포트폴리오 즉시 반영"
                                if _portfolio_sync.get("status") == "complete"
                                else " · 포트폴리오 반영 대기"
                            )
                            _notify(
                                f"🗑️ ID {target_rowid} 삭제 완료{_sync_suffix}", icon="⚠️")
                            st.rerun()
                        else:
                            st.error("삭제에 실패했습니다.")
                    
                    # --- v4.31 신규: 일지 작성 및 탭 강제 이동 ---
                    st.markdown("---")
                    render_page_link(
                        "pages/08_review_journal.py",
                        label="📓 투자 일지·리뷰 열기",
                        icon="📓",
                    )
                        # 1. 일지 탭으로 넘길 데이터 세팅
                        
                        # ✅ v4.31 핵심 수정: 위젯의 고유 키값을 직접 변경하여 조종간을 강제로 꺾음
                        
                        # 2. 앱 재실행하여 화면 전환
            else:
                st.info("조회된 매매 기록이 없습니다.")
                
        except Exception as e:
            st.error(f"일지 로드 실패: {e}")

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Tab 5: 포트폴리오 현황
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

if is_tab5:
    st.subheader("⚖️ 포트폴리오 현황")

    # ══════════════════════════════════════════
    # ① 현재 비중 역산 (trades 기반)
    # ══════════════════════════════════════════

    st.subheader("⚖️ 현재 비중 (매매 기록 기반 역산)")

    try:
        con = get_connection()

        # Phase B: FIFO 단일 진실(position_ledger) — 단순평균/청산미초기화 정정. CASH 분리.
        from analyzers.position_ledger import build_positions as _bp
        from analyzers.position_checkpoint import load_checkpoints as _lcp   # P2 보유 보정
        _tr = con.execute(
            "SELECT rowid, date, action, ticker, quantity, price "
            "FROM trades WHERE date<=?",
            (kst_today().isoformat(),),
        ).fetchall()
        _res = _bp([{"id": r[0], "date": r[1], "action": r[2], "ticker": r[3],
                     "quantity": r[4], "price": r[5]} for r in _tr], checkpoints=_lcp(con))
        # ②: 승인(ledger_exception)된 과거 over_sell 은 닫힌 종목 → 현재 보유 무관 → 경고 억제.
        #    미승인 over_sell·기타 치명 오류만 경고(S3 게이트와 동일 기준).
        from database import get_approved_oversell_trade_ids as _appr_os
        _approved = _appr_os()
        _unresolved = [e for e in _res.errors
                       if not (e.get("reason") == "over_sell"
                               and e.get("trade_id") in _approved)]
        _appr_cnt = len(_res.errors) - len(_unresolved)
        if _unresolved:
            st.warning(f"⚠️ 매매 데이터 오류 — 현재 비중이 부정확할 수 있습니다: "
                       f"{[(e.get('ticker'), e.get('reason')) for e in _unresolved]}")
        elif _appr_cnt:
            st.caption(f"ℹ️ 과거 승인 over_sell {_appr_cnt}건(닫힌 종목) — 현재 보유 비중에는 영향 없음.")
        holdings_raw = [(tk, p.quantity, p.avg_cost_usd)
                        for tk, p in _res.positions.items() if p.quantity > 1e-9]

        cur2 = con.execute("""
            SELECT ticker, price FROM portfolio_etf
            WHERE date = (SELECT MAX(date) FROM portfolio_etf WHERE date<=?)
        """, (kst_today().isoformat(),))
        prices = {r[0]: r[1] for r in cur2.fetchall()}
        con.close()

        # Phase 31-C: 페이지 로드 네트워크 금지. 활성 보유 티커 가격은 collect_all이
        # portfolio_etf에 저장한다. 누락 시 평단 폴백과 명시 경고만 제공한다.
        _sat_needed = [
            r[0] for r in holdings_raw
            if r[1] and r[1] > 0 and r[0] not in prices and r[0] != "CASH"
        ]
        if _sat_needed:
            st.warning(
                f"⚠️ 수집 가격 없음: {', '.join(_sat_needed)} — "
                "평단으로 임시 평가합니다. 지정 기록자에서 ‘지금 업데이트’를 실행하세요."
            )

        if holdings_raw:
            _policy_bands = _latest_policy_snapshot.get("bands") or {}
            target_map = {
                str(ticker).upper(): float(band.get("target") or 0.0) * 100.0
                for ticker, band in _policy_bands.items()
                if str(ticker).upper() != "CASH_EQUIV"
            }
            STRATEGIC_TICKERS = destination_strategic_tickers()
            rows_port     = []   # 포트폴리오 행
            rows_satellite = []  # 위성 행
            total_val     = 0.0

            for ticker, net_qty, avg_buy in holdings_raw:
                if net_qty is None or net_qty <= 0:
                    continue
                if ticker == "CASH":  # 현금은 비중 역산 제외
                    continue
                current_price = prices.get(ticker, avg_buy or 0)
                market_val    = net_qty * current_price if current_price else 0
                total_val    += market_val

                # 포트폴리오 vs 위성 분류는 현재 목적지 정책 taxonomy만 사용한다.
                # 과거 PORTFOLIO_TICKERS의 모니터링 목록을 전략 자산으로 오인하지 않는다.
                is_satellite = ticker not in STRATEGIC_TICKERS
                _target_pct = target_map.get(ticker)
                row = {
                    "티커":          ticker,
                    "순보유":        f"{net_qty:.2f}주",
                    "평단(참고)":    f"${avg_buy:.2f}" if avg_buy else "N/A",  # ★ 전량매도 후 재매수 시 부정확할 수 있음
                    "현재가":        f"${current_price:.2f}" if current_price else "N/A",
                    "평가금액(USD)": market_val,
                    "정책기준": (
                        "개별 Hard Cap 2%" if is_satellite
                        else f"통합 버킷 목표 {_target_pct:g}%" if ticker == "QQQM" and _target_pct is not None
                        else f"목표 {_target_pct:g}%" if _target_pct is not None
                        else "해소·관찰 대상"
                    ),
                    "_target_pct": _target_pct,
                }
                if is_satellite:
                    rows_satellite.append(row)
                else:
                    rows_port.append(row)

            if (rows_port or rows_satellite) and total_val > 0:

                _canonical_weights = {
                    str(key).upper(): float(value)
                    for key, value in (
                        ((_live_accounting_view.get("accounting") or {}).get(
                            "weights_pct") or {}).items()
                    )
                }

                def _calc_display(rows, *, satellite=False):
                    for r in rows:
                        current_pct = _canonical_weights.get(
                            str(r["티커"]).upper(),
                            r["평가금액(USD)"] / total_val * 100)
                        r["현재비중"] = f"{current_pct:.1f}%"
                        if satellite:
                            r["상한여유"] = f"{2.0 - current_pct:+.1f}%p"
                        elif r["티커"] == "QQQM":
                            r["목표괴리"] = "통합 버킷에서 판정"
                        elif r.get("_target_pct") is not None:
                            r["목표괴리"] = f"{current_pct - float(r['_target_pct']):+.1f}%p"
                        else:
                            r["목표괴리"] = "개별 목표 없음"
                        r["평가금액(USD)"] = f"${r['평가금액(USD)']:,.0f}"
                        r.pop("_target_pct", None)

                def _color_diff_h(val):
                    if "%" not in str(val): return ""
                    try:
                        v = float(str(val).replace("%","").replace("+",""))
                        if abs(v) > 5: return "color: #D85A30; font-weight:500"
                        if v > 0:      return "color: #BA7517"
                        if v < 0:      return "color: #1D9E75"
                    except (TypeError, ValueError): pass
                    return ""

                # ── 포트폴리오 테이블 ─────────────────
                if rows_port:
                    _calc_display(rows_port)
                    df_port = pd.DataFrame(rows_port)
                    styled_port = df_port.style.map(_color_diff_h, subset=["목표괴리"])
                    st.dataframe(styled_port, width='stretch', hide_index=True)
                    st.caption("💡 '평단(참고)'은 전량 매도 후 재매수 이력이 있으면 부정확할 수 있습니다.")

                # ── 위성 계좌: 개별·테마 제한 + QQQM 통합 성장 버킷 ─
                if rows_satellite:
                    st.markdown("**🛸 위성 계좌**")
                    _calc_display(rows_satellite, satellite=True)
                    sat_tickers = [str(r["티커"]).upper() for r in rows_satellite]
                    sat_total_pct = sum(
                        _canonical_weights.get(ticker, 0.0) for ticker in sat_tickers)
                    qqqm_pct = _canonical_weights.get("QQQM", 0.0)
                    bucket_pct = qqqm_pct + sat_total_pct
                    market_state = str(
                        _latest_policy_snapshot.get("market_state") or "Green")
                    if market_state not in ADAPTIVE_GROWTH_POLICY["growth_by_state"]:
                        market_state = "Green"
                    bucket_band = ADAPTIVE_GROWTH_POLICY["growth_by_state"][
                        market_state]["QQQM"]
                    hard_floor = float(bucket_band["hard_floor"]) * 100.0
                    soft_min = float(bucket_band["soft_min"]) * 100.0
                    target = float(bucket_band["target"]) * 100.0
                    soft_max = float(bucket_band["soft_max"]) * 100.0
                    hard_cap = float(bucket_band["hard_cap"]) * 100.0
                    summary = (
                        f"QQQM+위성 {bucket_pct:.2f}% = QQQM {qqqm_pct:.2f}% + "
                        f"위성 {sat_total_pct:.2f}% · {market_state} 목표 {target:g}% · "
                        f"Soft {soft_min:g}~{soft_max:g}% · Hard {hard_floor:g}~{hard_cap:g}%")
                    if bucket_pct > hard_cap + 1e-9:
                        st.error(f"🚨 통합 성장 버킷 Hard 상한 초과 — {summary}")
                    elif bucket_pct < hard_floor - 1e-9:
                        st.error(f"🔴 통합 성장 버킷 Hard 하한 미달 — {summary}")
                    elif bucket_pct > soft_max + 1e-9 or bucket_pct < soft_min - 1e-9:
                        st.warning(f"🟡 통합 성장 버킷 Soft 이탈 — {summary}")
                    else:
                        st.info(f"🟢 통합 성장 버킷 Soft 범위 — {summary}")

                    group_weights: dict[str, float] = {}
                    unclassified = []
                    name_breaches = []
                    for ticker in sat_tickers:
                        weight = _canonical_weights.get(ticker, 0.0)
                        if weight > 2.0 + 1e-9:
                            name_breaches.append(f"{ticker} {weight:.2f}%")
                        meta = _satellite_metadata.get(ticker) or {}
                        group = canonical_group_code(meta.get("concentration_group"))
                        if (meta.get("classification_status") != "CONFIRMED" or not group):
                            unclassified.append(ticker)
                        else:
                            group_weights[group] = group_weights.get(group, 0.0) + weight
                    theme_breaches = [
                        f"{concentration_group_label(group)} {weight:.2f}%"
                        for group, weight in sorted(group_weights.items())
                        if weight > 4.0 + 1e-9
                    ]
                    if name_breaches:
                        st.error("개별 2% Hard Cap 초과: " + ", ".join(name_breaches))
                    if theme_breaches:
                        st.error("동일 집중그룹 4% Hard Cap 초과: " + ", ".join(theme_breaches))
                    if unclassified:
                        st.warning(
                            "집중그룹 미분류 — 4% 상한 확인 불가: "
                            + ", ".join(sorted(unclassified)))
                    elif group_weights:
                        st.caption(
                            "집중그룹: " + " · ".join(
                                f"{concentration_group_label(group)} {weight:.2f}% / 4%"
                                for group, weight in sorted(group_weights.items())))
                    df_sat = pd.DataFrame(rows_satellite)
                    st.dataframe(df_sat.style.map(_color_diff_h, subset=["상한여유"]),
                                 width='stretch', hide_index=True)

                # v2026.06.17 Phase A: 페이지 열람 시 portfolio_holdings 자동 저장 제거.
                # 권위 스냅샷은 스케줄러(collect_all → publish_portfolio_snapshot)만
                # 발행한다. 페이지는 조회·임시 계산만 ("Streamlit=현황판" 원칙).
            else:
                st.info("보유 중인 종목이 없습니다.")
        else:
            st.info("매매 기록이 없어 비중을 계산할 수 없습니다.")

    except Exception as e:
        st.error(f"비중 역산 실패: {e}")

    st.markdown("---")

    # ══════════════════════════════════════════
    # ②-2 (v2026.05.01 Phase 10-B) 함대 일별 시계열
    # portfolio_daily_state 기반 — 매일 09/15 KST 자동 누적
    # ══════════════════════════════════════════
    st.subheader("📊 함대 일별 시계열 (Phase 10-B)")

    try:
        from database import load_portfolio_daily_state, get_latest_portfolio_state
        import pandas as _pd
        import plotly.graph_objects as _go
        import plotly.express as _px

        # 최근 90일 데이터 조회
        from datetime import timedelta as _td
        end_d = kst_today()
        start_d = end_d - _td(days=90)
        all_state = load_portfolio_daily_state(
            start_date=start_d.isoformat(),
            end_date=end_d.isoformat(),
        )

        if not all_state:
            st.info(
                "📊 portfolio_daily_state 누적 데이터 없음 — "
                "매일 09/15 KST collect_all 실행 후 자동 누적 시작 "
                "(현재 1일치만 있다면 차트 1점만 표시됨)"
            )
        else:
            df_state = _pd.DataFrame(all_state)
            df_state["date"] = _pd.to_datetime(df_state["date"])

            # ── 현재 시점 카드 ──
            latest = get_latest_portfolio_state()
            if latest:
                latest_date = latest[0]["date"]
                tot_mv = sum((r.get("market_value_usd") or 0) for r in latest)
                n_held = len(latest)
                n_sat = sum(1 for r in latest if r.get("is_satellite"))
                fleet_mdd = [r.get("mdd_from_peak") for r in latest
                             if r.get("mdd_from_peak") is not None
                             and not r.get("is_satellite")]
                avg_mdd = (sum(fleet_mdd) / len(fleet_mdd)) if fleet_mdd else None
                tot_pnl = sum((r.get("pnl_usd") or 0) for r in latest)

                c1, c2, c3, c4 = st.columns(4)
                with c1:
                    st.metric("총 평가금액", f"${tot_mv:,.0f}")
                with c2:
                    st.metric("미실현 손익", f"${tot_pnl:+,.0f}",
                              delta=(f"{tot_pnl/tot_mv*100:+.2f}%"
                                     if tot_mv > 0 else None))
                with c3:
                    st.metric("자산 수", f"{n_held}", delta=f"위성 {n_sat}")
                with c4:
                    if avg_mdd is not None:
                        st.metric("함대 평균 MDD", f"{avg_mdd:+.2f}%",
                                  delta_color="inverse")
                    else:
                        st.metric("함대 평균 MDD", "—")
                st.caption(f"기준 일자: {latest_date}")

            # ── ① 총 평가금액 시계열 ──
            if df_state["date"].nunique() >= 2:
                df_total = (df_state.groupby("date")["market_value_usd"]
                            .sum().reset_index())
                fig_tot = _go.Figure()
                fig_tot.add_trace(_go.Scatter(
                    x=df_total["date"], y=df_total["market_value_usd"],
                    mode="lines+markers",
                    line=dict(color="#1F77B4", width=2),
                    marker=dict(size=5),
                    name="총 평가금액 (USD)",
                ))
                fig_tot.update_layout(
                    title="📈 총 평가금액 시계열",
                    yaxis_title="USD",
                    height=280, margin=dict(l=40, r=20, t=50, b=40),
                    hovermode="x unified",
                )
                st.plotly_chart(fig_tot, width="stretch")
            else:
                st.caption(
                    "📈 총 평가금액 시계열: 1일치만 있어 차트 미표시 "
                    "(매일 누적 후 활성화)"
                )

            # ── ② 자산별 비중 stacked area ──
            if df_state["date"].nunique() >= 2:
                df_pivot = df_state.pivot_table(
                    index="date", columns="ticker", values="weight_pct",
                    aggfunc="last",
                ).fillna(0)
                # 비중 큰 순 정렬
                col_order = df_pivot.iloc[-1].sort_values(ascending=False).index
                df_pivot = df_pivot[col_order]

                fig_w = _go.Figure()
                for col in df_pivot.columns:
                    fig_w.add_trace(_go.Scatter(
                        x=df_pivot.index, y=df_pivot[col],
                        mode="lines", stackgroup="one",
                        name=col,
                    ))
                fig_w.update_layout(
                    title="🥧 자산별 비중 변동 (stacked %)",
                    yaxis=dict(title="비중 %", range=[0, 100]),
                    height=320, margin=dict(l=40, r=20, t=50, b=40),
                    hovermode="x unified",
                )
                st.plotly_chart(fig_w, width="stretch")

            # ── ③ 자산별 PnL bar (현재 시점) — 상단 ──
            # ── ④ 자산별 MDD bar (현재 시점) — 하단, 동일 폭 ──
            if latest:
                # ③ PnL (위)
                df_pnl = _pd.DataFrame([
                    {"ticker": r["ticker"],
                     "pnl_pct": r.get("pnl_pct"),
                     "is_sat": r.get("is_satellite", 0)}
                    for r in latest if r.get("pnl_pct") is not None
                ])
                df_pnl = df_pnl.sort_values("pnl_pct", ascending=True)
                if not df_pnl.empty:
                    df_pnl["color"] = df_pnl["pnl_pct"].apply(
                        lambda v: "#2E8B57" if v >= 0 else "#D85A30"
                    )
                    n_pnl = len(df_pnl)
                    fig_pnl = _go.Figure(_go.Bar(
                        x=df_pnl["pnl_pct"], y=df_pnl["ticker"],
                        orientation="h",
                        marker=dict(color=df_pnl["color"]),
                        text=[f"{v:+.1f}%" for v in df_pnl["pnl_pct"]],
                        textposition="outside",
                    ))
                    fig_pnl.update_layout(
                        title="💰 자산별 손익률 (현재)",
                        xaxis_title="PnL %",
                        height=max(280, 28 * n_pnl + 80),
                        margin=dict(l=60, r=30, t=50, b=40),
                    )
                    st.plotly_chart(fig_pnl, width="stretch")

                # ④ MDD (아래)
                df_mdd = _pd.DataFrame([
                    {"ticker": r["ticker"],
                     "mdd": r.get("mdd_from_peak"),
                     "is_sat": r.get("is_satellite", 0)}
                    for r in latest if r.get("mdd_from_peak") is not None
                ])
                df_mdd = df_mdd.sort_values("mdd", ascending=False)
                if not df_mdd.empty:
                    n_mdd = len(df_mdd)
                    fig_mdd = _go.Figure(_go.Bar(
                        x=df_mdd["mdd"], y=df_mdd["ticker"],
                        orientation="h",
                        marker=dict(color="#BA7517"),
                        text=[f"{v:+.1f}%" for v in df_mdd["mdd"]],
                        textposition="outside",
                    ))
                    fig_mdd.update_layout(
                        title="📉 자산별 252일 MDD",
                        xaxis_title="MDD %",
                        height=max(280, 28 * n_mdd + 80),
                        margin=dict(l=60, r=30, t=50, b=40),
                    )
                    st.plotly_chart(fig_mdd, width="stretch")

            # ── ⑤ 상세 테이블 (현재 시점) ──
            if latest:
                with st.expander("📋 현재 함대 상세 테이블", expanded=False):
                    df_tbl = _pd.DataFrame(latest)
                    show_cols = [
                        "ticker", "shares", "current_price", "avg_cost_usd",
                        "market_value_usd", "weight_pct", "target_weight_pct",
                        "drift_pct", "pnl_pct", "pnl_usd",
                        "daily_ret_pct", "mdd_from_peak", "is_satellite",
                    ]
                    df_tbl = df_tbl[[c for c in show_cols if c in df_tbl.columns]]
                    st.dataframe(df_tbl, hide_index=True, width="stretch")

            # ── 데이터 누적 안내 ──
            n_dates = df_state["date"].nunique()
            if n_dates < 30:
                st.caption(
                    f"💡 현재 누적 {n_dates}일 — 매일 09/15 KST 자동 추가. "
                    "1주 이상 누적 시 시계열 분석 의미 시작."
                )
    except Exception as _ts_e:
        st.error(f"함대 시계열 로드 실패: {_ts_e}")

    st.markdown("---")

    # ══════════════════════════════════════════
    # ③ 세금 계산 + TLH 게이지
    # ══════════════════════════════════════════

    st.subheader("💰 세금 계산 + TLH 게이지")

    current_year  = kst_today().year
    selected_year = st.selectbox(
        "조회 연도",
        options=list(range(current_year, 2023, -1)),
        index=0,
        key="tax_year"
    )

    try:
        from analyzers.tax_estimator import load_tax_estimate

        _estimate = load_tax_estimate(selected_year)
        _known = _estimate.known_gain_krw
        _upper = _estimate.upper_gain_krw
        _status = _estimate.status
        _cov = _estimate.coverage_ratio
        _aff = _estimate.affected_tickers

        taxable   = max(0, _known - TAX_DEDUCTION)
        tax_amount = taxable * TAX_RATE
        remaining_deduction = max(0, TAX_DEDUCTION - max(0, _known))

        st.markdown(f"**{selected_year}년 실현 손익 (내부 추정 — 세무신고용 아님)**")

        col1, col2, col3 = st.columns(3)
        with col1:
            color = "🟢" if _known >= 0 else "🔴"
            st.metric("확실분 실현 손익", f"{color} {_known:,.0f}원")
        with col2:
            st.metric("예상 세금 (22%·확실분)", f"{tax_amount:,.0f}원")
        with col3:
            st.metric("250만원 공제 잔여", f"{remaining_deduction:,.0f}원")

        if _status != "COMPLETE_INTERNAL_ESTIMATE":
            _cov_s = f"{_cov*100:.1f}%" if _cov is not None else "?"
            st.warning(
                f"⚠️ {', '.join(_aff) or '일부'} 취득원가 미확인 — 원가0 가정 상한형 "
                f"{_upper:,.0f}원 (계산범위 {_cov_s}). 상한형은 실제보다 높을 수 있음. "
                f"정확치는 증권사 양도소득 자료 — 위 '📋 보유 기준점'에서 보정 가능.")

        st.markdown("**📊 연간 공제 한도 소진율**")
        if _known > 0:
            progress = min(1.0, _known / TAX_DEDUCTION)
            st.progress(progress)
            if _known >= TAX_DEDUCTION:
                st.warning(f"⚠️ 250만원 공제 초과 — 세금 {tax_amount:,.0f}원 발생 예정")
            else:
                st.info(f"공제 한도까지 {remaining_deduction:,.0f}원 여유 있음")
        else:
            st.progress(0.0)
            st.info(f"{selected_year}년 실현 손실(확실분) {abs(_known):,.0f}원 — 세금 없음")

        if _estimate.sale_details:
            st.markdown(f"**{selected_year}년 실현 손익 상세 (기업행동·보유 기준점 반영)**")
            realized_rows = []
            for sale in _estimate.sale_details:
                if sale.realized_krw is not None:
                    krw_display = f"{sale.realized_krw:+,.0f}원"
                    state = "계산 완료"
                elif sale.status == "KRW_COST_REQUIRED":
                    krw_display = "원화 취득원가 확인 필요"
                    state = "USD 손익만 확인"
                else:
                    krw_display = "계산 불가"
                    state = "자료 확인 필요"
                usd_display = (
                    f"${sale.realized_usd:+,.2f}"
                    if sale.realized_usd is not None else "—"
                )
                realized_rows.append({
                    "날짜": sale.date,
                    "티커": sale.ticker,
                    "수량": f"{sale.quantity:g}주",
                    "USD 손익": usd_display,
                    "원화 실현손익": krw_display,
                    "상태": state,
                })
            df_r = pd.DataFrame(realized_rows)

            def _color_gain(val):
                try:
                    v = float(
                        str(val).replace(",", "").replace("원", "")
                        .replace("$", "").replace("+", "")
                    )
                    if v > 0: return "color: #1D9E75; font-weight:500"
                    if v < 0: return "color: #D85A30; font-weight:500"
                except (TypeError, ValueError): pass
                return ""

            styled = df_r.style.map(_color_gain, subset=["USD 손익", "원화 실현손익"])
            st.dataframe(styled, width='stretch', hide_index=True)
            st.caption(
                "분할·병합 이후 평단은 보유 기준점을 사용합니다. 원화 총취득원가가 없는 기준점은 "
                "달러 손익만 표시하며, 원화 손익과 세금에는 포함하지 않습니다."
            )
        else:
            st.info(f"{selected_year}년 실현 손익 내역이 없습니다.")

    except Exception as e:
        st.error(f"세금 계산 실패: {e}")

