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


# ---------------------------------------------------------------- Live-Systemdaten (rechte Leiste)
_cpu_prev: tuple[int, int] | None = None


def _cpu_times() -> tuple[int, int] | None:
    """(Leerlauf, gesamt) seit Systemstart – unter Windows über GetSystemTimes, sonst /proc/stat."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
            if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                return None
            v = lambda ft: (ft.dwHighDateTime << 32) | ft.dwLowDateTime  # noqa: E731
            return v(idle), v(kernel) + v(user)        # Kernel-Zeit enthält die Leerlaufzeit schon
        with open("/proc/stat") as f:
            parts = [int(x) for x in f.readline().split()[1:]]
        return parts[3] + (parts[4] if len(parts) > 4 else 0), sum(parts)
    except Exception:  # noqa: BLE001
        return None


def cpu_percent() -> float | None:
    global _cpu_prev
    now = _cpu_times()
    if now is None:
        return None
    prev, _cpu_prev = _cpu_prev, now
    if prev is None or now[1] <= prev[1]:
        return None
    return round(100 * (1 - (now[0] - prev[0]) / (now[1] - prev[1])), 1)


def ram_usage() -> dict | None:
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
            total, avail = st.ullTotalPhys, st.ullAvailPhys
        else:
            info = {}
            with open("/proc/meminfo") as f:
                for line in f:
                    k, v = line.split(":", 1)
                    info[k] = int(v.split()[0]) * 1024
            total, avail = info["MemTotal"], info.get("MemAvailable", info.get("MemFree", 0))
        return {"used_gb": round((total - avail) / 2**30, 1), "total_gb": round(total / 2**30, 1)}
    except Exception:  # noqa: BLE001
        return None


def gpu_usage() -> dict | None:
    if not shutil.which("nvidia-smi"):
        return None
    out = _run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw",
                "--format=csv,noheader,nounits"])
    line = out.strip().splitlines()[0] if out.strip() else ""
    vals = [x.strip() for x in line.split(",")]
    if len(vals) < 5:
        return None

    def num(x):
        try:
            return float(x)
        except ValueError:
            return None        # z. B. "[N/A]" bei Laptops ohne Leistungsmessung
    util, used, total, temp, power = (num(v) for v in vals[:5])
    return {"util": util, "mem_used_gb": round(used / 1024, 1) if used is not None else None,
            "mem_total_gb": round(total / 1024, 1) if total is not None else None, "temp": temp, "power": power}


def live() -> dict:
    return {"cpu": cpu_percent(), "ram": ram_usage(), "gpu": gpu_usage()}
