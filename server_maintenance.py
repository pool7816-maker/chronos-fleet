"""Explicit reviewed server restart; default plan, no DB/settings/task replacement.

Task Scheduler's state cannot prove that a Python child exited. A stop may be
followed by termination of the exact reviewed process handle only. PID reuse,
another server, changed task/config/source or stale plans fail closed.
"""
from datetime import datetime, timezone
import argparse
import base64
import hashlib
import json
import ntpath
import os
from pathlib import Path
import subprocess
import socket
import time

from streamlit_recording import canonical, digest

CONTRACT = "chronos.server_maintenance.v1"
TOOLS = ("server_maintenance.py", "server_maintenance_windows.ps1")
CONFIGS = ("chronos.local.json", "chronos.server.local.json")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def instant(raw):
    value = datetime.fromisoformat(raw)
    require(value.utcoffset() is not None, "Timezone required")
    return value.astimezone(timezone.utc)


def same_path(a, b):
    return ntpath.normcase(ntpath.normpath(a)) == ntpath.normcase(ntpath.normpath(b))


def runtime(view, expected, *, running_code):
    health = view.get("health") or {}
    value = health.get("runtime") or {}
    require(health.get("service") == "chronos.platform.api.v1" and health.get("writes_enabled") is True
            and health.get("write_admission", {}).get("allowed") is True, "Healthy authenticated writer and fresh backup required")
    require(value.get("contract") == "chronos.server_instance.v1"
            and value.get("root_sha256") == expected["root_sha256"]
            and value.get("config_sha256") == expected["config_sha256"]
            and value.get("code_sha256") == running_code, "Server identity changed")
    require(type(value.get("pid")) is int and value["pid"] > 0 and isinstance(value.get("instance_id"), str), "Server PID/instance required")
    listeners, processes = view["listeners"], view["processes"]
    require(len(listeners) == 1 and listeners[0] == {"address":"127.0.0.1", "port":view["port"], "pid":value["pid"]}, "One localhost port owner plus authenticated service required")
    matches = [p for p in processes if p["pid"] == value["pid"]]
    require(len(matches) == 1 and len(processes) in (1,2), "One runtime and optional exact venv launcher required")
    process = matches[0]
    for member in processes:
        argv = member["argv"]
        require(len(argv) == 9 and same_path(argv[0], ntpath.join(view["root"], "venv", "Scripts", "python.exe"))
                and same_path(argv[4], ntpath.join(view["root"], "server_runtime.py"))
                and argv[1:4] == ["-B","-X","utf8"] and argv[5:] == ["--serve","--startup-wait-seconds","300","--enable-writes"], "Unexpected server command")
        require(member.get("creation_filetime") and member.get("image_sha256"), "Process creation/image binding required")
        if member["pid"] != process["pid"]:
            require(member["pid"] == process["parent_pid"] and same_path(member["image"], argv[0]), "Unrelated server process; no termination")
    return value, process


def make_plan(view, expected, running_code, *, now):
    require(view["task"]["bound"] is True and view["task"]["state"] != "Disabled", "Bound existing server task required")
    value, process = runtime(view, expected, running_code=running_code)
    return {"contract":CONTRACT, "created_at":now, "expires_seconds":900, "root":view["root"], "port":view["port"],
            "task":view["task"], "config_sha256":view["config_sha256"], "tool_sha256":view["tool_sha256"],
            "target_identity":expected, "running_identity":value, "process":process, "processes":view["processes"],
            "stop_task":True, "terminate_exact_orphan_if_needed":True, "start_existing_task_once":True,
            "task_definition_change":False, "db_write":False, "physical_reboot_or_logoff":False}


def check_binding(plan, view):
    require(view["root"] == plan["root"] and view["port"] == plan["port"]
            and view["config_sha256"] == plan["config_sha256"] and view["tool_sha256"] == plan["tool_sha256"]
            and view["target_identity"] == plan["target_identity"]
            and view["task"]["sha256"] == plan["task"]["sha256"] and view["task"]["bound"] is True,
            "Task, configuration or reviewed source changed")


def apply(plan, backend, *, now, evidence, clock=time.monotonic, sleep=time.sleep):
    require(plan["contract"] == CONTRACT and 0 <= (instant(now)-instant(plan["created_at"])).total_seconds() <= 900,
            "Maintenance plan expired")
    before = backend.probe(); evidence("before", before)
    check_binding(plan, before)
    identity, process = runtime(before, plan["target_identity"], running_code=plan["running_identity"]["code_sha256"])
    require(identity == plan["running_identity"] and process == plan["process"] and before["processes"] == plan["processes"], "Reviewed process changed")
    backend.stop_task(); evidence("task_stopped", {"task":plan["task"]["name"]})
    sleep(1)
    reviewed = [plan["process"], *[p for p in plan["processes"] if p["pid"] != plan["process"]["pid"]]]
    for member in reviewed:
        orphan = backend.process(member["pid"])
        if orphan is not None:
            require(orphan == member, "PID reused or orphan identity changed; no termination")
            backend.terminate_exact(orphan)
            evidence("exact_orphan_terminated", orphan)
    stopped = backend.probe(); evidence("stopped", stopped)
    check_binding(plan, stopped)
    require(not stopped["listeners"] and not stopped["processes"], "A server remains; do not create a second writer")
    backend.start_task(); evidence("start_requested", {"task":plan["task"]["name"]})
    started = clock()
    while True:
        after = backend.probe()
        check_binding(plan, after)
        if after.get("health"):
            new_identity, _ = runtime(after, plan["target_identity"], running_code=plan["target_identity"]["code_sha256"])
            require(new_identity["instance_id"] != identity["instance_id"], "Old server instance still running")
            evidence("verified", after)
            return {"completed":True, "old_pid":identity["pid"], "new_pid":new_identity["pid"],
                    "task_definition_changed":False, "config_changed":False, "financial_save_performed":False,
                    "backup_ready":True, "scope":"EXISTING_SERVER_RUNTIME_RESTART"}
        require(clock()-started < 45, "New server health not confirmed; inspect preserved evidence before retry")
        sleep(1)


def exclusive_json(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(canonical(value)+"\n"); stream.flush(); os.fsync(stream.fileno())


class WindowsBackend:
    def __init__(self, root):
        require(os.name == "nt", "Windows maintenance only")
        import server_runtime
        from server_lifecycle import expected_identity
        self.root = Path(root).resolve()
        self.config = server_runtime.load(self.root / "chronos.server.local.json")
        host = json.loads((self.root / "chronos.local.json").read_text(encoding="utf-8"))
        require(host["schema_version"] == 3 and host["write_policy"] == "API_ONLY" and host["host_role"] == "PRIMARY"
                and host["database_role"] == "PRODUCTION" and self.config["writes_enabled"] is True
                and host["writer_host"].casefold() == socket.gethostname().casefold()
                and same_path(host["db_path"], self.config["db_path"]), "Installed PRIMARY/API_ONLY writer required")
        self.port = self.config["port"]
        self.expected = expected_identity(self.root, self.config)

    def ps(self, action, **extra):
        request = base64.b64encode(canonical({"action":action,"root":str(self.root),"port":self.port,**extra}).encode()).decode()
        result = subprocess.run([str(Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"),
            "-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(Path(__file__).with_name(TOOLS[1])),
            "-RequestBase64",request], capture_output=True, timeout=25, encoding="utf-8", errors="strict",
            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        require(result.returncode == 0, "Windows maintenance adapter failed; no automatic retry")
        return json.loads(result.stdout.lstrip("\ufeff"))

    @staticmethod
    def handle_identity(pid, handle=None):
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]; kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetProcessTimes.argtypes = [wintypes.HANDLE,*([ctypes.POINTER(wintypes.FILETIME)]*4)]
        kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        own = handle is None
        handle = handle or kernel.OpenProcess(0x1000 | 0x00100000, False, pid)
        if not handle:
            if ctypes.get_last_error() == 87: return None
            raise ValueError("Cannot verify reviewed process handle")
        try:
            created, exited, ktime, utime = (wintypes.FILETIME() for _ in range(4))
            require(kernel.GetProcessTimes(handle,created,exited,ktime,utime), "Process time unavailable")
            size = wintypes.DWORD(32768); name = ctypes.create_unicode_buffer(size.value)
            require(kernel.QueryFullProcessImageNameW(handle,0,name,ctypes.byref(size)), "Process image unavailable")
            return {"creation_filetime":str((created.dwHighDateTime<<32)|created.dwLowDateTime), "image":name.value,
                    "image_sha256":hashlib.sha256(Path(name.value).read_bytes()).hexdigest()}
        finally:
            if own: kernel.CloseHandle(handle)

    def processes(self, rows):
        import ctypes
        from ctypes import wintypes
        shell = ctypes.WinDLL("shell32",use_last_error=True); kernel = ctypes.WinDLL("kernel32",use_last_error=True)
        shell.CommandLineToArgvW.argtypes=[wintypes.LPCWSTR,ctypes.POINTER(ctypes.c_int)]
        shell.CommandLineToArgvW.restype=ctypes.POINTER(wintypes.LPWSTR)
        kernel.LocalFree.argtypes=[wintypes.HLOCAL]
        result=[]
        for row in rows:
            identity = self.handle_identity(int(row["ProcessId"]))
            if identity is None: continue
            argc=ctypes.c_int(); pointer=shell.CommandLineToArgvW(row["CommandLine"],ctypes.byref(argc))
            require(bool(pointer), "Process arguments unavailable")
            try: argv=[pointer[i] for i in range(argc.value)]
            finally: kernel.LocalFree(pointer)
            result.append({"pid":int(row["ProcessId"]), "parent_pid":int(row["ParentProcessId"]), "argv":argv, **identity})
        return sorted(result, key=lambda p:p["pid"])

    def process(self, pid):
        values = self.processes([r for r in self.ps("process",pid=pid)["processes"] if r["ProcessId"] == pid])
        require(len(values) <= 1, "Ambiguous PID")
        return values[0] if values else None

    def probe(self):
        from server_lifecycle import expected_identity
        from streamlit_recording import HTTPSAPI, RecordingError
        raw = self.ps("inspect")
        listeners = [{"address":r["LocalAddress"],"port":int(r["LocalPort"]),"pid":int(r["OwningProcess"])} for r in raw["listeners"]]
        health = None
        health_error = None
        if listeners:
            try: health = HTTPSAPI(self.config["origin"], expected_config_sha256=self.expected["config_sha256"])("/api/v1/health")
            except RecordingError as exc: health_error=exc.code
        return {"root":str(self.root),"port":self.port,"task":raw["task"],"task_xml":raw["task_xml"],
                "listeners":listeners,"tcp_owner_observations":raw["tcp_owner_observations"],
                "processes":self.processes(raw["processes"]),"health":health,"health_error":health_error,
                "config_sha256":{name:hashlib.sha256((self.root/name).read_bytes()).hexdigest() for name in CONFIGS},
                "tool_sha256":{name:hashlib.sha256(Path(__file__).with_name(name).read_bytes().replace(b'\r\n',b'\n')).hexdigest() for name in TOOLS},
                "target_identity":expected_identity(self.root, self.config)}

    def stop_task(self): self.ps("stop")
    def start_task(self): self.ps("start")

    def terminate_exact(self, reviewed):
        import ctypes
        from ctypes import wintypes
        kernel=ctypes.WinDLL("kernel32",use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]; kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.TerminateProcess.argtypes=[wintypes.HANDLE,wintypes.UINT]
        kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        handle=kernel.OpenProcess(0x1000|0x00100000|1,False,reviewed["pid"])
        require(bool(handle), "Reviewed process handle unavailable")
        try:
            held=self.handle_identity(reviewed["pid"],handle)
            require(all(held[k] == reviewed[k] for k in held), "Held process identity changed; no termination")
            if kernel.WaitForSingleObject(handle,0) == 0: return
            current=self.process(reviewed["pid"])
            if current is None and kernel.WaitForSingleObject(handle,0) == 0: return
            require(current == reviewed, "Process arguments changed; no termination")
            require(kernel.TerminateProcess(handle,0), "Exact process termination failed")
            require(kernel.WaitForSingleObject(handle,5000) == 0, "Reviewed process exit unconfirmed")
        finally: kernel.CloseHandle(handle)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,required=True)
    parser.add_argument("--output",type=Path)
    parser.add_argument("--expected-running-code")
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--plan",type=Path)
    parser.add_argument("--expected-plan-sha256")
    parser.add_argument("--evidence",type=Path)
    args=parser.parse_args(argv)
    backend=WindowsBackend(args.root); now=datetime.now(timezone.utc).isoformat()
    if not args.apply:
        require(args.output and args.expected_running_code and not args.plan, "Explicit output and reviewed running code required")
        view=backend.probe(); plan=make_plan(view,backend.expected,args.expected_running_code,now=now)
        exclusive_json(args.output,plan)
        print(canonical({"plan":str(args.output),"sha256":digest(plan),"mutation_performed":False})); return 0
    require(args.plan and args.expected_plan_sha256 and args.evidence, "Exact saved plan SHA and new evidence directory required")
    from research_observations import read_json
    plan=read_json(args.plan.read_bytes())
    require(digest(plan) == args.expected_plan_sha256 and same_path(plan["root"],str(backend.root)), "Saved plan changed")
    require(not args.evidence.resolve().is_relative_to(backend.root), "Private evidence must stay outside the repository")
    args.evidence.mkdir(parents=True,exist_ok=False)
    lock=Path(backend.config["db_path"]).parent/"server-maintenance.lock"
    descriptor=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY)
    try:
        with os.fdopen(descriptor,"w",encoding="utf-8") as stream:
            stream.write(canonical({"pid":os.getpid(),"plan_sha256":digest(plan)})); stream.flush(); os.fsync(stream.fileno())
        sequence=0
        def evidence(stage,value):
            nonlocal sequence
            sequence+=1; exclusive_json(args.evidence/f"{sequence:02d}-{stage}.json",value)
        result=apply(plan,backend,now=now,evidence=evidence)
        exclusive_json(args.evidence/"result.json",result); print(canonical(result)); return 0
    except Exception as exc:
        exclusive_json(args.evidence/"failure.json",{"completed":False,"error_type":type(exc).__name__,"message":str(exc) if isinstance(exc,ValueError) else "Inspect preserved maintenance evidence"})
        raise
    finally:
        lock.unlink()  # Only this invocation's exclusive transient lock; evidence is KEEP_ALL.


if __name__ == "__main__":
    raise SystemExit(main())
