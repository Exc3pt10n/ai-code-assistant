"""Beendet „taskkill /F /T“ auch fremde Programme, deren längst beendeter Elternprozess dieselbe Nummer hatte?"""
import subprocess, sys, time
N = 0x08000000
P = subprocess.Popen([sys.executable, "-c", "import subprocess,sys;print(subprocess.Popen([sys.executable,'-c','import time;time.sleep(600)'],creationflags=0x8|0x200,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL).pid,flush=True)"], stdout=subprocess.PIPE)
fremd = int(P.stdout.readline()); nr = P.pid; P.wait(); P.stdout.close(); P._handle.Close(); del P


def lebt(p): return str(p) in subprocess.run(["tasklist", "/FI", f"PID eq {p}", "/NH"], capture_output=True, text=True).stdout


print("fremdes Programm", fremd, "lebt:", lebt(fremd), "| sein beendeter Elternprozess hatte Nr.", nr, flush=True)
t, n = time.time(), 0
while time.time() - t < 600:
    q = subprocess.Popen(["cmd", "/c", "pause"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, creationflags=N)
    n += 1
    if q.pid == nr:
        print("Nummer", nr, "neu vergeben nach", n, "Prozessen,", round(time.time() - t), "s", flush=True)
        r = subprocess.run(["taskkill", "/F", "/T", "/PID", str(q.pid)], capture_output=True, text=True)
        print(r.stdout, r.stderr); time.sleep(1)
        print("ERGEBNIS: fremdes Programm lebt danach:", lebt(fremd)); break
    q.stdin.close(); q.wait(); q._handle.Close()
else:
    print("Nummer kam in", n, "Prozessen nicht wieder")
