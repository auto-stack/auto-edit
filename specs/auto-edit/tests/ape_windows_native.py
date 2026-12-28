"""Native Windows desktop evidence for PLAN-039. Never import X11 here."""
from contextlib import contextmanager
import ctypes as c
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import subprocess
import threading
import time

import psutil
from PIL import ImageGrab


if os.name != "nt":
    raise ImportError("requires an interactive Windows desktop")

kernel = c.WinDLL("kernel32", use_last_error=True)
user = c.WinDLL("user32", use_last_error=True)


def api(library, name, result, *params):
    function = getattr(library, name)
    function.argtypes, function.restype = params, result
    return function


def must(value):
    if not value:
        raise c.WinError(c.get_last_error())
    return value


# Attach a suspended process before the first user instruction. The final
# cumulative process count makes a missing completion packet a failed test.
ptr, handle, dword = c.c_void_p, w.HANDLE, w.DWORD
create_job = api(kernel, "CreateJobObjectW", handle, ptr, w.LPCWSTR)
create_port = api(kernel, "CreateIoCompletionPort", handle, handle, handle, c.c_size_t, dword)
associate = api(kernel, "SetInformationJobObject", w.BOOL, handle, c.c_int, ptr, dword)
add_process = api(kernel, "AssignProcessToJobObject", w.BOOL, handle, handle)
query_job = api(kernel, "QueryInformationJobObject", w.BOOL, handle, c.c_int, ptr, dword, ptr)
end_job = api(kernel, "TerminateJobObject", w.BOOL, handle, dword)
close_handle = api(kernel, "CloseHandle", w.BOOL, handle)
read_packet = api(kernel, "GetQueuedCompletionStatus", w.BOOL, handle, ptr, ptr, ptr, dword)
post_packet = api(kernel, "PostQueuedCompletionStatus", w.BOOL, handle, dword, c.c_size_t, ptr)


class Port(c.Structure):
    _fields_ = [("key", ptr), ("port", handle)]


class Accounting(c.Structure):
    _fields_ = [("times", c.c_int64 * 4), ("faults", dword), ("total", dword),
                ("active", dword), ("terminated", dword)]


class ProcessTrace:
    def __init__(self, report):
        self.report = report
        self.events = report["job_events"] = []
        self.processes = report["processes"] = {}
        self.started = time.monotonic()
        self.job = must(create_job(None, None))
        self.port = None
        self.barrier = threading.Event()
        self.worker = threading.Thread(target=self._record, daemon=True)
        try:
            self.port = must(create_port(handle(-1), None, 0, 1))
            link = Port(1, self.port)
            must(associate(self.job, 7, c.byref(link), c.sizeof(link)))
            self.worker.start()
        except BaseException:
            self.close()
            raise

    def _record(self):
        code, key, value = dword(), c.c_size_t(), ptr()
        try:
            while True:
                must(read_packet(self.port, c.byref(code), c.byref(key), c.byref(value), 0xffffffff))
                if key.value == 2:
                    self.barrier.set()
                    continue
                if key.value == 3:
                    return
                pid = value.value
                kind = {6: "start", 7: "exit", 8: "abnormal", 4: "empty"}.get(code.value)
                if not kind:
                    continue
                event = dict(event=kind, pid=pid, seconds=time.monotonic() - self.started)
                self.events.append(event)
                if kind == "start":
                    # An unreadable child could be a very short-lived language
                    # server. Never count an incomplete trace as zero launches.
                    child = psutil.Process(pid)
                    exe = child.exe()
                    if not exe:
                        raise RuntimeError(f"missing executable for PID {pid}")
                    event.update(exe=exe, name=Path(exe).name)
                    self.processes[pid] = dict(start=event["seconds"], name=event["name"], argv=[exe])
                elif pid in self.processes:
                    self.processes[pid]["exit"] = event["seconds"]
        except BaseException as error:
            self.report["trace_error"] = repr(error)
            self.barrier.set()

    def checkpoint(self):
        self.barrier.clear()
        if self.worker.is_alive():
            must(post_packet(self.port, 0, 2, None))
            if not self.barrier.wait(0.5):
                raise RuntimeError("Windows process trace did not drain")
        if "trace_error" in self.report or not self.worker.is_alive():
            raise RuntimeError(self.report.get("trace_error", "Windows process trace stopped"))
        return [e for e in self.events if e["event"] == "start"]

    def verify(self):
        accounting = Accounting()
        deadline = time.monotonic() + 0.7
        while True:
            must(query_job(self.job, 1, c.byref(accounting), c.sizeof(accounting), None))
            starts = self.checkpoint()
            if not accounting.active and len(starts) == accounting.total:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Windows process trace incomplete: {len(starts)}/{accounting.total}, "
                                   f"{accounting.active} still active")
            time.sleep(0.01)
        self.report["job_total"] = accounting.total
        if not starts or starts[0]["pid"] != self.report["pid"]:
            raise RuntimeError("missing desktop start event")

    def close(self):
        if self.worker.is_alive():
            post_packet(self.port, 0, 3, None)
            self.worker.join(0.3)
        if self.port:
            close_handle(self.port)
        close_handle(self.job)


@contextmanager
def desktop(out, cmd, cwd, env, report):
    if not Path(cmd[0]).is_absolute() or not Path(cmd[0]).is_file():
        raise FileNotFoundError(f"prepare the Windows executable: {cmd[0]}")
    with (out / "program.log").open("wb") as log:
        trace = ProcessTrace(report)
        try:
            proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, creationflags=0x4)  # CREATE_SUSPENDED
            proc.job_trace = trace
            report["pid"] = proc.pid
            try:
                must(add_process(trace.job, handle(int(proc._handle))))
                trace.checkpoint()
                psutil.Process(proc.pid).resume()
                yield proc
            finally:
                try:
                    must(end_job(trace.job, 1))
                finally:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait(timeout=1)
                    report["launcher_exit"] = proc.returncode
                trace.verify()
        finally:
            trace.close()
            (out / "exec.jsonl").write_text("".join(json.dumps(e) + "\n" for e in trace.events),
                                            encoding="utf-8")


# Input and screenshots use the same native client rectangle. Never target
# another application's foreground window or a background render buffer.
enum_proc = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
enumerate_windows = api(user, "EnumWindows", w.BOOL, enum_proc, w.LPARAM)
visible = api(user, "IsWindowVisible", w.BOOL, w.HWND)
minimized = api(user, "IsIconic", w.BOOL, w.HWND)
owner = api(user, "GetWindowThreadProcessId", dword, w.HWND, ptr)
bounds = api(user, "GetClientRect", w.BOOL, w.HWND, ptr)
origin = api(user, "ClientToScreen", w.BOOL, w.HWND, ptr)
front = api(user, "GetForegroundWindow", w.HWND)
activate = api(user, "SetForegroundWindow", w.BOOL, w.HWND)
move_pointer = api(user, "SetCursorPos", w.BOOL, c.c_int, c.c_int)
point_window = api(user, "WindowFromPoint", w.HWND, w.POINT)
send = api(user, "SendInput", w.UINT, w.UINT, ptr, c.c_int)
dpi = api(user, "GetDpiForWindow", w.UINT, w.HWND)
user.SetProcessDPIAware()


def client(proc):
    choices = []
    members = {proc.pid, *(p.pid for p in psutil.Process(proc.pid).children(recursive=True))}

    @enum_proc
    def visit(hwnd, _):
        pid, area, start = dword(), w.RECT(), w.POINT()
        owner(hwnd, c.byref(pid))
        if (pid.value in members and visible(hwnd) and not minimized(hwnd)
                and bounds(hwnd, c.byref(area)) and origin(hwnd, c.byref(start))
                and area.right >= 600 and area.bottom >= 300):
            choices.append((area.right * area.bottom, hwnd, start.x, start.y, area.right, area.bottom))
        return True

    must(enumerate_windows(visit, 0))
    if not choices:
        raise RuntimeError("no visible Windows AutoEdit client")
    _, hwnd, x, y, width, height = max(choices)
    if hwnd != front():
        activate(hwnd)
        if front() != hwnd:
            raise RuntimeError("AutoEdit is not the foreground window")
    scale = dpi(hwnd) / 96
    if abs(scale - float(os.environ.get("AUTO_EDIT_TEST_SCALE", 1))) > .01:
        raise RuntimeError(f"set AUTO_EDIT_TEST_SCALE={scale} to match Windows DPI")
    return hwnd, x, y, width, height, scale


def screenshot(proc):
    hwnd, x, y, width, height, _ = client(proc)
    frame = ImageGrab.grab(bbox=(x, y, x + width, y + height), all_screens=True).convert("RGB")
    if front() != hwnd:
        raise RuntimeError("focus lost during screen capture")
    return frame


class Mouse(c.Structure):
    _fields_ = [("x", w.LONG), ("y", w.LONG), ("delta", dword), ("flags", dword),
                ("time", dword), ("extra", c.c_size_t)]


class Key(c.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", dword),
                ("time", dword), ("extra", c.c_size_t)]


class Payload(c.Union):
    _fields_ = [("mouse", Mouse), ("key", Key)]


class Input(c.Structure):
    _fields_ = [("type", dword), ("data", Payload)]


def inject(*events):
    batch = (Input * len(events))(*events)
    if send(len(events), batch, c.sizeof(Input)) != len(events):
        raise RuntimeError("SendInput failed or delivered a partial sequence")


def pointer(proc, x, y, *, click=False):
    hwnd, left, top, _, _, scale = client(proc)
    px, py = left + round(x * scale), top + round(y * scale)
    must(move_pointer(px, py))
    time.sleep(0.025)
    if point_window(w.POINT(px, py)) != hwnd or front() != hwnd:
        raise RuntimeError("the editor click target is covered")
    if click:
        inject(Input(0, Payload(mouse=Mouse(flags=2))), Input(0, Payload(mouse=Mouse(flags=4))))


def wheel(proc, direction):
    client(proc)
    inject(Input(0, Payload(mouse=Mouse(delta=direction * 120, flags=0x800))))


def keypress(proc, name, modifier=None):
    client(proc)
    specials = {"End": 0x23, "Home": 0x24, "Right": 0x27, "space": 0x20, "BackSpace": 8,
                "Control_L": 0x11, "Shift_L": 0x10, "bracketright": 0xDD}
    keys = [k for k in (modifier, name) if k]
    def event(key, up):
        vk = specials[key] if key in specials else ord(key.upper())
        return Input(1, Payload(key=Key(vk=vk, flags=(2 if up else 0) | int(key in ("End", "Home", "Right")))))
    inject(*(event(k, False) for k in keys), *(event(k, True) for k in reversed(keys)))
