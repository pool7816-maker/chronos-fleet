"""Phase 34 자산 역할 감사 CLI.

현재 Stage B-1은 QLD만 실행한다. Yahoo 조정 종가를 읽지만 DB·config·UI에는
쓰지 않는다.
"""

from __future__ import annotations

import argparse
import json
import sys

import pandas as pd

from analyzers.asset_role_audit import qld_role_audit, series_manifest
from config import PORTFOLIO_TICKERS


CORE_TICKERS = tuple(
    row["ticker"] for row in PORTFOLIO_TICKERS if row.get("weight", 0) > 0
)


def _fetch_adjusted_close(ticker: str) -> pd.Series:
    import yfinance as yf

    history = yf.Ticker(ticker).history(period="max", auto_adjust=True)
    if history.empty or "Close" not in history:
        raise RuntimeError(f"{ticker} 조정 종가 이력 없음")
    close = history["Close"].dropna()
    close.index = close.index.normalize().tz_localize(None)
    close.name = ticker
    return close


def _fmt_pct(value):
    return "N/A" if value is None else f"{value * 100:+.2f}%"


def _print_qld(result: dict) -> None:
    print("\n── QLD 역할 충실도 ──")
    print(
        f"상태: {result['final_state']} / 증거: {result['evidence_quality']} / "
        f"기준일: {result['asof']}"
    )
    for segment in ("full", "development", "oos"):
        metrics = result["metrics"].get(segment) or {}
        if not metrics:
            continue
        print(
            f"  {segment:11s} n={metrics['n']:4d} "
            f"β={metrics['daily_beta']:.4f} "
            f"corr={metrics['corr_to_2x_qqq']:.6f} "
            f"up_capture={metrics['up_capture_63d_median']:.3f} "
            f"tracking={_fmt_pct(metrics['tracking_residual_annual'])} "
            f"pass={metrics['passed']}"
        )
    if result["reasons"]:
        print("  사유:", " | ".join(result["reasons"]))

    marginal = result.get("marginal_utility")
    if marginal:
        print(f"\n── QLD 함대 증분가치 ({marginal['evidence_quality']}) ──")
        print(f"  해석: {marginal['interpretation']}")
        for label, key in (("QLD→QQQ", "base_vs_qqq"),
                           ("QLD→SGOV", "base_vs_sgov")):
            value = marginal[key]
            print(
                f"  {label}: n={value['n']} "
                f"ΔCAGR={_fmt_pct(value['delta_cagr'])} "
                f"ΔMDD={_fmt_pct(value['delta_mdd'])} "
                f"ΔCVaR5={_fmt_pct(value['delta_cvar5'])} "
                f"ΔCalmar={value['delta_calmar']:+.3f}"
                if value["delta_calmar"] is not None else
                f"  {label}: 산출 불가"
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 34 자산 역할 감사")
    parser.add_argument("--asset", choices=("QLD",), default="QLD")
    parser.add_argument("--json", action="store_true", help="최종 결과 JSON 출력")
    args = parser.parse_args(argv)

    needed = tuple(dict.fromkeys((*CORE_TICKERS, "QQQ", "SGOV")))
    print("═" * 72)
    print("  Phase 34 ARA — QLD 사전등록 역할 감사")
    print("  DB 쓰기 0 / 생산 연결 0 / 임계값 사후 조정 금지")
    print("═" * 72)

    prices = {}
    try:
        for ticker in needed:
            prices[ticker] = _fetch_adjusted_close(ticker)
            manifest = series_manifest(prices[ticker], ticker)
            print(
                f"{ticker:5s} {manifest['start']}~{manifest['end']} "
                f"{manifest['rows']:5d} sha256={manifest['sha256'][:12]}"
            )
    except Exception as exc:
        print(f"❌ 데이터 수집 실패: {exc}")
        return 1

    weights = {
        row["ticker"]: float(row["weight"])
        for row in PORTFOLIO_TICKERS if row.get("weight", 0) > 0
    }
    result = qld_role_audit(
        prices["QLD"],
        prices["QQQ"],
        fleet_prices=prices,
        target_weights=weights,
    )
    _print_qld(result)
    if args.json:
        print("\n" + json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
