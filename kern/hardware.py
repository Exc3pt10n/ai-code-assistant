"""Hardware-Erkennung für die Modellempfehlung."""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import sprache
from .config import CATALOG, PROFILES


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


def is_integrated(name: str, vendor: str) -> bool:
    """Grafik im Prozessor (teilt sich den Arbeitsspeicher) statt eigener Grafikkarte?"""
    n = name.lower()
    if vendor == "intel":
        # Arc A/B-Karten haben eine Modellnummer; „Intel(R) Arc(TM) Graphics“ (Core Ultra) ist im Prozessor
        return not re.search(r"\barc\(?(tm)?\)?\s*(a|b)\d{3}", n)
    if vendor == "amd":
        if re.search(r"\brx\b|\bpro\s+w\d|\binstinct\b|\bradeon\s+vii\b", n):
            return False
        return "graphics" in n or bool(re.search(r"\b\d{3}m\b|\bvega\b", n))
    return False


def _nvidia_info() -> dict | None:
    if not shutil.which("nvidia-smi"):
        return None
    out = _run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    best = None
    for line in out.strip().splitlines():          # mehrere Karten: die mit dem meisten Speicher
        if "," not in line:
            continue
        name, mem = line.rsplit(",", 1)
        try:
            g = {"name": name.strip(), "vram_gb": round(float(mem) / 1024, 1), "vendor": "nvidia"}
        except ValueError:
            continue
        if not best or g["vram_gb"] > best["vram_gb"]:
            best = g
    return best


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
        v = _vendor(name)
        out.append({"name": name.strip(), "vram_gb": round((mem or 0) / 2**30, 1), "vendor": v,
                    "integrated": is_integrated(name, v)})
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


def _pci_name(dev: Path, fallback: str) -> str:
    """Name der Karte: amdgpu kennt ihn manchmal selbst (product_name), sonst die PCI-Kennung."""
    try:
        n = (dev / "product_name").read_text().strip()
        if n:
            return n
    except OSError:
        pass
    try:
        for line in (dev / "uevent").read_text().splitlines():
            if line.startswith("PCI_ID="):
                return f"{fallback} ({line[7:]})"
    except OSError:
        pass
    return fallback


def _linux_amd_info() -> dict | None:
    dev = _linux_amd()
    if not dev:
        return None
    vram = round((_read_int(dev / "mem_info_vram_total") or 0) / 2**30, 1)
    name = _pci_name(dev, "AMD Radeon")
    # APUs melden nur den kleinen reservierten Teil als Grafikspeicher (meist ≤ 2 GB)
    integrated = is_integrated(name, "amd") if "(" not in name else vram <= 2.0
    return {"name": name, "vram_gb": vram, "vendor": "amd", "integrated": integrated}


def _linux_intel_info() -> dict | None:
    """Intel Arc unter Linux: Grafikspeicher (lmem) meldet i915/xe in /sys, Grafik im Prozessor hat keinen."""
    best = None
    for dev in _sysfs_cards():
        if _read_int(dev / "vendor") != 0x8086:
            continue
        mem = 0
        for p in (dev.parent / "lmem_total_bytes", dev / "lmem_total_bytes", dev / "tile0" / "vram0" / "size"):
            mem = _read_int(p) or 0
            if mem:
                break
        g = {"name": _pci_name(dev, "Intel Arc" if mem else "Intel Grafik"), "vram_gb": round(mem / 2**30, 1),
             "vendor": "intel", "integrated": not mem}
        if not best or g["vram_gb"] > best["vram_gb"]:
            best = g
    return best


def _apple_info() -> dict | None:
    """Apple Silicon: Grafik und Prozessor teilen sich den Arbeitsspeicher (ca. zwei Drittel für Modelle nutzbar)."""
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        return None
    chip = _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip() or "Apple Silicon"
    ram = ram_gb() or 0
    return {"name": chip, "vram_gb": round(ram * 0.66, 1), "vendor": "apple", "unified": True}


def gpu_info() -> dict | None:
    """Stärkste Grafikkarte: NVIDIA über nvidia-smi, sonst AMD/Intel über Registry bzw. /sys."""
    nv = _nvidia_info()
    if nv:
        return nv
    apple = _apple_info()
    if apple:
        return apple
    cands = _windows_adapters() if IS_WINDOWS else [c for c in (_linux_amd_info(), _linux_intel_info()) if c]
    if not cands:
        return None
    # eigene Grafikkarte vor Grafik im Prozessor, dann nach Speicher
    return max(cands, key=lambda c: (not c.get("integrated"), c["vram_gb"]))


def model_memory(gpu: dict | None, ram: float | None) -> dict:
    """Wie viel Speicher steht für ein Modell bereit, und wo liegt es? Grundlage für Empfehlungen auf jedem Rechner.

    kind: „vram“ (eigene Grafikkarte), „unified“ (Apple, gemeinsamer Speicher) oder „ram“ (nur Prozessor)."""
    if gpu and gpu.get("unified"):
        return {"kind": "unified", "gb": gpu["vram_gb"]}
    if gpu and not gpu.get("integrated") and gpu.get("vram_gb", 0) >= 2:
        return {"kind": "vram", "gb": gpu["vram_gb"]}
    # Nur Prozessor: große Modelle laufen, aber sehr langsam – Empfehlung bleibt bei kleinen
    return {"kind": "ram", "gb": round(min(6.0, (ram or 8) * 0.3), 1)}


def passt(grenzen, gb: float) -> bool:
    """[ab, bis unter] aus dem CATALOG; None: nach oben offen."""
    return bool(grenzen) and gb >= grenzen[0] and (grenzen[1] is None or gb < grenzen[1])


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
    ram = ram_gb()
    mem = model_memory(gpu, ram)
    recommended = PROFILES[-1]["id"]
    if mem["kind"] == "ram":                 # dieselbe Tabelle wie im Fenster „Modelle“
        name = next((c["name"] for c in CATALOG if passt(c.get("fuer_ram"), mem["gb"])), "")
        recommended = next((p["id"] for p in PROFILES if p["model"] == name), recommended)
    else:
        recommended = next((p["id"] for p in PROFILES if p["min_vram_gb"] is not None and mem["gb"] >= p["min_vram_gb"]), recommended)
    note = None
    if gpu and gpu.get("integrated"):
        note = (sprache.t("Nur Grafik im Prozessor erkannt ({0}): Modelle laufen größtenteils auf dem Prozessor. "
                  "Darum empfiehlt AI Code Assistant kleinere Modelle.", gpu['name']))
    elif gpu and gpu.get("vendor") == "apple":
        note = (sprache.t("Apple Silicon: Grafik und Prozessor teilen sich den Arbeitsspeicher. Rund zwei Drittel davon "
                "stehen für das Modell bereit."))
    elif gpu and gpu.get("vendor") == "amd":
        note = (sprache.t("AMD-Grafikkarte: Ollama nutzt sie unter Windows über ROCm oder Vulkan. Ob dein Modell wirklich "
                "auf der Grafikkarte läuft, zeigt „% im Grafikspeicher“ in der Modellverwaltung."))
    elif gpu and gpu.get("vendor") == "intel":
        note = (sprache.t("Intel-Grafikkarte: Ollama unterstützt sie nur eingeschränkt (Vulkan). Prüfe in der Modellverwaltung, "
                "ob das Modell wirklich auf der Grafikkarte läuft."))
    return {
        "gpu_note": note,
        "os": platform.system(),
        "cpu": platform.processor() or platform.machine(),
        "cores": os.cpu_count(),
        "ram_gb": ram,
        "gpu": gpu,
        "model_mem": mem,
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
    out = _run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,"
                "clocks.gr,fan.speed,name",
                "--format=csv,noheader,nounits"])
    def mem(row):
        try:
            return float(row[2])
        except (IndexError, ValueError):
            return 0.0
    rows = [[x.strip() for x in line.split(",")] for line in out.strip().splitlines()]
    vals = max(rows, key=mem) if rows else []      # mehrere Karten: dieselbe wie in _nvidia_info
    if len(vals) < 5:
        return None

    def num(x):
        try:
            return float(x)
        except ValueError:
            return None        # z. B. "[N/A]" bei Laptops ohne Leistungsmessung
    util, used, total, temp, power = (num(v) for v in vals[:5])
    out = {"util": util, "mem_used_gb": round(used / 1024, 1) if used is not None else None,
           "mem_total_gb": round(total / 1024, 1) if total is not None else None, "temp": temp, "power": power}
    extra = {"clock": num(vals[5]), "fan_percent": num(vals[6]), "name": vals[7]} if len(vals) >= 8 else {}
    return {**out, **{k: v for k, v in extra.items() if v is not None}}


def _linux_amd_usage() -> dict | None:
    dev = _linux_amd()
    if not dev:
        return None
    used, total = _read_int(dev / "mem_info_vram_used"), _read_int(dev / "mem_info_vram_total")
    temp = power = None
    extra = {}
    for hw in sorted((dev / "hwmon").glob("hwmon*")):
        t = _read_int(hw / "temp1_input")
        if t is not None:
            temp = t / 1000
        pw = _read_int(hw / "power1_average")
        if pw is None:
            pw = _read_int(hw / "power1_input")
        if pw is not None:
            power = pw / 1e6
        for key, name, div in (("hotspot", "temp2_input", 1000), ("fan_rpm", "fan1_input", 1),
                               ("clock", "freq1_input", 1e6)):
            v = _read_int(hw / name)
            if v is not None:
                extra[key] = round(v / div)
    return {"util": _read_int(dev / "gpu_busy_percent"),
            "mem_used_gb": round(used / 2**30, 1) if used is not None else None,
            "mem_total_gb": round(total / 2**30, 1) if total else None, "temp": temp, "power": power, **extra}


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
                          ("dedicated", r"\GPU Adapter Memory(*)\Dedicated Usage"),
                          ("shared", r"\GPU Adapter Memory(*)\Shared Usage"),
                          ("process", r"\GPU Process Memory(*)\Dedicated Usage"),
                          ("cpu_perf", r"\Processor Information(*)\% Processor Performance")):
            h = wintypes.HANDLE()
            if self.pdh.PdhAddEnglishCounterW(self.query, path, None, ctypes.byref(h)) == 0:
                self.counters[key] = h
        if not self.counters:
            raise OSError("keine GPU-Leistungsindikatoren")
        self.collect()
        self.samples = 1

    def collect(self):
        self.pdh.PdhCollectQueryData(self.query)
        self.at = time.monotonic()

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

    def extras(self) -> dict:
        """Grafikspeicher je Prozess (Bytes) und Prozessor-Leistung in Prozent des Grundtakts."""
        if time.monotonic() - self.at > 1:       # sonst gelten die Werte der Messung von eben
            self.collect()
            self.samples += 1
        by_pid: dict[int, float] = {}
        for name, v in (self._array(self.counters["process"]) if "process" in self.counters else {}).items():
            m = re.match(r"pid_(\d+)_", name)
            if m:
                by_pid[int(m.group(1))] = by_pid.get(int(m.group(1)), 0) + v
        perf = self._array(self.counters["cpu_perf"]) if "cpu_perf" in self.counters else {}
        return {"vram": by_pid, "cpu_perf": perf.get("_Total") or None}

    def sample(self) -> dict:
        self.collect()
        self.samples += 1
        mem = self._array(self.counters["dedicated"]) if "dedicated" in self.counters else {}
        eng = self._array(self.counters["engine"]) if "engine" in self.counters else {}
        shared = self._array(self.counters["shared"]) if "shared" in self.counters else {}
        return pdh_summary(eng, mem, shared)


def _luid(name: str) -> str:
    i = name.find("luid_")
    return name[i:i + 26] if i >= 0 else ""


def pdh_summary(engines: dict[str, float], memory: dict[str, float], shared: dict[str, float] | None = None) -> dict:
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
    geteilt = [v for name, v in (shared or {}).items() if _luid(name) == lu]
    return {"util": round(min(util, 100.0), 1) if util is not None else None,
            "mem_used_gb": round(mem_by[lu] / 2**30, 1) if lu in mem_by else None,
            # „Gemeinsamer GPU-Speicher“ im Task-Manager: liegt im normalen Arbeitsspeicher
            **({"mem_shared_gb": round(sum(geteilt) / 2**30, 1)} if geteilt else {})}


_pdh: _Pdh | None = None
_pdh_failed = False
_gpu_static: dict | None = None


def _get_pdh() -> _Pdh:
    global _pdh
    if _pdh is None:
        _pdh = _Pdh()
    return _pdh


class _Adl:
    """Messwerte des AMD-Treibers unter Windows (atiadlxx.dll, kommt mit jedem Radeon-Treiber)."""
    # Nummern der Messwerte laut AMDs adl_defines.h (ADLSensorType)
    SENSORS = {"clock": 1, "temp": 8, "mem_temp": 9, "fan_rpm": 14, "asic_power": 23, "hotspot": 27, "board_power": 73}
    MAX = {"clock": 6000, "fan_rpm": 20000, "asic_power": 1500, "board_power": 1500}     # sonst: 150 °C

    def __init__(self, want: str = ""):
        import ctypes
        self.ct = ct = ctypes
        self.dll = ct.WinDLL("atiadlxx.dll", winmode=0x800)            # nur aus System32 laden
        crt = ct.CDLL("msvcrt.dll")
        crt.malloc.restype, crt.malloc.argtypes = ct.c_void_p, [ct.c_size_t]
        self.alloc = ct.WINFUNCTYPE(ct.c_void_p, ct.c_int)(lambda n: crt.malloc(n))   # muss erhalten bleiben

        class Info(ct.Structure):
            _fields_ = [("size", ct.c_int), ("index", ct.c_int), ("udid", ct.c_char * 256), ("bus", ct.c_int),
                        ("device", ct.c_int), ("function", ct.c_int), ("vendor", ct.c_int), ("name", ct.c_char * 256),
                        ("display", ct.c_char * 256), ("present", ct.c_int), ("exist", ct.c_int),
                        ("driver", ct.c_char * 256), ("driver_ext", ct.c_char * 256), ("pnp", ct.c_char * 256),
                        ("os_display", ct.c_int)]

        class Data(ct.Structure):
            _fields_ = [("size", ct.c_int), ("sensors", (ct.c_int * 2) * 256)]      # je (vorhanden, Wert)
        self.Data = Data
        self.ctx = ct.c_void_p()
        d = self.dll
        d.ADL2_Main_Control_Create.argtypes = [ct.c_void_p, ct.c_int, ct.POINTER(ct.c_void_p)]
        d.ADL2_Adapter_NumberOfAdapters_Get.argtypes = [ct.c_void_p, ct.POINTER(ct.c_int)]
        d.ADL2_Adapter_AdapterInfo_Get.argtypes = [ct.c_void_p, ct.c_void_p, ct.c_int]
        d.ADL2_New_QueryPMLogData_Get.argtypes = [ct.c_void_p, ct.c_int, ct.POINTER(Data)]
        if d.ADL2_Main_Control_Create(ct.cast(self.alloc, ct.c_void_p), 1, ct.byref(self.ctx)) != 0:
            raise OSError("ADL2_Main_Control_Create")
        n = ct.c_int(0)
        if d.ADL2_Adapter_NumberOfAdapters_Get(self.ctx, ct.byref(n)) != 0 or not 0 < n.value < 500:
            raise OSError("keine AMD-Karte")
        infos = (Info * n.value)()
        if d.ADL2_Adapter_AdapterInfo_Get(self.ctx, infos, ct.sizeof(infos)) != 0:
            raise OSError("ADL2_Adapter_AdapterInfo_Get")
        cards = [(i.index, i.bus, i.name.decode("mbcs", "replace").strip()) for i in infos]
        self.index = next((i for i in pick_adapters(cards, want) if self.read(i)), None)
        if self.index is None:
            raise OSError("AMD-Treiber liefert keine Messwerte")

    def read(self, index: int) -> dict:
        data = self.Data()
        if self.dll.ADL2_New_QueryPMLogData_Get(self.ctx, index, self.ct.byref(data)) != 0:
            return {}
        return adl_values({k: tuple(data.sensors[nr]) for k, nr in self.SENSORS.items()})


def pick_adapters(cards: list[tuple[int, int, str]], want: str) -> list[int]:
    """Anschlüsse der gesuchten Karte. Ohne passenden Namen nur, wenn es bloß eine AMD-Karte gibt –
    sonst könnten Werte der Grafik im Prozessor angezeigt werden."""
    named = [i for i, _bus, name in cards if want and name.lower() == want.lower()]
    if named:
        return named
    return [i for i, _bus, _name in cards] if len({bus for _i, bus, _n in cards}) == 1 else []


def adl_values(raw: dict[str, tuple[int, int]]) -> dict:
    """Nur vorhandene und glaubhafte Werte. Neuere Karten melden den Verbrauch der ganzen Karte."""
    ok = {k: v for k, (has, v) in raw.items() if has and 0 <= v <= _Adl.MAX.get(k, 150)
          and (v > 0 or k == "fan_rpm")}               # 0 U/min ist echt (Lüfter steht im Leerlauf)
    board, asic = ok.pop("board_power", None), ok.pop("asic_power", None)
    if board or asic:
        ok["power"] = board or asic
    return ok


_adl: _Adl | None = None
_adl_failed = False


def _amd_sensors(name: str) -> dict:
    global _adl, _adl_failed
    if _adl_failed:
        return {}
    try:
        if _adl is None:
            _adl = _Adl(name)
        return _adl.read(_adl.index)
    except Exception as e:  # noqa: BLE001  – ohne Treiberwerte bleibt die Anzeige wie bisher
        _adl_failed = True
        from . import protokoll
        protokoll.LOG.info("AMD-Messwerte nicht verfügbar: %s", e)
        return {}


def _windows_usage() -> dict | None:
    global _pdh_failed, _gpu_static
    if _pdh_failed:
        return None
    try:
        data = _get_pdh().sample()
    except Exception:  # noqa: BLE001  – fehlende Indikatoren (ältere Treiber) sind kein Fehler
        _pdh_failed = True
        return None
    if not data:
        return None
    if _gpu_static is None:
        _gpu_static = gpu_info() or {}
    if _pdh.samples < 3:
        data["util"] = None            # erster Messpunkt hat noch keinen Vergleichswert
    sensors = _amd_sensors(_gpu_static.get("name") or "") if _gpu_static.get("vendor") == "amd" else {}
    return {**data, "mem_total_gb": _gpu_static.get("vram_gb") or None, "temp": None, "power": None,
            "name": _gpu_static.get("name"), **sensors}


def gpu_usage() -> dict | None:
    nv = _nvidia_usage()
    if nv:
        return nv
    if IS_WINDOWS:
        return _windows_usage()
    return _linux_amd_usage()


# ---------- Prozessor-Name, Takt, Speicher von Ollama, Festplatte ----------
_cpu_static: dict | None = None


def cpu_static() -> dict:
    """Name und Grundtakt (MHz) des Prozessors; platform.processor() nennt unter Windows nur Familie und Stufe."""
    global _cpu_static
    if _cpu_static is None:
        name, mhz = "", None
        try:
            if os.name == "nt":
                import winreg
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                    name = str(winreg.QueryValueEx(k, "ProcessorNameString")[0])
                    mhz = int(winreg.QueryValueEx(k, "~MHz")[0])
            elif platform.system() == "Darwin":
                name = _run(["sysctl", "-n", "machdep.cpu.brand_string"])
            else:
                m = re.search(r"^model name\s*:\s*(.+)$", Path("/proc/cpuinfo").read_text(), re.M)
                name = m.group(1) if m else ""
        except (OSError, ValueError):
            pass
        name = re.sub(r"\s+", " ", re.sub(r"\((?:R|TM)\)|\bCPU\b|@.*$", " ", name)).strip()
        _cpu_static = {"name": name or platform.processor() or platform.machine(), "threads": os.cpu_count(), "mhz": mhz}
    return _cpu_static


def is_ollama_process(name: str) -> bool:
    """Ollama und seine Rechenkerne (llama-server, früher ollama_llama_server/runner)."""
    n = name.lower().removesuffix(".exe")
    return n.startswith("ollama") or n == "llama-server"


def _windows_processes() -> dict[int, tuple[str, int]]:
    """Ollama-Prozesse: PID → (Name, belegter Arbeitsspeicher in Bytes)."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("pid", wintypes.DWORD),
                    ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                    ("parent", wintypes.DWORD), ("prio", ctypes.c_long), ("flags", wintypes.DWORD),
                    ("name", ctypes.c_wchar * 260)]

    class Mem(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("peak_ws", "ws", "a", "b", "c", "d", "pagefile", "peak_pagefile")]
    k = ctypes.WinDLL("kernel32")
    k.CreateToolhelp32Snapshot.restype = k.OpenProcess.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    for f in (k.Process32FirstW, k.Process32NextW):
        f.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Mem), wintypes.DWORD]
    snap = k.CreateToolhelp32Snapshot(2, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return {}
    out = {}
    try:
        e = Entry()
        e.dwSize = ctypes.sizeof(Entry)
        more = k.Process32FirstW(snap, ctypes.byref(e))
        while more:
            if is_ollama_process(e.name):
                h, mem = k.OpenProcess(0x1000, False, e.pid), Mem()      # nur Eckdaten lesen
                if h:
                    k.K32GetProcessMemoryInfo(h, ctypes.byref(mem), ctypes.sizeof(Mem))
                    k.CloseHandle(h)
                out[int(e.pid)] = (e.name, int(mem.ws))
            more = k.Process32NextW(snap, ctypes.byref(e))
    finally:
        k.CloseHandle(snap)
    return out


def _linux_processes() -> dict[int, tuple[str, int]]:
    out = {}
    for p in Path("/proc").glob("[0-9]*"):
        try:
            name = (p / "comm").read_text().strip()
            if is_ollama_process(name):
                out[int(p.name)] = (name, int((p / "statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE"))
        except (OSError, ValueError, IndexError):
            continue
    return out


def ollama_usage(vram: dict[int, float] | None = None) -> dict | None:
    """Speicher aller Ollama-Prozesse zusammen (GB). None = Ollama läuft hier nicht."""
    try:
        procs = _windows_processes() if IS_WINDOWS else _linux_processes()
    except Exception:  # noqa: BLE001
        return None
    if not procs:
        return None
    v = sum((vram or {}).get(pid, 0) for pid in procs)
    return {"ram_gb": round(sum(m for _n, m in procs.values()) / 2**30, 1),
            "vram_gb": round(v / 2**30, 1) if v > 2**28 else None}


def vram_je_prozess() -> dict[int, float]:
    """Grafikspeicher je Prozess (Bytes); nur unter Windows bekannt."""
    try:
        return _get_pdh().extras().get("vram") or {} if IS_WINDOWS else {}
    except Exception:  # noqa: BLE001
        return {}


def disk_usage() -> dict | None:
    """Freier Platz auf dem Laufwerk, auf dem Ollama die Modelle ablegt."""
    p = Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama")
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        d = shutil.disk_usage(p)
        return {"free_gb": round(d.free / 2**30), "total_gb": round(d.total / 2**30), "drive": p.anchor}
    except OSError:
        return None


def live() -> dict:
    out = {"cpu": cpu_percent(), "ram": ram_usage(), "gpu": gpu_usage()}
    extra = {}
    if IS_WINDOWS:
        try:
            extra = _get_pdh().extras()
        except Exception:  # noqa: BLE001
            pass
    cpu = dict(cpu_static())
    if cpu["mhz"] and extra.get("cpu_perf"):
        cpu["ghz"] = round(cpu["mhz"] * extra["cpu_perf"] / 100000, 1)
    return {**out, "cpu_info": cpu, "ollama": ollama_usage(extra.get("vram")), "disk": disk_usage()}
