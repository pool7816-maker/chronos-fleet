"""Plan, seal and restore a protected broker evidence capsule locally."""
import json
from pathlib import Path
import re

import broker_recovery_bundle as bundle
import broker_recovery_inventory as inventory
from broker_review_store import _secure_new
from probe_broker_readonly import _Parser
import recovery_vault as vault


BROKER_VAULT = vault.VaultFormat("chronos.encrypted_broker_recovery.v1", bundle.verify,
                                inventory.MAX_TOTAL_BYTES + bundle._MAX_MANIFEST,
                                25_000, 64 * 1024**2, protect_restored=_secure_new)


def main(argv=None):
    parser = _Parser(description=__doc__)
    parser.add_argument("operation", choices=("inventory", "seal", "restore", "upload", "download"))
    parser.add_argument("--expected-seed-sha256")
    parser.add_argument("--expected-config-sha256")
    parser.add_argument("--expected-inventory-sha256")
    parser.add_argument("--expected-manifest-sha256")
    parser.add_argument("--expected-plan-sha256")
    parser.add_argument("--expected-envelope-sha256")
    parser.add_argument("--kit", type=Path)
    parser.add_argument("--tool", type=Path)
    parser.add_argument("--recipient", type=Path)
    parser.add_argument("--identity", type=Path)
    parser.add_argument("--envelope", type=Path)
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--expected-profile-sha256")
    parser.add_argument("--remote-name")
    parser.add_argument("--target", type=Path)
    parser.add_argument("--apply", action="store_true")
    try:
        args = parser.parse_args(argv)
        if args.apply and args.target is None and args.operation != "upload":
            raise ValueError("NEW target required")
        if args.operation == "inventory":
            selected = inventory.capture_inventory(expected_seed_sha256=args.expected_seed_sha256,
                                                   expected_config_sha256=args.expected_config_sha256)
            result = bundle.plan(selected)
            if args.apply:
                result = bundle.pack(selected, args.target, expected_inventory_sha256=args.expected_inventory_sha256)
        elif args.operation == "seal":
            tool = vault.load_tool(args.tool)
            if args.apply:
                result = vault.seal(args.kit, args.recipient, tool, args.target,
                                   expected_manifest_sha256=args.expected_manifest_sha256,
                                   expected_plan_sha256=args.expected_plan_sha256, vault_format=BROKER_VAULT)
            else:
                plan, _, pin = vault.review(args.kit, args.recipient, tool,
                                             expected_manifest_sha256=args.expected_manifest_sha256,
                                             vault_format=BROKER_VAULT)
                result = {"plan_sha256": pin, **plan}
        elif args.operation == "restore":
            if args.apply:
                tool = vault.load_tool(args.tool)
                result = vault.restore(args.envelope, args.identity, tool, args.target,
                                      expected_envelope_sha256=args.expected_envelope_sha256,
                                      vault_format=BROKER_VAULT)
            else:
                vault.inspect_envelope(args.envelope, args.expected_envelope_sha256, vault_format=BROKER_VAULT)
                result = {"envelope_verified": True, "decrypted_verified": False}
        else:
            from broker_recovery_delivery import deliver, inspect_delivery, load_target, retrieve

            target = load_target(args.profile, expected_profile_sha256=args.expected_profile_sha256)
            pin = args.expected_envelope_sha256
            if args.operation == "upload":
                result = (deliver if args.apply else inspect_delivery)(args.envelope, target,
                                                                       expected_envelope_sha256=pin)
            else:
                if (not isinstance(args.remote_name, str)
                        or not re.fullmatch(r"chronos_private_[0-9a-f]{32}\.zip\.age\.json", args.remote_name)
                        or not isinstance(pin, str) or not re.fullmatch(r"[0-9a-f]{64}", pin)):
                    raise ValueError("BROKER_RECOVERY_DOWNLOAD_PIN")
                result = (retrieve(args.remote_name, target, args.target, expected_envelope_sha256=pin)
                          if args.apply else {"status": "PLAN_ONLY", "network_executed": False})
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, OverflowError):
        print(json.dumps({"status": "FAILED", "reason_code": "BROKER_RECOVERY_NOT_VERIFIED"}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
