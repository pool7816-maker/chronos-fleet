from copy import deepcopy
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest

import broker_task_policy as policy

NOW=datetime(2026,11,11,12,tzinfo=timezone.utc)
ROOT=Path(r'D:\chronos-fleet')


def xml(configured=False):
    ns=policy.NS['t']
    def child(parent,name,text=None):
        node=ET.SubElement(parent,'{'+ns+'}'+name);node.text=text;return node
    task=ET.Element('{'+ns+'}Task',{'version':'1.2'})
    triggers=child(task,'Triggers');daily=child(triggers,'CalendarTrigger')
    child(daily,'StartBoundary','2026-11-01T10:20:00+09:00')
    child(child(daily,'ScheduleByDay'),'DaysInterval','1')
    child(child(triggers,'BootTrigger'),'Delay','PT3M')
    principal=child(child(task,'Principals'),'Principal');child(principal,'UserId','S-1-5-19')
    settings=child(task,'Settings')
    for name,text in {'MultipleInstancesPolicy':'IgnoreNew','StartWhenAvailable':'true','WakeToRun':'false',
                      'ExecutionTimeLimit':'PT10M','DisallowStartIfOnBatteries':'false','StopIfGoingOnBatteries':'false'}.items():
        child(settings,name,text)
    if configured:
        retry=child(settings,'RestartOnFailure');child(retry,'Interval','PT3M');child(retry,'Count','3')
    action=child(child(task,'Actions'),'Exec')
    child(action,'Command',str(ROOT/'venv/Scripts/python.exe'))
    child(action,'WorkingDirectory',str(ROOT))
    child(action,'Arguments',policy.arguments(ROOT,'a'*64)+(policy.FLAG if configured else ''))
    return ET.tostring(task,encoding='unicode')


def view(configured=False):
    return {'xml':xml(configured),'security':'synthetic ACL','state':3,'instances':0,
            'next_run_at':(NOW+timedelta(hours=12)).isoformat(),
            'principal':{'user_id':'S-1-5-19','logon_type':5,'run_level':0}}


def test_policy_only_adds_current_day_and_bounded_failure_retry():
    before=view();plan=policy.make_plan(before,ROOT,'b'*40,'a'*64,now=NOW)
    assert plan['restart_count']==3 and plan['restart_interval']=='PT3M' and not plan['start_task']
    assert policy.definition(xml(),mask_policy=True)==policy.definition(xml(True),mask_policy=True)
    class Backend:
        current=before
        def probe(self):return deepcopy(self.current)
        def update(self,plan):self.current=view(True)
    saved=[]
    result=policy.apply(plan,Backend(),now=NOW,save=lambda *v:saved.append(v))
    assert result['completed'] and result['schedule_unchanged'] and not result['task_started'] and len(saved)==2


@pytest.mark.parametrize('field,changed',[('state',4),('instances',1),('next_run_at',(NOW+timedelta(minutes=3)).isoformat())])
def test_inflight_or_imminent_task_is_never_replaced(field,changed):
    value=view();value[field]=changed
    with pytest.raises(ValueError):policy.make_plan(value,ROOT,'b'*40,'a'*64,now=NOW)


def test_changed_action_identity_or_retry_bound_is_rejected():
    for original,replacement in [('PT3M','PT1M'),('S-1-5-19','S-1-5-18'),('PT10M','PT0S'),('--max-window-days 7','--max-window-days 31')]:
        with pytest.raises(ValueError):policy.validate(xml(True).replace(original,replacement),ROOT,'a'*64)
    plan=policy.make_plan(view(),ROOT,'b'*40,'a'*64,now=NOW)
    class Backend:
        def probe(self):return view()
        def update(self,_):pytest.fail('expired plan must not mutate a task')
    with pytest.raises(ValueError,match='EXPIRED'):
        policy.apply(plan,Backend(),now=NOW+timedelta(minutes=16),save=lambda *a:None)


def test_registered_xml_defaults_are_compared_through_the_same_com_definition():
    registered=xml()
    tree=ET.fromstring(registered)
    ET.SubElement(tree.find('t:Settings',policy.NS),'{'+policy.NS['t']+'}Enabled').text='true'
    normalized=ET.tostring(tree,encoding='unicode')
    assert normalized != registered
    task=SimpleNamespace(Xml=registered,Definition=SimpleNamespace(XmlText=normalized,
        Principal=SimpleNamespace(UserId='S-1-5-19',LogonType=5,RunLevel=0)),
        NextRunTime=NOW+timedelta(hours=12),State=3,
        GetSecurityDescriptor=lambda _: 'synthetic ACL',GetInstances=lambda _:SimpleNamespace(Count=0))
    backend=policy.WindowsBackend.__new__(policy.WindowsBackend)
    backend.folder=SimpleNamespace(GetTask=lambda _:task)
    actual=backend.probe()
    assert actual['registered_xml']==registered and actual['xml']==normalized
    assert policy.validate(actual['xml'],ROOT,'a'*64) is False


def test_registration_echoes_only_the_exact_existing_security_descriptor():
    security='synthetic existing ACL'
    before=xml();tree=ET.fromstring(xml(True))
    info=ET.SubElement(tree,'{'+policy.NS['t']+'}RegistrationInfo')
    echo=ET.SubElement(info,'{'+policy.NS['t']+'}SecurityDescriptor');echo.text=security
    old=ET.fromstring(before);ET.SubElement(old,'{'+policy.NS['t']+'}RegistrationInfo')
    before=ET.tostring(old,encoding='unicode')
    after=ET.tostring(tree,encoding='unicode')
    assert policy.definition(after,mask_policy=True,expected_security=security)==policy.definition(
        before,mask_policy=True,expected_security=security)
    echo.text='different ACL'
    with pytest.raises(ValueError,match='SECURITY_BINDING'):
        policy.definition(ET.tostring(tree,encoding='unicode'),mask_policy=True,expected_security=security)
    class Backend:
        calls=0
        def probe(self):
            self.calls+=1
            v=view(self.calls>1);v['xml']=after if self.calls>1 else before;v['security']=security
            return v
        def update(self,_):pass
    backend=Backend();plan=policy.make_plan(backend.probe(),ROOT,'b'*40,'a'*64,now=NOW)
    backend.calls=0
    assert policy.apply(plan,backend,now=NOW,save=lambda *a:None)['completed']
