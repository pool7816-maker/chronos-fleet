"""Reviewed update of the existing broker task: current-day reads and 3 retries."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import xml.etree.ElementTree as ET

from broker_collection_plan import KST
from platform_api_core import canonical, digest

from installation_paths import DATA_ROOT, FLEET_ROOT

NAME = "ChronosFleet_BrokerEvidence_Daily"
ROOT = FLEET_ROOT
SEED = DATA_ROOT / "broker-collection-state" / "seed.json"
FLAG = " --include-current-day"
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
CONTRACT = "chronos.broker_task_sync_policy.v1"


def require(condition, code):
    if not condition:
        raise ValueError("BROKER_TASK_" + code)


def arguments(root, seed_sha):
    return (f'-B -E -s -X utf8 "{root / "run_broker_collection.py"}" --seed "{SEED}" '
            f'--expected-seed-sha256 {seed_sha} --service --run --max-window-days 7')


def definition(xml, *, mask_policy=False, expected_security=None):
    tree = ET.fromstring(xml)
    if mask_policy:
        args = tree.find("t:Actions/t:Exec/t:Arguments", NS)
        if args is not None and (args.text or "").endswith(FLAG):
            args.text = args.text[:-len(FLAG)]
        settings = tree.find("t:Settings", NS)
        retry = settings.find("t:RestartOnFailure", NS)
        if retry is not None:
            settings.remove(retry)
        # RegisterTaskDefinition echoes the supplied, unchanged task ACL into
        # XML. Only that exact reviewed descriptor may be normalized away.
        info = tree.find("t:RegistrationInfo", NS)
        echo = info.find("t:SecurityDescriptor", NS) if info is not None else None
        if echo is not None and expected_security is not None:
            require(not echo.attrib and len(echo) == 0 and echo.text == expected_security, "SECURITY_BINDING")
            info.remove(echo)
    def project(node):
        return [node.tag, sorted(node.attrib.items()), (node.text or "").strip(), [project(c) for c in node]]
    return project(tree)


def validate(xml, root, seed_sha, *, configured=None):
    tree = ET.fromstring(xml)
    get = lambda path: tree.findtext(path, namespaces=NS)
    actions = tree.findall("t:Actions/*", NS)
    triggers = tree.findall("t:Triggers/*", NS)
    require(len(actions) == 1 and len(triggers) == 2, "POLICY_SCOPE")
    require(get("t:Actions/t:Exec/t:Command").casefold() == str(root / "venv/Scripts/python.exe").casefold()
            and get("t:Actions/t:Exec/t:WorkingDirectory").casefold() == str(root).casefold(), "ACTION")
    base = arguments(root, seed_sha)
    args = get("t:Actions/t:Exec/t:Arguments")
    require(args in (base, base + FLAG), "ARGUMENTS")
    require(get("t:Principals/t:Principal/t:UserId") in ("S-1-5-19", "LOCAL SERVICE", "NT AUTHORITY\\LOCAL SERVICE")
            and get("t:Principals/t:Principal/t:LogonType") in (None, "ServiceAccount")
            and get("t:Principals/t:Principal/t:RunLevel") in (None, "LeastPrivilege"), "PRINCIPAL")
    daily = tree.find("t:Triggers/t:CalendarTrigger", NS)
    boot = tree.find("t:Triggers/t:BootTrigger", NS)
    require(daily is not None and boot is not None, "TRIGGERS")
    start = datetime.fromisoformat(daily.findtext("t:StartBoundary", namespaces=NS))
    require(start.utcoffset() == timedelta(hours=9) and start.time().isoformat() == "10:20:00"
            and daily.findtext("t:ScheduleByDay/t:DaysInterval", namespaces=NS) == "1"
            and boot.findtext("t:Delay", namespaces=NS) == "PT3M", "TRIGGERS")
    require(all(t.findtext("t:Enabled", default="true", namespaces=NS) == "true"
                and t.find("t:Repetition", NS) is None for t in triggers), "TRIGGERS")
    require(get("t:Settings/t:MultipleInstancesPolicy") == "IgnoreNew"
            and get("t:Settings/t:StartWhenAvailable") == "true"
            and get("t:Settings/t:WakeToRun") in (None, "false")
            and get("t:Settings/t:ExecutionTimeLimit") == "PT10M"
            and get("t:Settings/t:DisallowStartIfOnBatteries") == "false"
            and get("t:Settings/t:StopIfGoingOnBatteries") == "false", "SETTINGS")
    retry = tree.find("t:Settings/t:RestartOnFailure", NS)
    enabled = args.endswith(FLAG)
    require((retry is None and not enabled) or (enabled and retry is not None
            and retry.findtext("t:Interval", namespaces=NS) == "PT3M"
            and retry.findtext("t:Count", namespaces=NS) == "3"), "RETRY_POLICY")
    if configured is not None:
        require(enabled == configured, "READBACK")
    return enabled


def make_plan(view, root, head, seed_sha, *, now):
    require(view["principal"]["user_id"] in ("S-1-5-19", "LOCAL SERVICE", "NT AUTHORITY\\LOCAL SERVICE")
            and view["principal"]["logon_type"] == 5 and view["principal"]["run_level"] == 0, "PRINCIPAL")
    configured = validate(view["xml"], root, seed_sha)
    require(view["state"] == 3 and view["instances"] == 0, "TASK_NOT_QUIET")
    require(datetime.fromisoformat(view["next_run_at"]) > now + timedelta(minutes=5), "TRIGGER_IMMINENT")
    return {"contract": CONTRACT, "root": str(root), "source_head": head, "seed_sha256": seed_sha,
            "created_at": now.isoformat(), "already_configured": configured,
            "existing": view, "new_arguments": arguments(root, seed_sha) + FLAG,
            "restart_count": 3, "restart_interval": "PT3M", "start_task": False,
            "change_triggers_or_principal": False}


class WindowsBackend:
    def __init__(self):
        import win32com.client
        self.scheduler = win32com.client.Dispatch("Schedule.Service")
        self.scheduler.Connect()
        self.folder = self.scheduler.GetFolder("\\")

    def probe(self):
        task = self.folder.GetTask(NAME)
        # Scheduler COM DATE fields are local wall time, even when pywin32
        # attaches its generic timezone wrapper.
        next_run = task.NextRunTime.replace(tzinfo=KST)
        # Task.Xml omits defaults and uses the scheduler's storage order. Its
        # Definition expands those same defaults when COM serializes a clone.
        # Compare Definition on both sides, preserving registered bytes as
        # evidence instead of allowing arbitrary XML/default differences.
        return {"xml": task.Definition.XmlText, "registered_xml": task.Xml,
                "security": task.GetSecurityDescriptor(7), "state": task.State,
                "instances": task.GetInstances(0).Count, "next_run_at": next_run.isoformat(),
                "principal": {"user_id": task.Definition.Principal.UserId,
                              "logon_type": task.Definition.Principal.LogonType,
                              "run_level": task.Definition.Principal.RunLevel}}

    def update(self, plan):
        value = self.scheduler.NewTask(0)
        value.XmlText = plan["existing"]["xml"]
        value.Actions.Item(1).Arguments = plan["new_arguments"]
        value.Settings.RestartInterval = plan["restart_interval"]
        value.Settings.RestartCount = plan["restart_count"]
        security = plan["existing"]["security"]
        require(definition(value.XmlText, mask_policy=True, expected_security=security)
                == definition(plan["existing"]["xml"], mask_policy=True, expected_security=security), "UNREVIEWED_DELTA")
        validate(value.XmlText, Path(plan["root"]), plan["seed_sha256"], configured=True)
        self.folder.RegisterTaskDefinition(NAME, value, 4 | 16 | 32, "S-1-5-19", None, 5, plan["existing"]["security"])


def apply(plan, backend, *, now, save):
    require(plan["contract"] == CONTRACT, "PLAN_CONTRACT")
    age = now - datetime.fromisoformat(plan["created_at"])
    require(timedelta(0) <= age <= timedelta(minutes=15), "PLAN_EXPIRED")
    before = backend.probe(); save("before.json", before)
    require(before == plan["existing"], "DEFINITION_CHANGED")
    require(before["state"] == 3 and before["instances"] == 0, "TASK_NOT_QUIET")
    if not plan["already_configured"]:
        backend.update(plan)
    after = backend.probe(); save("after.json", after)
    validate(after["xml"], Path(plan["root"]), plan["seed_sha256"], configured=True)
    require(after["security"] == before["security"]
            and definition(after["xml"], mask_policy=True, expected_security=before["security"])
            == definition(before["xml"], mask_policy=True, expected_security=before["security"]), "READBACK")
    return {"completed": True, "include_current_day": True, "restart_count": 3, "restart_interval": "PT3M",
            "schedule_unchanged": True, "principal_unchanged": True, "task_started": False}


def _save(path, value):
    from broker_review_store import _acl, _no_links, _secure_new
    _no_links(path.parent); _acl(path.parent)
    with path.open("x", encoding="utf-8") as f:
        f.write(canonical(value) + "\n")
    _secure_new(path, directory=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--expected-plan-sha256")
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args(argv)
    from broker_review_store import _no_links, _secure_new
    _no_links(ROOT); _no_links(SEED)
    git = lambda *values: subprocess.check_output(["git", "-C", str(ROOT), *values], text=True).strip()
    require(Path(__file__).resolve().parent == ROOT and git("branch", "--show-current") == "master"
            and git("rev-parse", "HEAD") == args.expected_head and not git("status", "--porcelain"), "INSTALLED_SOURCE")
    require(subprocess.check_output(["tzutil", "/g"], text=True).strip() == "Korea Standard Time", "KST_REQUIRED")
    seed_sha = hashlib.sha256(SEED.read_bytes()).hexdigest()
    backend = WindowsBackend(); now = datetime.now(timezone.utc)
    if not args.apply:
        require(args.output and not args.plan, "PLAN_OUTPUT_REQUIRED")
        plan = make_plan(backend.probe(), ROOT, args.expected_head, seed_sha, now=now)
        _save(args.output, plan)
        print(canonical({"plan_sha256": digest(plan), "writes": False})); return 0
    require(args.plan and args.expected_plan_sha256 and args.evidence, "REVIEWED_PLAN_REQUIRED")
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    require(digest(plan) == args.expected_plan_sha256 and plan["source_head"] == args.expected_head
            and plan["seed_sha256"] == seed_sha and Path(plan["root"]) == ROOT, "PLAN_BINDING")
    require(not args.evidence.resolve().is_relative_to(ROOT) and not (SEED.parent / "collection.lock").exists(), "TASK_NOT_QUIET")
    args.evidence.mkdir(exist_ok=False); _secure_new(args.evidence, directory=True)
    result = apply(plan, backend, now=now, save=lambda name, value: _save(args.evidence / name, value))
    _save(args.evidence / "result.json", result)
    print(canonical(result)); return 0


if __name__ == "__main__":
    raise SystemExit(main())
