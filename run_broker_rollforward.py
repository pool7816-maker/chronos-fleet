"""Activate or refresh protected broker review publication without a network read."""
import json
from pathlib import Path

from broker_collection_state import STATE_ROOT, _hash, _pin, collection_lock
from broker_review_store import _read
from broker_rollforward_store import _config, activate_rollforward, publish_rollforward
from probe_broker_readonly import _Parser


def main(argv=None):
    parser = _Parser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--config", type=Path)
    mode.add_argument("--refresh", action="store_true")
    parser.add_argument("--expected-config-sha256")
    parser.add_argument("--expected-seed-sha256", required=True)
    parser.add_argument("--apply", action="store_true")
    try:
        args = parser.parse_args(argv)
        seed = _pin(args.expected_seed_sha256)
        if args.config:
            raw = _read(args.config, limit=65_536)
            pin = _pin(args.expected_config_sha256)
            if _hash(raw) != pin:
                raise ValueError("ROLLFORWARD_CONFIG_PIN")
            _config(raw, seed)
            result = {"status": "PLAN_ONLY", "config_sha256": pin}
        else:
            if args.expected_config_sha256:
                raise ValueError("ROLLFORWARD_CONFIG_PIN")
            result = {"status": "PLAN_ONLY"}
        if args.apply:
            with collection_lock(state_root=STATE_ROOT) as lock:
                if args.config:
                    result = activate_rollforward(raw, expected_config_sha256=pin, seed_sha256=seed, lock=lock)
                else:
                    result = publish_rollforward(lock, seed_sha256=seed)
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        print(json.dumps({"status": "FAILED", "reason_code": "ROLLFORWARD_NOT_PUBLISHED"}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
