from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PID_FILE = DATA / "engine.pid"
STOP_FILE = DATA / "engine.stop"
STATUS_FILE = DATA / "engine_status.json"
LOG_FILE = ROOT / "logs" / "jarvis-engine.log"


def process_exists(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        process = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not process:
            return ctypes.get_last_error() == 5  # access denied means it exists but is not inspectable
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(process, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(process)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def current_pid() -> int | None:
    try:
        return int(PID_FILE.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def start() -> int:
    DATA.mkdir(parents=True, exist_ok=True)
    pid = current_pid()
    if pid and process_exists(pid):
        print(f"Jarvis is already running (PID {pid}).")
        return 0
    PID_FILE.unlink(missing_ok=True)
    STOP_FILE.unlink(missing_ok=True)
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    LAUNCHER_LOG_FILE = ROOT / "logs" / "jarvis-launcher-output.log"
    LAUNCHER_LOG_FILE.parent.mkdir(parents=True, exist_ok=True)

    with LAUNCHER_LOG_FILE.open("a", encoding="utf-8", buffering=1) as log_stream:
        process = subprocess.Popen(
            [sys.executable, str(ROOT / "engine.py"), "--root", str(ROOT)],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=log_stream,
            stderr=subprocess.STDOUT,
            creationflags=flags,
            close_fds=True,
        )
        print(f"Started Jarvis Python engine (PID {process.pid}).")
    print(f"Log: {LOG_FILE}")
    print("The engine runs without Chrome. Demo orders remain gated by Settings and MT5 permissions.")
    print("Use stop_jarvis.bat to shut it down.")
    return 0


def stop() -> int:
    pid = current_pid()
    if not pid or not process_exists(pid):
        PID_FILE.unlink(missing_ok=True)
        print("Jarvis engine is not running.")
        return 0
    DATA.mkdir(parents=True, exist_ok=True)
    STOP_FILE.write_text(datetime.now(timezone.utc).isoformat(), encoding="utf-8")
    print(f"Stop requested for Jarvis (PID {pid}); waiting for the current read-only cycle to finish.")
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if not process_exists(pid):
            PID_FILE.unlink(missing_ok=True)
            print("Jarvis stopped cleanly. Existing MT5 positions were left unchanged.")
            return 0
        time.sleep(0.5)
    print("Stop request is recorded, but the process is still finishing an MT5 read. Check again with status_jarvis.bat.")
    return 1


def show_status() -> int:
    pid = current_pid()
    running = bool(pid and process_exists(pid))
    print(f"Engine: {'RUNNING' if running else 'STOPPED'}" + (f" (PID {pid})" if running else ""))
    try:
        payload = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
        engine, connection = payload.get("engine", {}), payload.get("connection", {})
        snapshot_label = "MT5" if running else "Last MT5 snapshot"
        print(f"Cycle: {engine.get('cycle', 'n/a')} | {snapshot_label}: {connection.get('state', 'UNKNOWN')} | Orders: {engine.get('order_placement', 'LOCKED')}")
        if payload.get("timestamp"):
            stamp = datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            sast = timezone(timedelta(hours=2), "SAST")
            print(f"Snapshot time: {stamp.astimezone(sast):%Y-%m-%d %H:%M:%S %Z}")
        if connection.get("reason"):
            print(f"MT5 status: {connection['reason']}")
        for row in engine.get("last_decisions", []):
            print(f"{row.get('instrument')} {row.get('profile')}: {row.get('decision')} - {row.get('reason')}")
    except (OSError, ValueError, TypeError):
        pass
    print(f"Log: {LOG_FILE}")
    return 0


def main() -> int:
    action = sys.argv[1].lower() if len(sys.argv) > 1 else "status"
    if action == "start":
        return start()
    if action == "stop":
        return stop()
    if action == "status":
        return show_status()
    print("Usage: launcher.py [start|stop|status]")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
