"""Hardware-Erkennung für die Modellempfehlung."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess

from .config import PROFILES


def _run(cmd: list[str]) -> str:
    try:
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5,
                              creationflags=flags).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def gpu_info() -> dict | None:
    if not shutil.which("nvidia-smi"):
        return None
    out = _run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    line = out.strip().splitlines()[0] if out.strip() else ""
    if "," not in line:
        return None
    name, mem = line.rsplit(",", 1)
    try:
        return {"name": name.strip(), "vram_gb": round(float(mem) / 1024, 1)}
    except ValueError:
        return None


def ram_gb() -> float | None:
    try:
        if os.name == "nt":
            import ctypes

            class MEMSTAT(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MEMSTAT()
            st.dwLength = ctypes.sizeof(MEMSTAT)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return round(st.ullTotalPhys / 2**30, 1)
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal"):
                    return round(int(line.split()[1]) / 2**20, 1)
    except Exception:
        pass
    return None


def detect() -> dict:
    gpu = gpu_info()
    vram = gpu["vram_gb"] if gpu else 0.0
    recommended = PROFILES[-1]["id"]
    for p in PROFILES:
        if vram >= p["min_vram_gb"]:
            recommended = p["id"]
            break
    return {
        "os": platform.system(),
        "cpu": platform.processor() or platform.machine(),
        "cores": os.cpu_count(),
        "ram_gb": ram_gb(),
        "gpu": gpu,
        "recommended_profile": recommended,
    }
