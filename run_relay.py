"""Launcher for the deployed relay: loads .env, then serves the app.

Used by the Windows scheduled task `AaronNightClerkRelay` so the service comes back
after a reboot without any interactive shell.
"""
import pathlib
import os
import sys

import uvicorn

HERE = pathlib.Path(__file__).resolve().parent


def ensure_streams() -> None:
    """pythonw.exe gives no console, and uvicorn's log handlers write to sys.stdout."""
    if sys.stdout is None or sys.stderr is None:
        log_path = HERE / "relay_service.log"
        handle = open(log_path, "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = handle
        if sys.stderr is None:
            sys.stderr = handle


def load_env() -> None:
    env_path = HERE / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


ensure_streams()
load_env()
uvicorn.run("server:app", host="127.0.0.1", port=8128, log_level="info")
