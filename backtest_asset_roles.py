"""Phase 34 자산 역할 감사 CLI.

Stage B/C의 QLD·KMLM/CTA·SGOV·AVUV·스태킹 ETF를 실행한다. Yahoo 조정 종가를 읽지만
DB·config·UI에는 쓰지 않는다.
"""

from __future__ import annotations

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

import pandas as pd

from analyzers.asset_role_audit import (
    avuv_role_audit,
    gde_role_audit,
    qld_role_audit,
    rssb_role_audit,
    rssy_role_audit,
    series_manifest,
    sgov_role_audit,
    trend_sleeve_audit,
)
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


def _fmt_num(value, digits=3):
    return "N/A" if value is None else f"{value:.{digits}f}"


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


def _print_trend(result: dict) -> None:
    print("\n── KMLM·CTA 개별 역할 ──")
    for ticker, metrics in result["assets"].items():
        correlations = metrics["correlations"]
        excess = metrics["three_year_excess_vs_bil"]
        crisis = metrics["crisis_role"]
        print(
            f"  {ticker}: 상태={metrics['final_state']} "
            f"분산={metrics['diversification_state']} "
            f"SPY={_fmt_num(correlations['SPY']['median'])} "
            f"AGG={_fmt_num(correlations['AGG']['median'])} "
            f"TLT={_fmt_num(correlations['TLT']['median'])} "
            f"3Y초과={_fmt_pct(excess['excess_cagr'])} "
            f"위기={crisis['state']} "
            f"({crisis['positive_episodes']}/{crisis['episodes_measured']})"
        )

    redundancy = result["redundancy"]
    print(
        f"\n── KMLM·CTA 중복성: {redundancy['state']} "
        f"({redundancy['evidence_quality']}) ──"
    )
    for segment in ("full", "development", "oos"):
        metrics = (redundancy.get("metrics") or {}).get(segment)
        if not metrics:
            continue
        vol = metrics["annualized_volatility"]
        cvar = metrics["cvar5"]
        print(
            f"  {segment:11s} n={metrics['n']:4d} "
            f"corr={_fmt_num(metrics['rolling_corr']['median'])} "
            f"Δvol={_fmt_pct(vol['improvement_vs_best_single'])} "
            f"ΔCVaR5={_fmt_pct(cvar['improvement_vs_best_single'])} "
            f"redundant={metrics['redundant']}"
        )
    if redundancy.get("reasons"):
        print("  사유:", " | ".join(redundancy["reasons"]))

    counterfactual = result.get("fleet_counterfactual")
    if counterfactual:
        print(
            f"\n── 추세 슬리브 함대 반사실 "
            f"({counterfactual['evidence_quality']}) ──"
        )
        for label, delta in counterfactual["comparisons"].items():
            print(
                f"  10+10 대비 {label}: n={delta['n']} "
                f"ΔCAGR={_fmt_pct(delta['delta_cagr'])} "
                f"ΔMDD={_fmt_pct(delta['delta_mdd'])} "
                f"ΔCVaR5={_fmt_pct(delta['delta_cvar5'])} "
                f"ΔCalmar={_fmt_num(delta['delta_calmar'])}"
            )


def _print_sgov(result: dict) -> None:
    print("\n── SGOV 자본보존·유동성 기준선 역할 ──")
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
            f"vol21_p95={_fmt_pct(metrics['volatility_21d']['p95'])} "
            f"mdd63_worst={_fmt_pct(metrics['drawdown_63d']['worst'])} "
            f"vs_BIL={_fmt_pct(metrics['tracking_difference_annual'])} "
            f"pass={metrics['passed']}"
        )
    if result["reasons"]:
        print("  사유:", " | ".join(result["reasons"]))


def _print_avuv(result: dict) -> None:
    print("\n── AVUV 소형가치 proxy 역할 ──")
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
            f"β_small_value={_fmt_num(metrics['small_value_incremental_beta'])} "
            f"corr_IWN={_fmt_num(metrics['corr_to_iwn'])} "
            f"corr_SPY={_fmt_num(metrics['corr_to_spy'])}"
        )
    for block in result.get("relative_blocks", {}).get("blocks", []):
        print(
            f"  3Y block {block['block']}: {block['start']}~{block['end']} "
            f"초과={_fmt_pct(block['excess_cagr'])} "
            f"ΔMDD={_fmt_pct(block['mdd_difference'])} "
            f"fail_candidate={block['fail_candidate']}"
        )
    if result["reasons"]:
        print("  사유:", " | ".join(result["reasons"]))


def _print_preliminary_exposure(result: dict) -> None:
    print(f"\n── {result['ticker']} 제한 노출 감사 ──")
    print(
        f"상태: {result['final_state']} / 증거: {result['evidence_quality']} / "
        f"기준일: {result['asof']}"
    )
    for segment in ("full", "development", "oos"):
        metrics = result["metrics"].get(segment) or {}
        if not metrics:
            continue
        exposure = metrics.get("exposure") or metrics.get("spy_exposure") or {}
        betas = exposure.get("betas") or {"SPY": exposure.get("beta")}
        beta_text = ", ".join(
            f"{name}={_fmt_num(value)}" for name, value in betas.items()
        )
        residual_return = (
            exposure.get("alpha_annual")
            if "alpha_annual" in exposure
            else metrics.get("carry_residual_return_annual")
        )
        residual_vol = (
            exposure.get("residual_volatility_annual")
            if "residual_volatility_annual" in exposure
            else metrics.get("carry_residual_volatility_annual")
        )
        print(
            f"  {segment:11s} n={metrics['n']:4d} {beta_text} "
            f"alpha/resid_ret={_fmt_pct(residual_return)} "
            f"resid_vol={_fmt_pct(residual_vol)}"
        )
    print("  제한:", " | ".join(result["reasons"]))


def _write_snapshot(
    snapshot_dir: Path,
    asset: str,
    prices: dict[str, pd.Series],
    result: dict,
) -> dict[str, Path]:
    """한 실행의 실제 입력과 결과를 함께 보존한다."""
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    asof = result.get("asof") or "unknown"
    manifests = {
        ticker: series_manifest(series, ticker)
        for ticker, series in prices.items()
    }
    fingerprint = sha256(
        json.dumps(manifests, sort_keys=True).encode("utf-8")
    ).hexdigest()[:12]
    stem = f"phase34_{asset.lower()}_{asof}_{fingerprint}"
    csv_path = snapshot_dir / f"{stem}.prices.csv"
    json_path = snapshot_dir / f"{stem}.result.json"
    frame = pd.concat(prices, axis=1, join="outer").sort_index()
    frame.to_csv(csv_path, encoding="utf-8", float_format="%.12g")
    package = {
        "source": "Yahoo Finance",
        "auto_adjust": True,
        "asset": asset,
        "manifests": manifests,
        "result": result,
    }
    json_path.write_text(
        json.dumps(package, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {"prices": csv_path, "result": json_path}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 34 자산 역할 감사")
    parser.add_argument(
        "--asset",
        choices=("QLD", "TREND", "SGOV", "AVUV", "STACKED"),
        default="QLD",
    )
    parser.add_argument("--json", action="store_true", help="최종 결과 JSON 출력")
    parser.add_argument(
        "--snapshot-dir",
        type=Path,
        help="이번 실행의 입력 가격 CSV와 결과 JSON을 보존할 디렉터리",
    )
    args = parser.parse_args(argv)

    if args.asset == "QLD":
        needed = tuple(dict.fromkeys((*CORE_TICKERS, "QQQ", "SGOV")))
    elif args.asset == "TREND":
        needed = tuple(dict.fromkeys(
            (*CORE_TICKERS, "SPY", "AGG", "TLT", "BIL", "SGOV")
        ))
    elif args.asset == "SGOV":
        needed = ("SGOV", "BIL")
    elif args.asset == "AVUV":
        needed = ("AVUV", "IWN", "SPY")
    else:
        needed = (
            "RSSB", "RSSY", "GDE", "VT", "IEF", "TLT",
            "SPY", "AGG", "GLD", "KMLM", "CTA",
        )
    print("═" * 72)
    print(f"  Phase 34 ARA — {args.asset} 사전등록 역할 감사")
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
    if args.asset == "QLD":
        result = qld_role_audit(
            prices["QLD"],
            prices["QQQ"],
            fleet_prices=prices,
            target_weights=weights,
        )
        _print_qld(result)
    elif args.asset == "TREND":
        result = trend_sleeve_audit(
            prices["KMLM"],
            prices["CTA"],
            prices["SPY"],
            prices["AGG"],
            prices["TLT"],
            prices["BIL"],
            fleet_prices=prices,
            target_weights=weights,
        )
        _print_trend(result)
    elif args.asset == "SGOV":
        result = sgov_role_audit(prices["SGOV"], prices["BIL"])
        _print_sgov(result)
    elif args.asset == "AVUV":
        result = avuv_role_audit(
            prices["AVUV"],
            prices["IWN"],
            prices["SPY"],
        )
        _print_avuv(result)
    else:
        result = {
            "asset": "STACKED",
            "strategy_version": "phase34_stage_c_v1",
            "asof": min(
                prices[ticker].index[-1] for ticker in ("RSSB", "RSSY", "GDE")
            ).strftime("%Y-%m-%d"),
            "research_only": True,
            "assets": {
                "RSSB": rssb_role_audit(
                    prices["RSSB"], prices["VT"], prices["IEF"], prices["TLT"]
                ),
                "RSSY": rssy_role_audit(
                    prices["RSSY"], prices["SPY"], prices["AGG"],
                    prices["KMLM"], prices["CTA"],
                ),
                "GDE": gde_role_audit(
                    prices["GDE"], prices["SPY"], prices["GLD"]
                ),
            },
        }
        for asset_result in result["assets"].values():
            _print_preliminary_exposure(asset_result)
    if args.snapshot_dir:
        paths = _write_snapshot(
            args.snapshot_dir,
            args.asset,
            prices,
            result,
        )
        print(f"\n입력 스냅샷: {paths['prices']}")
        print(f"결과 스냅샷: {paths['result']}")
    if args.json:
        print("\n" + json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
