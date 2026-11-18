"""Read-only staged core comparison and contribution scenario for the strategy page."""

from __future__ import annotations

from analyzers.core_transition_plan import build_core_transition_stage
from analyzers.core_transition_scenario import compare_core_funding, simulate_core_transition_contributions
from config import ADAPTIVE_GROWTH_POLICY
from ui.core_transition_tactics import render_transition_tactics


_ROLE_LABELS = {
    "UNCHANGED": "유지",
    "RESIZED": "비중 조정",
    "PENDING_ENTRY": "편입 대기",
    "ENTERING": "단계 편입",
    "RETIRING": "단계 축소",
    "RETIRED_RESIDUAL": "잔여 보유 추적",
}
_CASH = "CASH_EQUIV"
_SATELLITE = "SCENARIO_SATELLITE"
_GROWTH_LABELS = {_SATELLITE: "가상 위성 합계", _CASH: "현금성 자산 합계"}
_ALLOCATION_LABELS = {
    "hard_floor": "Hard Floor 복원", "soft_min": "Soft Min 복원", "target": "목표 복원",
    "CASH_SOFT_MIN": "현금 Soft Min 확보", "STATE_CASH": "대기 현금", "DATA_HOLD": "매수 차단",
}
_TACTICS = {
    "상태 기본": {},
    "SKEW 감속": {
        "blocked_buy_tickers": ("QLD",),
        "contribution_park_fraction": ADAPTIVE_GROWTH_POLICY["tactical_overrides"]["skew"][
            "contribution_cash_fraction"],
    },
    "위험매수 차단": {"contribution_park_fraction": 1.0},
}


def _starting_values(baseline, allocation=None):
    """Build a complete hypothetical USD portfolio or use one observed USD cohort."""
    if allocation is None:
        green = ADAPTIVE_GROWTH_POLICY["growth_by_state"]["Green"]
        values = {ticker: round(band["target"] * 10_000, 2)
                  for ticker, band in {**baseline["bands"], **green}.items()}
    else:
        values = dict(allocation["market_values_usd"])
        for ticker in ADAPTIVE_GROWTH_POLICY["cash_equiv"]["components"]:
            values.pop(ticker, None)
        values[_CASH] = allocation["cash_equiv_value_usd"]
    # The editable table includes unheld core names and one aggregate for
    # additional hypothetical satellites. Existing individual names are kept.
    for ticker in (*baseline["bands"], "QLD", "QQQM", _SATELLITE):
        values.setdefault(ticker, 0.0)
    return values


def _bands_table(baseline, stage, destination):
    rows = []
    for ticker, band in stage["bands"].items():
        rows.append({
            "자산": ticker,
            "전환 역할": _ROLE_LABELS[stage["roles"][ticker]],
            "현행 목표 (%)": round(100 * baseline["bands"][ticker]["target"], 3),
            "선택 단계 목표 (%)": round(100 * band["target"], 3),
            "최종 후보 (%)": round(100 * destination["bands"][ticker]["target"], 3),
            "선택 단계 Soft (%)": f"{100 * band['soft_min']:g} ~ {100 * band['soft_max']:g}",
            "선택 단계 Hard (%)": f"{100 * band['hard_floor']:g} ~ {100 * band['hard_cap']:g}",
            "신규자금 후보": "포함" if ticker in stage["new_buy_tickers"] else "제외",
        })
    return rows


def _render_contributions(st, baseline, stage, destination, allocation, observed_at, policy_snapshot):
    st.markdown("#### 6개월 적립금 시뮬레이션")
    st.caption("선택한 전환 단계를 6개월간 고정합니다. 각 달의 시장 상태와 입금액을 바꾸면 "
               "그 달의 배분과 다음 달의 시작 잔액이 함께 바뀝니다.")
    options = ["EXAMPLE"] if allocation is None else ["EXAMPLE", "BROKER"]
    labels = {"EXAMPLE": "가상 $10,000 · 현행 Green 목표", "BROKER": "증권사 USD 조회를 시작값으로 사용"}
    source = st.radio("시작 포트폴리오", options, format_func=labels.__getitem__,
                      horizontal=True, key="core_transition_source")
    if source == "BROKER":
        st.caption(f"증권사 조회 기준 {observed_at or '시각 미확인'}. USD 조회 현금과 SGOV를 한 번씩 "
                   "포함합니다. 주문 가능 금액이 포함될 수 있으므로 결제 대사에는 쓸 수 없습니다.")
    values = _starting_values(baseline, allocation if source == "BROKER" else None)
    tickers = list(values)
    with st.expander("시작 자산별 금액 수정"):
        edited = st.data_editor(
            [{"자산": _GROWTH_LABELS.get(ticker, ticker), "시작 금액 (USD)": amount}
             for ticker, amount in values.items()],
            disabled=["자산"], hide_index=True, width="stretch",
            column_config={"시작 금액 (USD)": st.column_config.NumberColumn(
                min_value=0.0, step=0.01, format="%.2f", required=True)},
            key=f"core_transition_start_{source}_{observed_at if source == 'BROKER' else 'synthetic'}",
        )
    balances = {ticker: row["시작 금액 (USD)"] for ticker, row in zip(tickers, edited, strict=True)}
    cash = balances.pop(_CASH)
    states = tuple(ADAPTIVE_GROWTH_POLICY["growth_by_state"])
    first_state, first_cap = "Green", 100.0
    if source == "BROKER" and policy_snapshot:
        policy_state = policy_snapshot.get("market_state")
        cap = (policy_snapshot.get("qld_effective_cap") or {}).get("cap")
        if policy_state in states and type(cap) in (float, int) and 0 <= cap <= 1:
            first_state, first_cap = policy_state, round(100 * cap, 4)
            st.caption(f"첫 달 초기값은 {policy_snapshot.get('as_of_date') or '날짜 미확인'} 정책 기록의 "
                       f"{first_state}와 QLD 실효 상한 {first_cap:g}%를 사용합니다.")
    st.caption("월 $100은 예시 입금액입니다. 가격·환율 고정, 거래 비용·세금·매도 제외로 비교하며 "
               "모멘텀 검증 대기분은 현금으로 남깁니다.")
    schedule = st.data_editor(
        [{"월차": n, "시장 상태": first_state if n == 1 else "Green", "적립금 (USD)": 100.0,
          "추가 제약": "상태 기본", "QLD 상한 (%)": first_cap if n == 1 else 100.0} for n in range(1, 7)],
        disabled=["월차"], hide_index=True, width="stretch",
        column_config={
            "시장 상태": st.column_config.SelectboxColumn(options=states, required=True),
            "적립금 (USD)": st.column_config.NumberColumn(min_value=0.0, step=0.01,
                                                        format="%.2f", required=True),
            "추가 제약": st.column_config.SelectboxColumn(options=tuple(_TACTICS), required=True),
            "QLD 상한 (%)": st.column_config.NumberColumn(
                min_value=0.0, max_value=100.0, step=0.1, required=True,
                help="해당 월에 가정한 추가 상한입니다. 100은 상태 밴드만 적용합니다."),
        }, key=f"core_transition_schedule_{source}",
    )
    try:
        periods = [{"market_state": row["시장 상태"], "contribution_usd": row["적립금 (USD)"],
                    "qld_effective_cap_pct": row["QLD 상한 (%)"], **_TACTICS[row["추가 제약"]]}
                   for row in schedule]
        result = simulate_core_transition_contributions(
            market_values_usd=balances, cash_equiv_value_usd=cash, periods=periods,
            core_bands=stage["bands"], retiring_tickers=stage["retiring_tickers"],
            new_buy_tickers=stage["new_buy_tickers"],
        )
    except (KeyError, ValueError):
        st.warning("시작 잔액과 여섯 달의 상태·금액을 확인하세요. USD 잔액에는 0 이상의 유한한 수를 입력합니다.")
        return

    summaries, allocations = [], []
    for period in result["periods"]:
        summaries.append({
            "월차": period["period"], "시장 상태": period["market_state"],
            "적립금 ($)": period["contribution_usd"], "총자산 ($)": period["total_after_usd"],
            "현금성 자산 ($)": period["cash_equiv_after_usd"],
            "통합 성장 버킷 (%)": round(period["growth_bucket_after_pct"], 2),
            "당월 모멘텀 대기액 ($)": period["momentum_shadow_cash_usd"],
        })
        for line in period["allocations"]:
            allocations.append({"월차": period["period"], "자산": _GROWTH_LABELS.get(line["ticker"], line["ticker"]),
                                "배분 근거": _ALLOCATION_LABELS[line["stage"]], "금액 ($)": line["amount_usd"]})
    st.dataframe(summaries, hide_index=True, width="stretch")
    with st.expander("적립만 · 단계 교체 · 일괄 교체 비교"):
        state = periods[0]["market_state"]
        st.caption(f"첫 달의 {state} 밴드로 비교합니다. 적립 경로는 6개월 후, 단계·일괄 경로는 "
                   "시작 시점의 비중으로 계산합니다. 표는 밴드 차이이며 주문량이나 사용 가능 현금이 아닙니다.")
        labels = {"DEPOSITS_ONLY": "적립만 · 6개월 후", "STAGED": "선택 단계", "ALL_AT_ONCE": "최종안 일괄"}
        comparisons = compare_core_funding(
            market_values_usd=balances, cash_equiv_value_usd=cash, market_state=state,
            selected_stage=stage, destination_stage=destination,
            after_contributions_usd=result["periods"][-1]["balances_after_usd"],
            qld_effective_cap_pct=periods[0]["qld_effective_cap_pct"],
        )
        st.dataframe([{
            "교체 경로": labels[row["route"]],
            "코어 상한 초과 ($)": row["core_cap_excess_usd"],
            "코어 하한 부족 ($)": row["core_floor_gap_usd"],
            "코어 목표 부족 ($)": row["core_target_gap_usd"],
            "현금 확보 부족 ($)": row["cash_gap_usd"],
            "QLD 상한 초과 ($)": row["qld_cap_excess_usd"],
            "CTA·GDE 등 기존 축 평가액 ($)": row["retiring_value_usd"],
        } for row in comparisons], hide_index=True, width="stretch")
    with st.expander("월별 자산 배분 내역"):
        if allocations:
            st.dataframe(allocations, hide_index=True, width="stretch")
        else:
            st.caption("입력한 적립금이 모두 0입니다.")


def render_core_transition_panel(st, *, allocation=None, observed_at=None, policy_snapshot=None):
    with st.expander("영구 코어 단계 교체안 · 밴드 비교와 6개월 적립금"):
        try:
            reviewed = build_core_transition_stage()
            steps = reviewed["stage_percentages"]
            baseline = build_core_transition_stage(steps[0])
            destination = build_core_transition_stage(steps[-1])
            selected = st.selectbox("검토할 교체 진척률", steps, index=steps.index(reviewed["progress_pct"]),
                                    format_func=lambda value: f"{value:g}%", key="core_transition_stage")
            stage = build_core_transition_stage(selected)
        except ValueError:
            st.error("현재 정책과 교체안의 버전·단계·밴드를 확인해야 비교할 수 있습니다.")
            return
        next_step = reviewed["next_review_pct"]
        progress = f"정책에 기록된 검토 단계 {reviewed['reviewed_progress_pct']:g}%"
        if next_step is not None:
            progress += f" · 다음 검토 {next_step:g}%"
        st.caption(f"{stage['candidate_version']} · {progress}. 선택값은 비교용입니다. "
                   "새 단계의 적용은 근거 검토와 승인을 거칩니다.")
        st.dataframe(_bands_table(baseline, stage, destination), hide_index=True, width="stretch")
        render_transition_tactics(stage, allocation=allocation)
        _render_contributions(st, baseline, stage, destination, allocation, observed_at, policy_snapshot)
