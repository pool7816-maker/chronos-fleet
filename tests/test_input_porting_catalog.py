"""Keep the design tied to real legacy consumers without importing the app."""
import ast
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_catalog_services_and_ui_mutations_are_accounted_for():
    catalog = json.loads((ROOT / "docs/PLATFORM_INPUT_CONTRACTS.json").read_text(encoding="utf-8"))
    assert catalog["runtime_routes_added"] is True and catalog["operating_schema_changed"] is False
    commands = catalog["commands"]
    assert len({item["code"] for item in commands}) == len(commands)
    existing = {item["code"] for item in commands if item["state"] == "EXISTING_V12"}
    assert existing == {"TRADE", "CASH", "DECISION"}
    from record_taxonomy import COMMAND_TYPES
    assert {item["code"] for item in commands if item["state"] in {"IMPLEMENTED_V13", "IMPLEMENTED_V15", "IMPLEMENTED_V16", "IMPLEMENTED_V17", "IMPLEMENTED_V18"}} == set(COMMAND_TYPES)
    services = {service for item in commands for service in item["services"]}
    services.update(catalog["tool_dispositions"])
    for service in services:
        module, function = service.split(":")
        tree = ast.parse((ROOT / (module.replace(".", "/") + ".py")).read_text(encoding="utf-8-sig"))
        assert function in {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}, service
    found = set()
    unknown = set()
    prefixes = ("save_", "update_", "delete_", "upsert_", "record_", "create_", "add_", "close_", "set_", "publish_", "change_")
    for base in ("pages", "ui"):
        for path in (ROOT / base).glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            imports = {name.asname or name.name: f"{node.module}:{name.name}"
                       for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for name in node.names}
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                    continue
                service = imports.get(node.func.id)
                if service in services:
                    found.add((path.relative_to(ROOT).as_posix(), service))
                elif service and service.split(":")[1].startswith(prefixes):
                    unknown.add(service)
    assert not unknown, f"New UI mutation needs a porting disposition: {sorted(unknown)}"
    assert found == {(row["file"], row["service"]) for row in catalog["source_calls"]}


def test_v12_source_remains_immutable_during_porting_design():
    catalog = json.loads((ROOT / "docs/PLATFORM_INPUT_CONTRACTS.json").read_text(encoding="utf-8"))
    source = (ROOT / "api_receipt_schema.py").read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(source).hexdigest() == catalog["immutable_v12_source_sha256"]
