"""Synthetic process handles/tasks. No real restart, network or operating DB."""
from copy import deepcopy

import pytest
import server_maintenance as maintenance

AT = "2026-11-04T10:00:00+00:00"


def view():
    root = r"D:\chronos-fleet"
    identity = dict(contract="chronos.server_instance.v1",root_sha256="a"*64,config_sha256="b"*64,code_sha256="c"*64)
    process = dict(pid=100,parent_pid=50,creation_filetime="123456",image=r"C:\Python314\python.exe",image_sha256="d"*64,
        argv=[root+r"\venv\Scripts\python.exe","-B","-X","utf8",root+r"\server_runtime.py","--serve","--startup-wait-seconds","300","--enable-writes"])
    return dict(root=root,port=8765,task=dict(name="ChronosFleet_Unattended_SERVER",state="Running",bound=True,sha256="e"*64),
        config_sha256={"host":"f"*64,"server":"b"*64},tool_sha256={"tool":"1"*64},target_identity=identity,
        listeners=[dict(address="127.0.0.1",port=8765,pid=100)],processes=[process],
        health=dict(service="chronos.platform.api.v1",writes_enabled=True,write_admission={"allowed":True},
                    runtime={**identity,"instance_id":"old-instance","started_at":AT,"pid":100}))


class Backend:
    def __init__(self, value, *, orphan=True):
        self.value=deepcopy(value); self.orphan=orphan; self.actions=[]; self.reused=False
    def probe(self): return deepcopy(self.value)
    def stop_task(self):
        self.actions.append("stop")
        if not self.orphan:
            self.value.update(processes=[],listeners=[],health=None)
    def process(self,pid):
        found=next((deepcopy(p) for p in self.value["processes"] if p["pid"]==pid),None)
        if self.reused and found: found["creation_filetime"]="reused"
        return found
    def terminate_exact(self,member):
        self.actions.append(("terminate",member["pid"]))
        self.value["processes"]=[p for p in self.value["processes"] if p["pid"] != member["pid"]]
        self.value["listeners"]=[]; self.value["health"]=None
    def start_task(self):
        self.actions.append("start")
        self.value=view(); self.value["health"]["runtime"].update(instance_id="new-instance",pid=101)
        self.value["processes"][0].update(pid=101,creation_filetime="123457")
        self.value["listeners"][0]["pid"]=101


def plan(value): return maintenance.make_plan(value,value["target_identity"],"c"*64,now=AT)


@pytest.mark.parametrize("orphan", [True,False])
def test_task_stop_and_exact_handle_exit_before_single_start(orphan):
    value=view(); original=deepcopy(value); reviewed=plan(value); backend=Backend(value,orphan=orphan); evidence=[]
    result=maintenance.apply(reviewed,backend,now=AT,evidence=lambda *x:evidence.append(x),sleep=lambda _:None)
    assert value==original and result["completed"] and not result["financial_save_performed"]
    assert backend.actions == (["stop",("terminate",100),"start"] if orphan else ["stop","start"])
    assert evidence[-1][0]=="verified" and not result["task_definition_changed"]


def test_exact_venv_parent_is_bound_and_unrelated_second_writer_is_refused():
    value=view(); launcher=deepcopy(value["processes"][0]); launcher.update(pid=50,parent_pid=25,image=launcher["argv"][0],creation_filetime="123455")
    value["processes"]=[launcher,value["processes"][0]]
    reviewed=plan(value); backend=Backend(value)
    maintenance.apply(reviewed,backend,now=AT,evidence=lambda *x:None,sleep=lambda _:None)
    assert backend.actions==["stop",("terminate",100),("terminate",50),"start"]
    value["processes"][0]["pid"]=77
    with pytest.raises(ValueError,match="Unrelated"): plan(value)


@pytest.mark.parametrize("change", ["task","config","source","tool","pid","instance","creation","image","listener","expired"])
def test_preflight_drift_never_stops_or_starts_a_task(change):
    value=view(); reviewed=plan(value); backend=Backend(value); now=AT
    if change=="task": backend.value["task"]["sha256"]="2"*64
    elif change=="config": backend.value["config_sha256"]["host"]="2"*64
    elif change=="source": backend.value["target_identity"]["code_sha256"]="2"*64
    elif change=="tool": backend.value["tool_sha256"]["tool"]="2"*64
    elif change=="pid": backend.value["health"]["runtime"]["pid"]=666
    elif change=="instance": backend.value["health"]["runtime"]["instance_id"]="unexpected"
    elif change=="creation": backend.value["processes"][0]["creation_filetime"]="other"
    elif change=="image": backend.value["processes"][0]["image_sha256"]="2"*64
    elif change=="listener": backend.value["listeners"].append(dict(address="0.0.0.0",port=8765,pid=100))
    else: now="2026-11-04T10:15:01+00:00"
    with pytest.raises(ValueError): maintenance.apply(reviewed,backend,now=now,evidence=lambda *x:None,sleep=lambda _:None)
    assert backend.actions==[]


def test_pid_reuse_after_task_stop_never_terminates_or_starts():
    value=view(); backend=Backend(value); backend.reused=True
    with pytest.raises(ValueError,match="PID reused"):
        maintenance.apply(plan(value),backend,now=AT,evidence=lambda *x:None,sleep=lambda _:None)
    assert backend.actions==["stop"]


def test_other_process_after_exit_blocks_a_duplicate_writer():
    value=view(); backend=Backend(value)
    original=backend.terminate_exact
    def leave_stranger(member):
        original(member)
        stranger=deepcopy(member); stranger["pid"]=999; backend.value["processes"].append(stranger)
    backend.terminate_exact=leave_stranger
    with pytest.raises(ValueError,match="second writer"):
        maintenance.apply(plan(value),backend,now=AT,evidence=lambda *x:None,sleep=lambda _:None)
    assert backend.actions==["stop",("terminate",100)]
