"""Versioned core-band projections for review. No portfolio reads, writes or orders."""

from collections.abc import Mapping
import hashlib
import json
import math
import re

from config import ADAPTIVE_GROWTH_POLICY, BOND_COMOVEMENT_POLICY, CORE_TRANSITION_POLICY, LEGACY_STRATEGY_POLICY


BAND_FIELDS = ("hard_floor", "soft_min", "target", "soft_max", "hard_cap")
_ZERO_BAND = dict.fromkeys(BAND_FIELDS, 0.0)


def _validated_bands(raw: Mapping) -> dict[str, dict[str, float]]:
    if not isinstance(raw, Mapping) or not raw:
        raise ValueError("코어 밴드가 필요합니다.")
    bands = {}
    for ticker, row in raw.items():
        if not isinstance(ticker, str) or not re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,14}", ticker):
            raise ValueError("코어 티커 코드를 확인하세요.")
        if not isinstance(row, Mapping):
            raise ValueError(f"{ticker} 밴드가 필요합니다.")
        values = [row.get(field) for field in BAND_FIELDS]
        if any(type(v) not in (int, float) or not 0 <= v <= 1 for v in values):
            raise ValueError(f"{ticker}의 다섯 밴드는 0~1 사이의 유한한 수여야 합니다.")
        if values != sorted(values) or row["target"] <= 0:
            raise ValueError(f"{ticker}의 목표 또는 밴드 순서를 확인하세요.")
        bands[ticker] = dict(zip(BAND_FIELDS, values))
    if not math.isclose(sum(b["target"] for b in bands.values()), 0.5, abs_tol=1e-12, rel_tol=0):
        raise ValueError("영구 코어 목표 합계는 50%여야 합니다.")
    return bands


def _review_schedule(profile: Mapping) -> tuple[tuple[int, ...], tuple[int, ...]]:
    schedule = profile.get("stage_percentages")
    reviewed = profile.get("reviewed_stages")
    step_limit = profile.get("max_step_pct")
    if type(step_limit) is not int or not 1 <= step_limit <= 25:
        raise ValueError("한 검토의 진행률 증분은 최대 25%p입니다.")
    if not isinstance(schedule, (list, tuple)) or len(schedule) < 2:
        raise ValueError("시작과 완료를 포함하는 단계 목록이 필요합니다.")
    if (any(type(pct) is not int for pct in schedule)
            or schedule[0] != 0 or schedule[-1] != 100
            or any(not 0 < end - start <= step_limit for start, end in zip(schedule, schedule[1:]))):
        raise ValueError("단계는 0%부터 100%까지 검토 한도 이내로 증가해야 합니다.")
    if (not isinstance(reviewed, (list, tuple)) or not reviewed
            or any(type(pct) is not int for pct in reviewed)
            or tuple(reviewed) != tuple(schedule[:len(reviewed)])):
        raise ValueError("검토 이력에는 0%부터 연속된 단계만 등록할 수 있습니다.")
    return tuple(schedule), tuple(reviewed)


def build_core_transition_stage(progress_pct: int | None = None, *, profile: Mapping | None = None) -> dict:
    """Project one registered stage of a role redesign, independently of production authority.

    ``progress_pct`` is a share of the planned change in each band, not of NAV.
    Missing at either endpoint means a zero band there. Old positions keep a
    separate row even at completion so callers can account for residual value.
    """
    profile = CORE_TRANSITION_POLICY if profile is None else profile
    base = ADAPTIVE_GROWTH_POLICY
    if not isinstance(profile, Mapping):
        raise ValueError("검토할 후보 정책이 필요합니다.")
    if (profile.get("base_policy_version") != base["policy_version"]
            or profile.get("base_policy_revision") != base["policy_revision"]):
        raise ValueError("기초 정책이 바뀌어 후보안 재검토가 필요합니다.")
    version = profile.get("candidate_version")
    if (not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", version)
            or version in (base["policy_version"], LEGACY_STRATEGY_POLICY["policy_version"])):
        raise ValueError("후보 정책의 독립 버전 식별자가 필요합니다.")
    if profile.get("authority") != "PLANNING_ONLY" or profile.get("orders_enabled") is not False:
        raise ValueError("코어 교체안은 검토 전용입니다.")

    schedule, reviewed = _review_schedule(profile)
    current = reviewed[-1]
    progress = current if progress_pct is None else progress_pct
    if type(progress) is not int or progress not in schedule:
        raise ValueError("등록된 검토 단계를 선택하세요.")
    start = _validated_bands(base["permanent_core"])
    end = _validated_bands(profile.get("target_core"))
    other_assets = set(base["legacy_sleeve"]) | set(base["cash_equiv"]["components"]) | {"CASH"}
    for state in base["growth_by_state"].values():
        other_assets.update(state)
    if other_assets.intersection(end):
        raise ValueError("가변·현금·구체제 자산은 코어에 중복 편입할 수 없습니다.")

    # The definition hash stays stable when a later review is recorded. Revised
    # endpoints, schedules or inherited bands produce distinguishable stages.
    definition = {key: value for key, value in profile.items() if key != "reviewed_stages"}
    definition["base_core"] = start
    encoded = json.dumps(definition, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))
    fingerprint = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    bands, roles = {}, {}
    for ticker in dict.fromkeys((*start, *end)):
        initial = start.get(ticker, _ZERO_BAND)
        final = end.get(ticker, _ZERO_BAND)
        bands[ticker] = {
            key: round(((100 - progress) * initial[key] + progress * final[key]) / 100, 12)
            for key in BAND_FIELDS
        }
        if ticker not in end:
            roles[ticker] = "RETIRED_RESIDUAL" if progress == 100 else "RETIRING"
        elif ticker not in start:
            roles[ticker] = "ENTERING" if progress else "PENDING_ENTRY"
        else:
            roles[ticker] = "UNCHANGED" if initial == final else "RESIZED"

    return {
        "candidate_version": version,
        "base_policy_version": base["policy_version"], "base_policy_revision": base["policy_revision"],
        "profile_sha256": fingerprint, "stage_id": f"{version}/{fingerprint}/{progress}",
        "authority": "PLANNING_ONLY", "orders_enabled": False,
        "progress_pct": progress, "stage_percentages": schedule, "reviewed_stages": reviewed,
        "reviewed_progress_pct": current,
        "next_review_pct": schedule[len(reviewed)] if len(reviewed) < len(schedule) else None,
        "bands": bands, "roles": roles,
        "new_buy_tickers": tuple(start if progress == 0 else end),
        "retiring_tickers": tuple(ticker for ticker in start if ticker not in end),
        "residual_tickers": tuple(ticker for ticker, role in roles.items() if role == "RETIRED_RESIDUAL"),
    }


def bond_research_rows(stage: Mapping) -> dict[str, dict[str, float]]:
    """Blend full B-1 research compositions, including fixed and retiring roles."""
    previous = BOND_COMOVEMENT_POLICY["research_targets"]
    candidate = CORE_TRANSITION_POLICY["bond_research_targets"]
    before_core = ADAPTIVE_GROWTH_POLICY["permanent_core"]
    after_core = CORE_TRANSITION_POLICY["target_core"]
    progress = stage["progress_pct"] / 100
    rows = {}
    if set(previous) != set(candidate):
        raise ValueError("채권 오버레이의 상태 목록이 일치해야 합니다.")
    for state, terminal in candidate.items():
        if not set(terminal) <= set(after_core) or not set(previous[state]) <= set(before_core):
            raise ValueError("각 오버레이는 해당 정책의 코어만 사용할 수 있습니다.")
        before = {ticker: band["target"] for ticker, band in before_core.items()} | previous[state]
        after = {ticker: band["target"] for ticker, band in after_core.items()} | terminal
        targets = {}
        for ticker, band in stage["bands"].items():
            target = round((1 - progress) * before.get(ticker, 0) + progress * after.get(ticker, 0), 12)
            if not band["hard_floor"] <= target <= band["hard_cap"]:
                raise ValueError(f"{state} · {ticker} 연구 목표가 단계 Hard 밴드를 벗어났습니다.")
            targets[ticker] = target
        if not math.isclose(sum(targets.values()), 0.5, rel_tol=0, abs_tol=1e-12):
            raise ValueError(f"{state} 연구 목표 합계는 50%여야 합니다.")
        rows[state] = targets
    return rows
