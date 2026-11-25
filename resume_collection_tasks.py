"""Reviewed, create-only resume dispatch for the two existing collectors."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

import broker_task_policy as broker
from platform_api_core import canonical, digest

from installation_paths import FLEET_ROOT

ROOT = FLEET_ROOT
CONTRACT = 'chronos.collection_resume_tasks.v1'
TASKS = {'ChronosFleet_BrokerEvidence_Daily': 'ChronosFleet_BrokerEvidence_Resume',
         'ChronosFleet_Unattended_COLLECTOR': 'ChronosFleet_Unattended_COLLECTOR_Resume'}
NS = broker.NS
PREFIX = '{' + NS['t'] + '}'
SUBSCRIPTION = ("<QueryList><Query Id=\"0\" Path=\"System\"><Select Path=\"System\">"
                "*[System[Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and EventID=1]]"
                '</Select></Query></QueryList>')


def require(condition, code):
    if not condition:raise ValueError('COLLECTION_RESUME_' + code)


def validate_source(name, view, root, seed_sha):
    require(name in TASKS and view is not None, 'SOURCE')
    require(view['principal'] == {'user_id': 'S-1-5-19', 'logon_type': 5, 'run_level': 0}
            or view['principal'] == {'user_id': 'LOCAL SERVICE', 'logon_type': 5, 'run_level': 0}
            or view['principal'] == {'user_id': 'NT AUTHORITY\\LOCAL SERVICE', 'logon_type': 5, 'run_level': 0}, 'PRINCIPAL')
    require(bool(view['security']), 'SECURITY')
    tree = ET.fromstring(view['xml'])
    get = lambda path: tree.findtext(path, namespaces=NS)
    require(get('t:Settings/t:Enabled') in (None, 'true'), 'DISABLED')
    if name == broker.NAME:
        broker.validate(view['xml'], root, seed_sha, configured=True)
        return
    require(len(tree.findall('t:Actions/*', NS)) == 1, 'ACTIONS')
    shell = str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe')
    arguments = ('-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden '
                 f'-File "{root / "run_unattended.ps1"}" -Role COLLECTOR')
    require(get('t:Actions/t:Exec/t:Command').casefold() == shell.casefold()
            and get('t:Actions/t:Exec/t:Arguments') == arguments
            and get('t:Actions/t:Exec/t:WorkingDirectory').casefold() == str(root).casefold(), 'ACTION')
    require(get('t:Principals/t:Principal/t:UserId') in ('S-1-5-19', 'LOCAL SERVICE', 'NT AUTHORITY\\LOCAL SERVICE')
            and get('t:Principals/t:Principal/t:LogonType') in (None, 'ServiceAccount')
            and get('t:Principals/t:Principal/t:RunLevel') in (None, 'LeastPrivilege'), 'PRINCIPAL')
    triggers = tree.findall('t:Triggers/*', NS)
    require(len(triggers) == 2 and all(t.tag == PREFIX + 'CalendarTrigger' for t in triggers), 'SOURCE_TRIGGERS')
    times = []
    for trigger in triggers:
        start = datetime.fromisoformat(trigger.findtext('t:StartBoundary', namespaces=NS))
        times.append(start.time().isoformat())
        require(start.utcoffset() == timedelta(hours=9)
                and trigger.findtext('t:ScheduleByDay/t:DaysInterval', namespaces=NS) == '1'
                and trigger.findtext('t:Enabled', default='true', namespaces=NS) == 'true'
                and trigger.find('t:Repetition', NS) is None, 'SOURCE_TRIGGERS')
    require(sorted(times) == ['09:00:00', '15:00:00'], 'SOURCE_TRIGGERS')
    require(get('t:Settings/t:MultipleInstancesPolicy') == 'IgnoreNew'
            and get('t:Settings/t:StartWhenAvailable') == 'true'
            and get('t:Settings/t:WakeToRun') in (None, 'false')
            and get('t:Settings/t:ExecutionTimeLimit') == 'PT10M'
            and get('t:Settings/t:RestartOnFailure/t:Count') == '3'
            and get('t:Settings/t:RestartOnFailure/t:Interval') == 'PT1M', 'SETTINGS')


def resume_xml(source, target):
    tree = ET.fromstring(source['xml'])
    triggers = tree.find('t:Triggers', NS)
    triggers.clear()
    event = ET.SubElement(triggers, PREFIX + 'EventTrigger')
    for name, value in (('Enabled', 'true'), ('Subscription', SUBSCRIPTION), ('Delay', 'PT3M')):
        ET.SubElement(event, PREFIX + name).text = value
    info = tree.find('t:RegistrationInfo', NS)
    if info is None:info = ET.SubElement(tree, PREFIX + 'RegistrationInfo')
    for name, value in (('URI', '\\' + target), ('Description', 'Chronos collection three minutes after system resume.')):
        node = info.find('t:' + name, NS)
        if node is None:node = ET.SubElement(info, PREFIX + name)
        node.text = value
    return ET.tostring(tree, encoding='unicode')


def same_security(actual, expected):
    if actual == expected:return True
    try:
        import win32security as security
        def project(value):
            descriptor = security.ConvertStringSecurityDescriptorToSecurityDescriptor(value, security.SDDL_REVISION_1)
            acl = descriptor.GetSecurityDescriptorDacl()
            require(acl is not None, 'SECURITY_BINDING')
            entries = [acl.GetAce(i) for i in range(acl.GetAceCount())]
            # Windows canonicalizes explicit grants before inherited grants and
            # echoes AUTO_INHERITED. Only all-allow ACLs can ignore ACE order;
            # masks, inheritance flags, counts, owner, group and protection stay bound.
            require(all(header[0] == security.ACCESS_ALLOWED_ACE_TYPE for header, _, _ in entries), 'SECURITY_BINDING')
            return (security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner()),
                    security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorGroup()),
                    descriptor.GetSecurityDescriptorControl()[0] & ~0x400,
                    sorted((header, mask, security.ConvertSidToStringSid(sid)) for header, mask, sid in entries))
        return project(actual) == project(expected)
    except (ImportError, ValueError, TypeError, AttributeError):return False
    except Exception:return False  # Invalid Windows descriptors cannot establish equivalence.


def equivalent(view, xml, security):
    def project(value):
        tree = ET.fromstring(value)
        info = tree.find('t:RegistrationInfo', NS)
        echo = info.find('t:SecurityDescriptor', NS) if info is not None else None
        if echo is not None:
            require(not echo.attrib and len(echo) == 0 and same_security(echo.text, security), 'SECURITY_BINDING')
            info.remove(echo)
        return broker.definition(ET.tostring(tree, encoding='unicode'))
    return view is not None and same_security(view['security'], security) and project(view['xml']) == project(xml)


def make_plan(backend, root, head, seed_sha, *, now):
    entries = []
    for name, target in TASKS.items():
        source = backend.probe(name)
        validate_source(name, source, root, seed_sha)
        xml = backend.normalize(resume_xml(source, target))
        existing = backend.probe(target)
        require(existing is None or equivalent(existing, xml, source['security']), 'TARGET_EXISTS_DIFFERENT')
        entries.append({'source_name': name, 'target_name': target, 'source': source, 'xml': xml,
                        'already_registered': existing is not None})
    return {'contract': CONTRACT, 'root': str(root), 'source_head': head, 'seed_sha256': seed_sha,
            'created_at': now.isoformat(), 'entries': entries, 'start_task': False,
            'change_original_tasks': False, 'delay': 'PT3M'}


def apply(plan, backend, *, now, save):
    require(plan['contract'] == CONTRACT and plan['delay'] == 'PT3M'
            and plan['start_task'] is False and plan['change_original_tasks'] is False, 'PLAN_CONTRACT')
    age = now - datetime.fromisoformat(plan['created_at'])
    require(timedelta(0) <= age <= timedelta(minutes=15), 'PLAN_EXPIRED')
    require([(e['source_name'], e['target_name']) for e in plan['entries']] == list(TASKS.items()), 'PLAN_SCOPE')
    # Validate every binding before any registration. Original tasks are never updated.
    for entry in plan['entries']:
        source = backend.probe(entry['source_name'])
        require(source == entry['source'], 'SOURCE_CHANGED')
        validate_source(entry['source_name'], source, Path(plan['root']), plan['seed_sha256'])
        require(backend.normalize(resume_xml(source, entry['target_name'])) == entry['xml'], 'PLAN_CHANGED')
        existing = backend.probe(entry['target_name'])
        require(existing is None or equivalent(existing, entry['xml'], source['security']), 'TARGET_EXISTS_DIFFERENT')
    for entry in plan['entries']:
        target, security = entry['target_name'], entry['source']['security']
        require(backend.probe(entry['source_name']) == entry['source'], 'SOURCE_CHANGED')
        if backend.probe(target) is None:backend.create(target, entry['xml'], security)
        after = backend.probe(target)
        save(target + '.json', after)
        require(equivalent(after, entry['xml'], security), 'READBACK')
        require(backend.probe(entry['source_name']) == entry['source'], 'ORIGINAL_CHANGED')
    return {'completed': True, 'task_names': list(TASKS.values()), 'delay': 'PT3M',
            'original_tasks_unchanged': True, 'task_started': False,
            'natural_resume_observed': False}


class WindowsBackend:
    def __init__(self):
        import win32com.client
        self.scheduler = win32com.client.Dispatch('Schedule.Service')
        self.scheduler.Connect()
        self.folder = self.scheduler.GetFolder('\\')

    def probe(self, name):
        import pywintypes
        try:task = self.folder.GetTask(name)
        except pywintypes.com_error as exc:
            missing = exc.hresult == -2147024894 or (
                exc.hresult == -2147352567 and exc.excepinfo and exc.excepinfo[5] == -2147024894)
            if missing:return None
            raise
        principal = task.Definition.Principal
        return {'xml': task.Definition.XmlText, 'security': task.GetSecurityDescriptor(7),
                'principal': {'user_id': principal.UserId, 'logon_type': principal.LogonType,
                              'run_level': principal.RunLevel}}

    def normalize(self, xml):
        definition = self.scheduler.NewTask(0);definition.XmlText = xml
        return definition.XmlText

    def create(self, name, xml, security):
        definition = self.scheduler.NewTask(0);definition.XmlText = xml
        # TASK_CREATE | DONT_ADD_PRINCIPAL_ACE | IGNORE_REGISTRATION_TRIGGERS.
        self.folder.RegisterTaskDefinition(name, definition, 2 | 16 | 32, 'S-1-5-19', None, 5, security)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-head', required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--plan', type=Path)
    parser.add_argument('--expected-plan-sha256')
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args(argv)
    from broker_review_store import _no_links, _secure_new
    _no_links(ROOT);_no_links(broker.SEED)
    git = lambda *values: subprocess.check_output(['git', '-C', str(ROOT), *values], text=True).strip()
    require(Path(__file__).resolve().parent == ROOT and git('branch', '--show-current') == 'master'
            and git('rev-parse', 'HEAD') == args.expected_head and not git('status', '--porcelain'), 'INSTALLED_SOURCE')
    require(subprocess.check_output(['tzutil', '/g'], text=True).strip() == 'Korea Standard Time', 'KST_REQUIRED')
    seed_sha = hashlib.sha256(broker.SEED.read_bytes()).hexdigest()
    backend = WindowsBackend();now = datetime.now(timezone.utc)
    if not args.apply:
        require(args.output and not args.plan, 'PLAN_OUTPUT_REQUIRED')
        plan = make_plan(backend, ROOT, args.expected_head, seed_sha, now=now)
        broker._save(args.output, plan)
        print(canonical({'plan_sha256': digest(plan), 'writes': False}));return 0
    require(args.plan and args.expected_plan_sha256 and args.evidence, 'REVIEWED_PLAN_REQUIRED')
    _no_links(args.plan)
    plan = json.loads(args.plan.read_text(encoding='utf-8'))
    require(digest(plan) == args.expected_plan_sha256 and plan['source_head'] == args.expected_head
            and plan['seed_sha256'] == seed_sha and Path(plan['root']) == ROOT, 'PLAN_BINDING')
    require(not args.evidence.resolve().is_relative_to(ROOT), 'PRIVATE_EVIDENCE_REQUIRED')
    args.evidence.mkdir(exist_ok=False);_secure_new(args.evidence, directory=True)
    result = apply(plan, backend, now=now, save=lambda name, value: broker._save(args.evidence / name, value))
    broker._save(args.evidence / 'result.json', result)
    print(canonical(result));return 0


if __name__ == '__main__':raise SystemExit(main())
