"""Tunnel zu einem Server im Wegwerf-Linux (linux.py), damit der Browser des Nutzers dessen Seiten zeigen kann.

Der Container hat kein Netz. Die App nimmt auf 127.0.0.1 Verbindungen an und reicht jede über „exec“ hinein. Der Container selbst
bekommt dafür keinen Zugang nach außen."""
from __future__ import annotations

import socket
import subprocess
import threading

from . import linux
from .project import NO_WINDOW

_WEITER = ('const s=require("net").connect(%d,"127.0.0.1");process.stdin.on("error",()=>{}).pipe(s);s.pipe(process.stdout);'
           's.on("error",()=>process.exit(1));s.on("close",()=>process.exit(0));process.stdout.on("error",()=>process.exit(0))')


class Tunnel:
    """127.0.0.1:port → ziel im Container ohne Netz. Offen nur, solange die App die Seite ansieht."""

    def __init__(self, l: linux.Linux, ziel: int):
        self.befehl = [l.programm, "exec", "-i", "-u", "1000:1000", l.name, "node", "-e", _WEITER % ziel]
        self.offen: list[tuple[socket.socket, subprocess.Popen]] = []
        self.zu, self._schloss = False, threading.Lock()
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._annehmen, daemon=True).start()

    def __enter__(self):
        return self

    def _annehmen(self) -> None:
        while True:
            try:
                c, _ = self.server.accept()
            except OSError:
                return
            with self._schloss:
                if self.zu:
                    c.close()
                    return
                try:
                    p = subprocess.Popen(self.befehl, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                         bufsize=0, creationflags=NO_WINDOW)
                except OSError:
                    c.close()
                    continue
                self.offen.append((c, p))
            threading.Thread(target=self._hin, args=(c, p), daemon=True).start()
            threading.Thread(target=self._her, args=(c, p), daemon=True).start()

    @staticmethod
    def _hin(c: socket.socket, p: subprocess.Popen) -> None:
        try:
            while daten := c.recv(65536):
                blick = memoryview(daten)
                while blick:                            # ohne Puffer schreibt write() womöglich nur einen Teil
                    blick = blick[p.stdin.write(blick):]
        except (OSError, ValueError):
            pass
        try:
            p.stdin.close()
        except OSError:
            pass

    @staticmethod
    def _her(c: socket.socket, p: subprocess.Popen) -> None:
        try:
            while daten := p.stdout.read(65536):
                c.sendall(daten)
        except (OSError, ValueError):
            pass
        try:
            c.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        c.close()
        p.wait()

    def __exit__(self, *_) -> None:
        with self._schloss:
            self.zu = True
            offen, self.offen = self.offen, []
        try:
            self.server.shutdown(socket.SHUT_RDWR)      # Linux: Sonst nimmt das wartende accept() noch eine Verbindung an
        except OSError:                                 # Windows kennt das hier nicht, dort genügt close()
            pass
        self.server.close()
        for c, p in offen:
            try:
                c.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            p.kill()
            p.wait()
