"""Schreibt alle 10 s den Stand als Commit-Status, damit er den Ausfall des Rechners überlebt."""
import glob, json, os, sys, time, urllib.request, ctypes
O, name = os.environ["SPUR"], os.environ["LAUF"]


class M(ctypes.Structure):
    _fields_ = [("l", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [(k, ctypes.c_uint64) for k in "abcdefg"]


while True:
    m = M(); m.l = ctypes.sizeof(M); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    t = " | ".join(open(f).read()[:27] for f in sorted(glob.glob(O + "/gw*.txt")))
    kill = sum(1 for _ in open(O + "/kill.log", encoding="utf-8")) if os.path.exists(O + "/kill.log") else 0
    d = f"{time.strftime('%M:%S')} {m.load}% {m.d >> 20}MB k{kill} {t}"[:140]
    try:
        urllib.request.urlopen(urllib.request.Request(
            f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/statuses/{os.environ['GITHUB_SHA']}",
            json.dumps({"state": "pending", "context": name, "description": d}).encode(),
            {"Authorization": "Bearer " + os.environ["GH_TOKEN"], "Accept": "application/vnd.github+json"}), timeout=8)
    except Exception as e:
        print(e, flush=True)
    time.sleep(10)
