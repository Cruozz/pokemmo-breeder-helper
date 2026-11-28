"""Run a command inside a Windows Job Object so a runaway child can never take the machine down.

Limits: 1 GB committed memory per process, CPU time per process (default 40 s, ``--cpu N`` for
planner-only runs), wall-clock timeout (default 60 s).
On timeout or exit the whole job is terminated, which also covers processes stuck in DLL teardown.
Usage: python run_limited.py [--timeout N] [--cpu N] -- <command> [args...]
"""
import ctypes, subprocess, sys, time
from ctypes import wintypes

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount", "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

class BASIC(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong), ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

class EXTENDED(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", BASIC), ("IoInfo", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

JOB_OBJECT_LIMIT_PROCESS_TIME = 0x2
JOB_OBJECT_LIMIT_PRIORITY_CLASS = 0x20
JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x100
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
BELOW_NORMAL_PRIORITY_CLASS = 0x4000
kernel32.CreateJobObjectW.restype = wintypes.HANDLE
kernel32.OpenProcess.restype = wintypes.HANDLE

args = sys.argv[1:]
timeout = 60.0
cpu_seconds = 40
while args[:1] in (["--timeout"], ["--cpu"]):
    if args[0] == "--timeout":
        timeout = float(args[1])
    else:
        cpu_seconds = int(args[1])
    args = args[2:]
if args[:1] == ["--"]:
    args = args[1:]
job = kernel32.CreateJobObjectW(None, None)
info = EXTENDED()
info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_PROCESS_TIME | JOB_OBJECT_LIMIT_PROCESS_MEMORY | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_PRIORITY_CLASS
info.BasicLimitInformation.PerProcessUserTimeLimit = cpu_seconds * 10_000_000
info.BasicLimitInformation.PriorityClass = BELOW_NORMAL_PRIORITY_CLASS
info.ProcessMemoryLimit = 1024 * 1024 * 1024
assert kernel32.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info)), ctypes.get_last_error()
CREATE_SUSPENDED = 0x4
process = subprocess.Popen(args, creationflags=CREATE_SUSPENDED)
handle = kernel32.OpenProcess(0x1F0FFF, False, process.pid)
assert kernel32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(handle)), ctypes.get_last_error()
ntdll = ctypes.WinDLL("ntdll")
ntdll.NtResumeProcess(wintypes.HANDLE(handle))
start = time.time()
code = None
while time.time() - start < timeout:
    code = process.poll()
    if code is not None:
        break
    time.sleep(0.2)
status = "exited" if code is not None else "TIMEOUT"
kernel32.TerminateJobObject(wintypes.HANDLE(job), 99)
kernel32.CloseHandle(wintypes.HANDLE(handle))
kernel32.CloseHandle(wintypes.HANDLE(job))
print(f"[run_limited] {status} code={code} after {time.time() - start:.1f}s", flush=True)
sys.exit(0 if code == 0 else 1)
