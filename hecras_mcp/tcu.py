"""HEC-RAS "Terms and Conditions for Use (TCU)" dialog handling + a run watchdog (Windows only).

``Ras.exe`` (VB6) sometimes shows a modal *Terms and Conditions for Use (TCU)* form —
window class ``ThunderRT6FormDC``, not a standard ``#32770`` dialog — which blocks a
headless ``Ras.exe -c`` run until someone clicks "I agree" + OK. ras-commander's
DialogWatchdog only sees ``#32770`` dialogs, so this module adds:

- ``find_tcu_windows()``      visible top-level windows whose title contains "Terms and Conditions"
- ``accept_tcu(hwnd)``        select the "I agree ..." option and press OK (opt-in, ``accept_tcu=true``)
- ``RunWatchdog``             background thread: accepts (or reports) the TCU, kills Ras processes on timeout

Pure ctypes (no pywin32 needed); every function is a no-op on non-Windows.
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes

IS_WIN = sys.platform == "win32"
TCU_TITLE = "Terms and Conditions"
BM_CLICK = 0x00F5
BM_SETCHECK = 0x00F1
BST_CHECKED = 1
WM_CLOSE = 0x0010

if IS_WIN:
    _u32 = ctypes.windll.user32
    _k32 = ctypes.windll.kernel32
    _EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    # 64-bit handles: without argtypes ctypes truncates HWNDs to 32 bit and every call silently fails
    _u32.EnumWindows.argtypes = [_EnumProc, wintypes.LPARAM]
    _u32.EnumChildWindows.argtypes = [wintypes.HWND, _EnumProc, wintypes.LPARAM]
    _u32.IsWindowVisible.argtypes = [wintypes.HWND]
    _u32.IsWindowVisible.restype = wintypes.BOOL
    _u32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _u32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _u32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _u32.SendMessageW.restype = ctypes.c_ssize_t
    _k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]


def _text(hwnd) -> str:
    n = _u32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    _u32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _pid_of(hwnd) -> int:
    pid = wintypes.DWORD()
    _u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def find_tcu_windows() -> list[tuple[int, int, str]]:
    """``[(hwnd, pid, title)]`` of visible windows whose title contains the TCU marker."""
    if not IS_WIN:
        return []
    found: list[tuple[int, int, str]] = []

    def cb(hwnd, _):
        if _u32.IsWindowVisible(hwnd):
            t = _text(hwnd)
            if TCU_TITLE.lower() in t.lower():
                found.append((int(hwnd), _pid_of(hwnd), t))
        return True

    _u32.EnumWindows(_EnumProc(cb), 0)
    return found


def _children(hwnd) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []

    def cb(child, _):
        out.append((int(child), _text(child)))
        return True

    _u32.EnumChildWindows(hwnd, _EnumProc(cb), 0)
    return out


def accept_tcu(hwnd: int) -> bool:
    """Page through the TCU form ("Next ..." until OK is enabled), select "I agree ...", press OK.

    Returns True when the controls were found and OK was pressed while enabled.
    """
    if not IS_WIN:
        return False
    agree = ok = nxt = None
    for child, text in _children(hwnd):
        low = text.strip().lower()
        if low.startswith("i agree") and agree is None:
            agree = child
        elif low == "ok" and ok is None:
            ok = child
        elif low.startswith("next") and nxt is None:
            nxt = child
    if agree is None or ok is None:
        return False
    _u32.IsWindowEnabled.argtypes = [wintypes.HWND]
    for _ in range(12):  # OK stays disabled until every page of the terms has been shown
        if _u32.IsWindowEnabled(ok):
            break
        if nxt is None:
            break
        _u32.SendMessageW(nxt, BM_CLICK, 0, 0)
        time.sleep(0.4)
    _u32.SendMessageW(agree, BM_SETCHECK, BST_CHECKED, 0)
    _u32.SendMessageW(agree, BM_CLICK, 0, 0)
    time.sleep(0.3)
    if not _u32.IsWindowEnabled(ok):
        return False
    _u32.SendMessageW(ok, BM_CLICK, 0, 0)
    return True


def kill_pid(pid: int) -> bool:
    """Terminate one process (best effort). Used for TCU-blocked or timed-out Ras.exe."""
    if not IS_WIN:
        try:
            os.kill(pid, 9)
            return True
        except OSError:
            return False
    h = _k32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
    if not h:
        return False
    try:
        return bool(_k32.TerminateProcess(h, 1))
    finally:
        _k32.CloseHandle(h)


def ras_pids() -> list[int]:
    """PIDs of running HEC-RAS engine processes (Ras.exe / RasUnsteady.exe / RasSteady.exe / RasGeomPreprocess.exe)."""
    try:
        import psutil  # dependency of ras-commander
    except ImportError:
        return []
    names = {"ras.exe", "rasunsteady.exe", "rassteady.exe", "rasgeompreprocess.exe", "rasunsteadysediment.exe"}
    out = []
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower() in names:
                out.append(p.pid)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return out


class RunWatchdog:
    """Watch a headless run: accept (or report) the TCU dialog, kill HEC-RAS on timeout.

    ``events`` collects what happened (``tcu_accepted``, ``tcu_blocked``, ``timeout``) for the
    tool return. Only processes that appeared AFTER ``start()`` are killed.
    """

    def __init__(self, accept: bool = True, timeout_s: float | None = None, interval_s: float = 2.0):
        self.accept = accept
        self.timeout_s = timeout_s
        self.interval_s = interval_s
        self.events: list[dict] = []
        self.timed_out = False
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._t0 = 0.0
        self._pre = set()

    def start(self) -> None:
        self._t0 = time.time()
        self._pre = set(ras_pids())
        self._thread = threading.Thread(target=self._loop, daemon=True, name="hecras-run-watchdog")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _new_pids(self) -> list[int]:
        return [p for p in ras_pids() if p not in self._pre]

    def _loop(self) -> None:
        attempts: dict[int, int] = {}
        while not self._stop.wait(self.interval_s):
            wins = find_tcu_windows()
            open_now = {w[0] for w in wins}
            for gone in [h for h in attempts if h not in open_now]:
                self.events.append({"event": "tcu_closed", "hwnd": gone, "after_attempts": attempts.pop(gone),
                                    "t_s": round(time.time() - self._t0, 1)})
            for hwnd, pid, title in wins:
                now = round(time.time() - self._t0, 1)
                if not self.accept:
                    self.events.append({"event": "tcu_blocked", "pid": pid, "title": title, "t_s": now})
                    for p in self._new_pids():
                        kill_pid(p)
                    return
                n = attempts.get(hwnd, 0) + 1
                attempts[hwnd] = n
                ok = accept_tcu(hwnd)
                if n == 1 or ok:
                    self.events.append({"event": "tcu_accepted" if ok else "tcu_seen", "pid": pid,
                                        "title": title, "attempt": n, "t_s": now})
                if ok:  # give the form time to close before looking again
                    time.sleep(1.0)
            if self.timeout_s and time.time() - self._t0 > self.timeout_s:
                self.timed_out = True
                self.events.append({"event": "timeout", "timeout_s": self.timeout_s})
                for p in self._new_pids():
                    kill_pid(p)
                return
