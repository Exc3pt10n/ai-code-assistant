"""Hardware-Erkennung für die Modellempfehlung."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path

from .config import PROFILES


def _run(cmd: list[str]) -> str:
    try:
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        return subprocess.run(cmd, capture_output=True, text=True, timeout=5,
                              creationflags=flags).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _vendor(name: str) -> str:
    n = name.lower()
    if "nvidia" in n or "geforce" in n or "rtx" in n or "quadro" in n:
        return "nvidia"
    if "amd" in n or "radeon" in n or "ati " in n:
        return "amd"
    if "intel" in n or "arc" in n.split():
        return "intel"
    return "other"


def _nvidia_info() -> dict | None:
    if not shutil.which("nvidia-smi"):
        return None
    out = _run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    line = out.strip().splitlines()[0] if out.strip() else ""
    if "," not in line:
        return None
    name, mem = line.rsplit(",", 1)
    try:
        return {"name": name.strip(), "vram_gb": round(float(mem) / 1024, 1), "vendor": "nvidia"}
    except ValueError:
        return None


_DISPLAY_CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"


def _windows_adapters() -> list[dict]:
    """Grafikkarten aus der Registry – dort steht der echte Grafikspeicher (WMI kappt bei 4 GB)."""
    try:
        import winreg
    except ImportError:
        return []
    out = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _DISPLAY_CLASS)
    except OSError:
        return []
    i = 0
    while True:
        try:
            sub = winreg.EnumKey(root, i)
        except OSError:
            break
        i += 1
        if not sub.isdigit():
            continue
        try:
            k = winreg.OpenKey(root, sub)
        except OSError:
            continue

        def val(name):
            try:
                return winreg.QueryValueEx(k, name)[0]
            except OSError:
                return None
        name = val("DriverDesc") or ""
        mem = val("HardwareInformation.qwMemorySize")
        if mem is None:
            raw = val("HardwareInformation.MemorySize")
            if isinstance(raw, bytes) and raw:
                mem = int.from_bytes(raw[:8], "little")
            elif isinstance(raw, int):
                mem = raw
        if not name or "basic" in name.lower() or "remote" in name.lower():
            continue
        out.append({"name": name.strip(), "vram_gb": round((mem or 0) / 2**30, 1), "vendor": _vendor(name)})
    return out


SYSFS_DRM = Path("/sys/class/drm")
IS_WINDOWS = os.name == "nt"


def _sysfs_cards() -> list[Path]:
    base = SYSFS_DRM
    if not base.is_dir():
        return []
    return sorted(p / "device" for p in base.glob("card[0-9]*") if "-" not in p.name and (p / "device" / "vendor").exists())


def _read_int(p: Path) -> int | None:
    try:
        return int(p.read_text().strip(), 0)
    except (OSError, ValueError):
        return None


def _linux_amd() -> Path | None:
    """AMD-Karte mit dem größten Grafikspeicher (amdgpu meldet ihn in /sys)."""
    best, best_mem = None, 0
    for dev in _sysfs_cards():
        if _read_int(dev / "vendor") != 0x1002:
            continue
        mem = _read_int(dev / "mem_info_vram_total") or 0
        if mem > best_mem:
            best, best_mem = dev, mem
    return best


def _linux_amd_info() -> dict | None:
    dev = _linux_amd()
    if not dev:
        return None
    name = "AMD Radeon"
    try:
        for line in (dev / "uevent").read_text().splitlines():
            if line.startswith("PCI_ID="):
                name = f"AMD Radeon ({line[7:]})"
    except OSError:
        pass
    return {"name": name, "vram_gb": round((_read_int(dev / "mem_info_vram_total") or 0) / 2**30, 1), "vendor": "amd"}


def gpu_info() -> dict | None:
    """Stärkste Grafikkarte: NVIDIA über nvidia-smi, sonst AMD/Intel über Registry bzw. /sys."""
    nv = _nvidia_info()
    if nv:
        return nv
    cands = _windows_adapters() if IS_WINDOWS else []
    if not cands:
        amd = _linux_amd_info()
        return amd
    return max(cands, key=lambda c: c["vram_gb"])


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
    note = None
    if gpu and gpu.get("vendor") == "amd":
        note = ("AMD-Grafikkarte: Ollama nutzt sie unter Windows über ROCm oder Vulkan. Ob dein Modell wirklich "
                "auf der Grafikkarte läuft, zeigt „% im Grafikspeicher“ in der Modellverwaltung.")
    elif gpu and gpu.get("vendor") == "intel":
        note = ("Intel-Grafikkarte: Ollama unterstützt sie nur eingeschränkt (Vulkan). Prüfe in der Modellverwaltung, "
                "ob das Modell wirklich auf der Grafikkarte läuft.")
    return {
        "gpu_note": note,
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


def _nvidia_usage() -> dict | None:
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


def _linux_amd_usage() -> dict | None:
    dev = _linux_amd()
    if not dev:
        return None
    used, total = _read_int(dev / "mem_info_vram_used"), _read_int(dev / "mem_info_vram_total")
    temp = power = None
    for hw in sorted((dev / "hwmon").glob("hwmon*")):
        t = _read_int(hw / "temp1_input")
        if t is not None:
            temp = t / 1000
        pw = _read_int(hw / "power1_average")
        if pw is None:
            pw = _read_int(hw / "power1_input")
        if pw is not None:
            power = pw / 1e6
    return {"util": _read_int(dev / "gpu_busy_percent"),
            "mem_used_gb": round(used / 2**30, 1) if used is not None else None,
            "mem_total_gb": round(total / 2**30, 1) if total else None, "temp": temp, "power": power}


class _Pdh:
    """Windows-Leistungsindikatoren (wie im Task-Manager) über pdh.dll – ohne zusätzlichen Prozess."""
    MORE_DATA = 0x800007D2
    FMT = 0x00000200 | 0x00008000      # PDH_FMT_DOUBLE | PDH_FMT_NOCAP100

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct = ctypes
        self.pdh = ctypes.WinDLL("pdh")

        class VAL(ctypes.Structure):
            _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]

        class ITEM(ctypes.Structure):
            _fields_ = [("szName", ctypes.c_wchar_p), ("FmtValue", VAL)]
        self.ITEM = ITEM
        self.query = wintypes.HANDLE()
        if self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.query)) != 0:
            raise OSError("PdhOpenQuery")
        self.counters = {}
        for key, path in (("engine", r"\GPU Engine(*)\Utilization Percentage"),
                          ("dedicated", r"\GPU Adapter Memory(*)\Dedicated Usage")):
            h = wintypes.HANDLE()
            if self.pdh.PdhAddEnglishCounterW(self.query, path, None, ctypes.byref(h)) == 0:
                self.counters[key] = h
        if not self.counters:
            raise OSError("keine GPU-Leistungsindikatoren")
        self.pdh.PdhCollectQueryData(self.query)
        self.samples = 1

    def _array(self, h) -> dict[str, float]:
        ct = self.ct
        size, count = ct.c_ulong(0), ct.c_ulong(0)
        rc = self.pdh.PdhGetFormattedCounterArrayW(h, self.FMT, ct.byref(size), ct.byref(count), None)
        if rc & 0xFFFFFFFF != self.MORE_DATA or not size.value:
            return {}
        buf = (ct.c_byte * size.value)()
        if self.pdh.PdhGetFormattedCounterArrayW(h, self.FMT, ct.byref(size), ct.byref(count), buf) != 0:
            return {}
        items = ct.cast(buf, ct.POINTER(self.ITEM))
        return {items[i].szName: items[i].FmtValue.doubleValue for i in range(count.value)
                if items[i].FmtValue.CStatus in (0, 1)}

    def sample(self) -> dict:
        self.pdh.PdhCollectQueryData(self.query)
        self.samples += 1
        mem = self._array(self.counters["dedicated"]) if "dedicated" in self.counters else {}
        eng = self._array(self.counters["engine"]) if "engine" in self.counters else {}
        return pdh_summary(eng, mem)


def _luid(name: str) -> str:
    i = name.find("luid_")
    return name[i:i + 26] if i >= 0 else ""


def pdh_summary(engines: dict[str, float], memory: dict[str, float]) -> dict:
    """Wie der Task-Manager: je Grafikkarte (LUID) die Last je Engine-Art summieren und das Maximum nehmen.
    Bewertet wird die Karte mit dem meisten belegten Grafikspeicher (bei Notebooks nicht die interne Grafik)."""
    mem_by: dict[str, float] = {}
    for name, v in memory.items():
        lu = _luid(name)
        mem_by[lu] = mem_by.get(lu, 0) + v
    util_by: dict[str, dict[str, float]] = {}
    for name, v in engines.items():
        lu, i = _luid(name), name.find("engtype_")
        kind = name[i + 8:] if i >= 0 else "?"
        util_by.setdefault(lu, {}).setdefault(kind, 0.0)
        util_by[lu][kind] += v
    if not mem_by and not util_by:
        return {}
    lu = max(mem_by, key=mem_by.get) if mem_by else max(util_by, key=lambda k: max(util_by[k].values()))
    util = max(util_by.get(lu, {}).values(), default=None)
    return {"util": round(min(util, 100.0), 1) if util is not None else None,
            "mem_used_gb": round(mem_by[lu] / 2**30, 1) if lu in mem_by else None}


_pdh: _Pdh | None = None
_pdh_failed = False
_gpu_static: dict | None = None


def _windows_usage() -> dict | None:
    global _pdh, _pdh_failed, _gpu_static
    if _pdh_failed:
        return None
    try:
        if _pdh is None:
            _pdh = _Pdh()
        data = _pdh.sample()
    except Exception:  # noqa: BLE001  – fehlende Indikatoren (ältere Treiber) sind kein Fehler
        _pdh_failed = True
        return None
    if not data:
        return None
    if _gpu_static is None:
        _gpu_static = gpu_info() or {}
    if _pdh.samples < 3:
        data["util"] = None            # erster Messpunkt hat noch keinen Vergleichswert
    return {**data, "mem_total_gb": _gpu_static.get("vram_gb") or None, "temp": None, "power": None,
            "name": _gpu_static.get("name")}


def gpu_usage() -> dict | None:
    nv = _nvidia_usage()
    if nv:
        return nv
    if IS_WINDOWS:
        return _windows_usage()
    return _linux_amd_usage()


def live() -> dict:
    return {"cpu": cpu_percent(), "ram": ram_usage(), "gpu": gpu_usage()}
