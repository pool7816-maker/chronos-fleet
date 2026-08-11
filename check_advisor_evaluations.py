"""P47-G 대표질문 계약과 누적 ASK 감사 지표를 네트워크 없이 점검한다."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from advisor.audit import DEFAULT_AUDIT_PATH, read_advisor_audits, summarize_advisor_audits
from advisor.evaluation import EVALUATION_SCHEMA_VERSION, REPRESENTATIVE_QUESTIONS


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-path", type=Path, default=DEFAULT_AUDIT_PATH)
    args = parser.parse_args()
    rows = read_advisor_audits(args.audit_path)
    result = {
        "schema_version": EVALUATION_SCHEMA_VERSION,
        "network_called": False,
        "representative_questions": list(REPRESENTATIVE_QUESTIONS),
        "audit_path": str(args.audit_path),
        "observation": summarize_advisor_audits(rows),
        "interpretation": {
            "fact_pass_requirement": "100% of graded structured calls",
            "minimum_graded_calls": 30,
            "minimum_per_representative_case": 5,
            "automatic_provider_switch": False,
            "strategy_authority_changed": False,
            "unstructured_provider": "NOT_GRADED_UNSTRUCTURED",
        },
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
