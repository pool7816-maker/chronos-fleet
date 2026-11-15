"""Create-only resume dispatch preserves the reviewed service collector actions."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import xml.etree.ElementTree as ET
from types import SimpleNamespace

import pytest

import resume_collection_tasks as resume
from tests.test_broker_task_policy import view as broker_view, ROOT

NOW = datetime(2026, 11, 15, 0, tzinfo=timezone.utc)


def market_view():
    view = broker_view(True)
    tree = ET.fromstring(view['xml'])
    triggers = tree.find('t:Triggers', resume.NS)
    daily = deepcopy(triggers[0]);triggers.clear()
    for hour in ('09', '15'):
        item = deepcopy(daily)
        item.find('t:StartBoundary', resume.NS).text = f'2026-11-01T{hour}:00:00+09:00'
        triggers.append(item)
    tree.find('t:Actions/t:Exec/t:Command', resume.NS).text = str(
        Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe')
    tree.find('t:Actions/t:Exec/t:Arguments', resume.NS).text = (
        '-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden '
        f'-File "{ROOT / "run_unattended.ps1"}" -Role COLLECTOR')
    tree.find('t:Settings/t:RestartOnFailure/t:Interval', resume.NS).text = 'PT1M'
    view['xml'] = ET.tostring(tree, encoding='unicode')
    return view


class Backend:
    def __init__(self):
        self.views = {resume.broker.NAME: broker_view(True),
                      'ChronosFleet_Unattended_COLLECTOR': market_view()}
        self.created = []

    def probe(self, name):return deepcopy(self.views.get(name))
    def normalize(self, xml):return xml
    def create(self, name, xml, security):
        assert name not in self.views
        self.created.append(name)
        self.views[name] = {'xml': xml, 'security': security,
                            'principal': deepcopy(broker_view(True)['principal'])}


def plan(backend):return resume.make_plan(backend, ROOT, 'b' * 40, 'a' * 64, now=NOW)


def test_resume_clones_only_the_two_reviewed_actions_and_preserves_original_tasks():
    backend = Backend();before = deepcopy(backend.views);reviewed = plan(backend)
    assert not backend.created and reviewed['start_task'] is False
    for entry in reviewed['entries']:
        tree = ET.fromstring(entry['xml'])
        event = tree.find('t:Triggers', resume.NS)
        assert len(event) == 1 and event[0].tag == resume.PREFIX + 'EventTrigger'
        assert event[0].findtext('t:Delay', namespaces=resume.NS) == 'PT3M'
        assert event[0].findtext('t:Subscription', namespaces=resume.NS) == resume.SUBSCRIPTION
        original = ET.fromstring(entry['source']['xml'])
        for path in ('t:Actions', 't:Principals', 't:Settings'):
            assert resume.broker.definition(ET.tostring(tree.find(path, resume.NS), encoding='unicode')) == (
                resume.broker.definition(ET.tostring(original.find(path, resume.NS), encoding='unicode')))
    saved = []
    result = resume.apply(reviewed, backend, now=NOW, save=lambda *v:saved.append(v))
    assert result['completed'] and not result['task_started'] and not result['natural_resume_observed']
    assert len(saved) == 2 and len(backend.created) == 2
    assert all(backend.views[name] == old for name, old in before.items())
    resume.apply(plan(backend), backend, now=NOW, save=lambda *v:None)
    assert len(backend.created) == 2


def test_all_source_bindings_checked_before_registering_any_task():
    for before_plan in (True, False):
        backend = Backend();reviewed = plan(backend)
        value = backend.views['ChronosFleet_Unattended_COLLECTOR']
        value['xml'] = value['xml'].replace('-Role COLLECTOR', '-Role SERVER')
        with pytest.raises(ValueError):
            if before_plan:plan(backend)
            else:resume.apply(reviewed, backend, now=NOW, save=lambda *v:None)
        assert backend.created == []


def test_unreviewed_existing_target_or_expired_plan_is_never_replaced():
    backend = Backend();reviewed = plan(backend)
    with pytest.raises(ValueError, match='EXPIRED'):
        resume.apply(reviewed, backend, now=NOW + timedelta(minutes=16), save=lambda *v:None)
    entry = reviewed['entries'][0]
    backend.views[entry['target_name']] = {'xml': entry['xml'].replace('PT3M', 'PT1M'),
        'security': entry['source']['security'], 'principal': entry['source']['principal']}
    with pytest.raises(ValueError, match='TARGET_EXISTS_DIFFERENT'):
        resume.apply(reviewed, backend, now=NOW, save=lambda *v:None)
    assert backend.created == []


def test_retry_arguments_and_acl_are_part_of_readback_binding():
    backend = Backend();entry = plan(backend)['entries'][0]
    exact = {'xml': entry['xml'], 'security': entry['source']['security']}
    assert resume.equivalent(exact, entry['xml'], exact['security'])
    changed = {**exact, 'xml': exact['xml'].replace('--include-current-day', '--skip-current-day')}
    assert not resume.equivalent(changed, entry['xml'], exact['security'])
    tree = ET.fromstring(exact['xml'])
    tree.find('t:Settings/t:RestartOnFailure/t:Count', resume.NS).text = '9'
    assert not resume.equivalent({**exact, 'xml': ET.tostring(tree, encoding='unicode')}, entry['xml'], exact['security'])
    assert not resume.equivalent({**exact, 'security': 'other'}, entry['xml'], exact['security'])


def test_scheduler_missing_task_is_distinct_from_permission_or_service_failure():
    pywintypes = pytest.importorskip('pywintypes')
    backend = resume.WindowsBackend.__new__(resume.WindowsBackend)
    for code in (-2147024894, -2147024891):
        def missing(_):raise pywintypes.com_error(-2147352567, 'COM exception', (0, None, None, None, 0, code), None)
        backend.folder = SimpleNamespace(GetTask=missing)
        if code == -2147024894:assert backend.probe('missing') is None
        else:
            with pytest.raises(pywintypes.com_error):backend.probe('denied')


def test_windows_acl_canonical_order_preserves_exact_grants_and_protection():
    pytest.importorskip('win32security')
    original='O:BAG:BAD:(A;ID;FR;;;BA)(A;ID;FR;;;SY)(A;;FR;;;LS)'
    canonical='O:BAG:BAD:AI(A;;FR;;;LS)(A;ID;FR;;;BA)(A;ID;FR;;;SY)'
    assert resume.same_security(canonical, original)
    for changed in (canonical.replace('FR;;;LS','FA;;;LS'), canonical.replace('O:BA','O:LS'),
                    canonical.replace('G:BA','G:LS'), canonical.replace('D:AI','D:PAI'),
                    canonical.replace('A;ID;FR;;;SY','A;;FR;;;SY'),
                    canonical.replace('(A;;FR;;;LS)','(D;;FR;;;LS)'),
                    canonical+'(A;;FR;;;LS)'):
        assert not resume.same_security(changed, original)
