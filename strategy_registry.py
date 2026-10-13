"""전략·벤치마크 소비자가 정본 설정에서 파생해 쓰는 읽기 전용 레지스트리.

정책 숫자는 :mod:`config`가 권위다. 이 모듈은 화면·AI·연구 도구가 티커,
정책명, 전환 단계, 벤치마크를 다시 하드코딩하지 않도록 안정된 투영만 제공한다.
"""

from __future__ import annotations

from collections.abc import Mapping

from config import (
    ADAPTIVE_GROWTH_POLICY,
    BENCHMARKS,
    LEGACY_STRATEGY_POLICY,
    LIVE_STRATEGY_POLICY,
    PORTFOLIO_TICKERS,
    STRATEGY_MIGRATION_POLICY,
)


def policy_registry() -> dict[str, Mapping]:
    """현재 생산 정책과 봉인된 역사 정책을 버전으로 조회한다."""
    registry = {
        str(LEGACY_STRATEGY_POLICY["policy_version"]): LEGACY_STRATEGY_POLICY,
        str(ADAPTIVE_GROWTH_POLICY["policy_version"]): ADAPTIVE_GROWTH_POLICY,
    }
    # LIVE는 실행 투영이고 adaptive와 같은 버전을 쓴다. 같은 키로 상세 정책 메타를
    # 덮어쓰지 않으며, 향후 별도 버전일 때만 독립 항목으로 노출한다.
    live_version = str(LIVE_STRATEGY_POLICY["policy_version"])
    registry.setdefault(live_version, LIVE_STRATEGY_POLICY)
    return registry


def policy_display_name(version: object) -> str:
    raw = str(version or "—")
    policy = policy_registry().get(raw) or {}
    return str(policy.get("display_name_kr") or raw)


def production_policy_display_name() -> str:
    """현재 생산 정책의 정식 표시명. 과거 저장 식별자를 변경하지 않는다."""
    return policy_display_name(LIVE_STRATEGY_POLICY["policy_version"])


def canonical_migration_phase(value: object | None) -> str:
    raw = str(value or STRATEGY_MIGRATION_POLICY["default_phase"])
    aliases = STRATEGY_MIGRATION_POLICY.get("aliases") or {}
    return str(aliases.get(raw) or raw)


def migration_phase_label(value: object | None) -> str:
    canonical = canonical_migration_phase(value)
    labels = {
        str(item["code"]): str(item["label_kr"])
        for item in STRATEGY_MIGRATION_POLICY["phases"]
    }
    return labels.get(canonical, canonical.replace("_", " "))


def production_ticker_configs(*, include_monitors: bool = False) -> list[dict]:
    """adaptive 생산 정책의 Green 중심 자산을 기존 메타데이터와 결합한다."""
    metadata = {
        str(item["ticker"]): dict(item) for item in PORTFOLIO_TICKERS
    }
    targets: dict[str, float] = {
        str(ticker): float(band["target"])
        for ticker, band in ADAPTIVE_GROWTH_POLICY["permanent_core"].items()
    }
    for ticker, band in ADAPTIVE_GROWTH_POLICY["growth_by_state"]["Green"].items():
        if ticker != "CASH_EQUIV":
            targets[str(ticker)] = float(band["target"])

    result = []
    for ticker, weight in targets.items():
        row = metadata.get(ticker, {"ticker": ticker, "label_kr": ticker})
        result.append({**row, "weight": weight})
    if include_monitors:
        active = set(targets)
        result.extend(
            dict(item) for item in PORTFOLIO_TICKERS
            if str(item["ticker"]) not in active
        )
    return result


def production_weight_map_pct() -> dict[str, int | float]:
    """생산 정책 기본 비중을 화면 슬라이더용 % 단위로 반환한다."""
    result: dict[str, int | float] = {}
    for item in production_ticker_configs():
        value = float(item["weight"]) * 100.0
        result[str(item["ticker"])] = int(value) if value.is_integer() else value
    return result


def destination_asset_tickers() -> list[str]:
    """목적지 정책에 등장하는 거래 가능 자산을 정책 순서대로 반환한다."""
    ordered = list(ADAPTIVE_GROWTH_POLICY.get("permanent_core") or {})
    for block in (ADAPTIVE_GROWTH_POLICY.get("growth_by_state") or {}).values():
        for ticker in block:
            if ticker != "CASH_EQUIV" and ticker not in ordered:
                ordered.append(str(ticker))
    return ordered


def destination_strategic_tickers() -> set[str]:
    """위성 판정에서 제외할 목적지 자산·현금·레거시 슬리브 전체."""
    tickers = set(destination_asset_tickers())
    tickers.update(str(key) for key in (ADAPTIVE_GROWTH_POLICY.get("legacy_sleeve") or {}))
    tickers.update(
        str(key) for key in (
            (ADAPTIVE_GROWTH_POLICY.get("cash_equiv") or {}).get("components") or ()
        )
    )
    tickers.update({"CASH", "CASH_EQUIV"})
    return tickers


def decision_context_tickers() -> list[str]:
    """생산과 목적지의 합집합을 AI 설명용 안정 순서로 반환한다."""
    ordered = [str(item["ticker"]) for item in production_ticker_configs()]
    for ticker in destination_asset_tickers():
        if ticker not in ordered:
            ordered.append(ticker)
    return ordered


def benchmark_specs() -> list[dict]:
    return [dict(item) for item in BENCHMARKS]


def benchmark_primary_tickers() -> list[str]:
    """UI 선택에 쓸 벤치마크 대표 티커. 복합 BM은 이름을 사용한다."""
    out: list[str] = []
    for item in BENCHMARKS:
        tickers = dict(item.get("tickers") or {})
        if len(tickers) == 1:
            ticker = next(iter(tickers))
            if ticker not in out:
                out.append(str(ticker))
    return out
