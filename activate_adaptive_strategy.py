"""adaptive_growth_v2 생산 판단 전환 도구.

기본 실행은 읽기 전용 점검이다. ``--apply``에서만 지정 기록자·schema·백업을
확인한 뒤 정책 권위를 전환한다. 자동 주문·준비 플래그·보유수량은 바꾸지 않는다.
"""

from __future__ import annotations

import argparse
import json

from analyzers.strategy_transition import resolve_strategy_authority
from database import (
    activate_adaptive_production_transition,
    load_latest_strategy_policy_snapshot,
    load_strategy_migration_state,
)


def status() -> dict:
    snapshot = load_latest_strategy_policy_snapshot()
    migration = load_strategy_migration_state()
    return {
        "snapshot": {
            "as_of_date": (snapshot or {}).get("as_of_date"),
            "policy_version": (snapshot or {}).get("policy_version"),
            "live_policy_version": (snapshot or {}).get("live_policy_version"),
            "mode": (snapshot or {}).get("mode"),
            "migration_phase": (snapshot or {}).get("migration_phase"),
            "orders_enabled": (snapshot or {}).get("orders_enabled"),
        },
        "migration": {
            key: (migration or {}).get(key)
            for key in (
                "policy_version", "phase", "structure_ready",
                "momentum_ready", "execution_ready", "fully_live",
            )
        },
        "authority": resolve_strategy_authority(snapshot, migration),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--apply", action="store_true",
        help="백업 후 adaptive 생산 판단 전환을 실제 반영",
    )
    args = parser.parse_args()
    try:
        before = status()
    except Exception as exc:
        print(json.dumps({
            "ok": False,
            "mode": "APPLY" if args.apply else "CHECK_ONLY",
            "error": str(exc),
            "error_type": type(exc).__name__,
        }, ensure_ascii=False, indent=2))
        return 1
    if not args.apply:
        print(json.dumps({"mode": "CHECK_ONLY", "before": before}, ensure_ascii=False, indent=2))
        return 0

    from maintenance_guard import prepare_maintenance_apply

    try:
        preflight = prepare_maintenance_apply("activate_adaptive_strategy")
        result = activate_adaptive_production_transition()
        after = status()
    except Exception as exc:
        print(json.dumps({
            "ok": False,
            "mode": "APPLY",
            "error": str(exc),
            "error_type": type(exc).__name__,
        }, ensure_ascii=False, indent=2))
        return 1
    if not (after["authority"].get("adaptive_production")
            and after["authority"].get("orders_enabled") is False):
        raise RuntimeError("DB 반영 뒤 adaptive 생산·주문잠금 계약 검증에 실패했습니다.")
    print(json.dumps({
        "mode": "APPLIED",
        "backup_path": preflight.backup_path,
        "result": result,
        "after": after,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
