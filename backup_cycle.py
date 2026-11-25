"""Explicit single-pass backup worker. Default is plan; scheduler supplies --apply.

No daemon, automatic rotation, remote deletion, database activation or AI calls.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from server_backup import absolute, create_backup, status, verify, sha256, _new_json
from drive_backup import load as load_delivery, upload
from installation_paths import relocated_path


def run(config, *, uploader=upload):
    from database import require_database_path
    from collect_runtime import _file_lock
    source = absolute(require_database_path())
    if source != absolute(config["db_path"]):
        raise ValueError("Backup worker database differs from reviewed installation")
    directory = absolute(config["backup_directory"])
    delivery = load_delivery(config["delivery_config"])
    with _file_lock(directory / 'backup-cycle.lock', wait=False):
        previous = status(directory)
        manifest = create_backup(source, directory,
                                 reuse_manifest=previous.get('manifest') if previous.get('available') else None)
        # Failure leaves the local bundle and the previous ACK. Never retime an old ACK.
        ack = uploader(manifest, delivery)
        value, _ = verify(manifest)
        if (ack.get('cloud_verified') is not True or ack.get('contract') != 'chronos.drive_backup.ack.v1'
                or ack.get('manifest_file') != manifest.name or ack.get('manifest_sha256') != sha256(manifest)
                or ack.get('database_sha256') != value['database_sha256']
                or ack.get('captured_at') != value['captured_at'] or ack.get('source_path') != str(source)
                or ack.get('root_folder_id') != delivery.get('root_folder_id')):
            raise ValueError('Provider acknowledgement does not belong to this snapshot/destination')
        acknowledgement = directory / ('ack_' + manifest.stem + '.json')
        _new_json(acknowledgement, ack)
    return {"manifest": str(manifest), "ack": str(acknowledgement),
            "cloud_verified": True, "rotation_executed": False, "full_restore_certified": False}


def load(path):
    value = json.loads(absolute(path).read_text(encoding="utf-8"))
    if (not isinstance(value, dict) or set(value) != {"schema_version", "db_path", "backup_directory", "delivery_config"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1):
        raise ValueError("Invalid private backup worker configuration")
    for name in ("db_path", "backup_directory", "delivery_config"):
        if not isinstance(value[name], str):
            raise ValueError("Absolute configured paths required")
        value[name] = str(relocated_path(value[name]))
        absolute(value[name])
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args(argv)
    try:
        config = load(args.config)
        if not args.apply:
            from database import require_database_path
            if absolute(require_database_path()) != absolute(config['db_path']):
                raise ValueError('Backup preflight database differs')
            load_delivery(config['delivery_config'])
        result = run(config) if args.apply else {"plan": "consistent snapshot/reuse + Drive provider ACK",
                    "database": config['db_path'], "network_executed": False, "writes": False,
                    "rotation_executed": False}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception:
        # The private helper may raise errors containing paths/tokens. Keep the job
        # failure generic and nonzero. Original/previous verified bundles survive.
        print(json.dumps({"ok": False, "error": "Backup cycle failed; previous ACK and local bundles preserved"}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
