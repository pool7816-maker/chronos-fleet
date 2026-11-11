"""Read one protected reviewed settlement; print only non-personal diagnostics."""
import argparse
import json


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review_id", help="UUID of an explicitly registered protected review")
    args = parser.parse_args(argv)
    from platform_api_core import APIError
    from platform_broker_trades import _load
    try:
        value, _, _ = _load(args.review_id)
        eligible = value["fees_usd"] == "0"
        print(json.dumps({"status": "VERIFIED_FOR_PREVIEW" if eligible else "UNSUPPORTED_FEE_COHORT",
                          "settlement_basis": value["settlement_basis"], "filled_rows": len(value["fill_ids"]),
                          "rp_rows": len(value["rp_row_sha256s"]), "krw_basis": "UNVERIFIED",
                          "financial_records_written": 0, "broker_requests": 0}))
        return 0 if eligible else 1
    except APIError:
        print(json.dumps({"status": "REVIEW_UNAVAILABLE", "financial_records_written": 0, "broker_requests": 0}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
