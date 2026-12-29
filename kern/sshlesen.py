"""Liest ein Befehl auf dem Server nur? Das entscheidet diese feste Liste, nie das Modell.

Grundsatz wie in nurlesen.py: Zum Server geht nicht der Text des Modells, sondern der hier neu zusammengesetzte. Jedes Wort steht
danach in einfachen Anführungszeichen, wenn es nicht ohnehin harmlos ist. So kann keine Shell darin noch etwas ersetzen oder starten.
Erlaubt ist nur, was ausdrücklich hier steht: Programm, Schalter und Art der Angaben. Ein unbekannter Schalter genügt, und die App
fragt. Gefragt wird auch bei Dateien, in denen üblicherweise Zugangsdaten stehen, und bei Geräten (/dev), denn dort kann schon das
Öffnen etwas auslösen.

Wichtig bei neuen Schaltern: Hat ein Schalter einen freiwilligen Wert („journalctl -n“), hält das Programm das nächste Wort vielleicht
für einen eigenen Schalter. Darum darf ein Wert nie mit „-“ beginnen, Zahlen ausgenommen.
"""
from __future__ import annotations

import posixpath
import re
from typing import Callable, NamedTuple

from . import geheimdateien

MAX = 4000


class Unklar(Exception):
    """Nicht sicher nur lesend: Die App fragt."""


class Wort(NamedTuple):
    text: str
    muster: bool = False            # ohne Anführungszeichen geschrieben und mit * oder ?: Die Shell setzt Dateinamen ein


# ------------------------------------------------------------------------------------------- Zerlegen
_OFFEN = re.compile(r"[\w./:@,+=%^~*?-]", re.ASCII)
_TRENNER = re.compile(r"&&|\|\||[|;\n]")
_UMLEITUNG = re.compile(r"(?:2>\s?/dev/null|2>&1)(?=\s|$|[|;&])")


def _zerlegen(text: str) -> list[tuple[str, list[Wort], str]]:
    """→ [(Trenner davor, Wörter, Umleitung der Fehlerausgabe)]"""
    out: list[tuple[str, list[Wort], str]] = []
    trenner, worte, um = "", [], ""
    i, n = 0, len(text)
    while i <= n:
        if i == n or (m := _TRENNER.match(text, i)):
            if worte:
                out.append((trenner, worte, um))
            elif i < n and text[i] != "\n" or i == n and trenner not in ("", ";"):
                raise Unklar("empty part")
            if i == n:
                break
            trenner = ";" if m[0] == "\n" and (worte or not out) else m[0] if worte else trenner
            worte, um, i = [], "", m.end()
            continue
        if text[i] in " \t":
            i += 1
            continue
        if m := _UMLEITUNG.match(text, i):
            um, i = " 2>/dev/null" if "null" in m[0] else " 2>&1", m.end()
            continue
        if um:
            raise Unklar("words after a redirection")
        wort, i = _wort(text, i)
        worte.append(wort)
    if not out:
        raise Unklar("empty")
    if out[0][0] not in ("", ";"):
        raise Unklar("starts with an operator")
    return [("", *out[0][1:]), *out[1:]]


def _wort(text: str, i: int) -> tuple[Wort, int]:
    teile, muster, n = [], False, len(text)
    if text[i] == "&":
        raise Unklar("runs in the background")
    while i < n and text[i] not in " \t\n|;&":
        c = text[i]
        if c in "'\"":
            zu = text.find(c, i + 1)
            if zu < 0:
                raise Unklar("open quote")
            innen = text[i + 1:zu]
            if c == '"' and re.search(r"[$`!]|\\[\\\"\n]|\\$", innen):
                raise Unklar("expansion in quotes")
            if muster or re.search(r"[*?]", innen) and any(re.search(r"[*?]", t) for t in teile):
                raise Unklar("quoted and open pattern mixed")
            teile.append(innen)
            i = zu + 1
        elif _OFFEN.match(c):
            if c in "*?":
                if any(re.search(r"[*?]", t) for t in teile) and not muster:
                    raise Unklar("quoted and open pattern mixed")
                muster = True
            teile.append(c)
            i += 1
        else:
            raise Unklar(f"character {c!r}")
    wort = "".join(teile)
    if muster and not re.fullmatch(r"[\w./:@,+=%~*?-]+", wort, re.ASCII):
        raise Unklar("pattern")
    return Wort(wort, muster), i


def _schreiben(w: Wort) -> str:
    """Ein Wort so, dass jede übliche Shell genau diesen Text daraus macht."""
    t = w.text
    if w.muster or re.fullmatch(r"[\w./:@,+%-]+", t, re.ASCII):
        return t
    if re.search(r"\\(?:'|\\|$)", t):
        raise Unklar("backslash")                   # deuten nicht alle Shells gleich
    if t == "~":
        return t
    if t.startswith("~/"):
        return "~/" + (_schreiben(Wort(t[2:])) if t[2:] else "")
    return "'" + t.replace("'", "'\"'\"'") + "'"


# ------------------------------------------------------------------------------------------- Pfade
_PROC = re.compile(r"/proc/(?:cpuinfo|meminfo|loadavg|uptime|version|mdstat|stat|swaps|partitions|diskstats|mounts|filesystems|"
                   r"net/(?:dev|route|arp|tcp6?|udp6?|wireless)|\d+/(?:status|limits|stat|statm))")
_SYS = re.compile(r"/sys/(?:class/(?:thermal|hwmon|net|power_supply)|devices/system/cpu)/[\w./*:-]*")
_GEHEIM = re.compile(
    r"(?:^|/)(?:g?shadow(?:[-.~][\w.~-]*)?|master\.passwd[\w.~-]*|s?pwd\.db|sudoers(?:\.d(?:/.*)?)?|ssh_host_\w+_key|\.(?:bash|zsh|sh|ash|mysql|psql|python|node_repl|sqlite)_?history|"
    r"\.ssh/(?!(?:authorized_keys|known_hosts)$).*|\.gnupg(?:/.*)?|\.aws(?:/.*)?|\.kube(?:/.*)?|\.config/gh(?:/.*)?|kubeconfig|"
    r"\.docker/config\.json|\.my\.cnf|\.mylogin\.cnf|\.pw|passwd-?\.\w+|wpa_supplicant[\w.-]*|system-connections(?:/.*)?|"
    r"debian\.cnf|rclone\.conf|keyrings?(?:/.*)?|\.password-store(?:/.*)?|\.netrc|\.git-credentials|\.pgpass|wireguard(?:/.*)?|wg\d*\.conf|\.vault[\w-]*|krb5\.keytab|environment|run/secrets/.*|local\.php|settings\.php|configuration\.php|config\.inc\.php)$", re.I)


def _log(p: str) -> bool:
    """Protokolle: Dort dürfen auch Muster und ganze Ordner gelesen werden."""
    return any(t in ("log", "logs") for t in p.split("/")[:-1])


def _pfad(w: Wort, ort: str, inhalt: bool = True) -> None:
    """Darf dieser Pfad ohne Rückfrage angesehen werden? inhalt False: nur Namen, Größe und Rechte."""
    p = w.text
    if not p or p.startswith("~") and not (p == "~" or p.startswith("~/")) or ".." in p.split("/") or p.startswith("-"):
        raise Unklar("path")
    # „/.//proc“ und „//proc“ meinen /proc: erst ganz vereinfachen, dann prüfen
    voll = re.sub(r"^/{2,}", "/", posixpath.normpath(p if p.startswith(("/", "~")) else f"{ort}/{p}"))
    if w.muster:
        ordner, _, name = voll.rpartition("/")
        if re.search(r"[*?]", ordner) or name[0] in "*?" and not p.startswith(("/", "~/", "./")):
            raise Unklar("pattern")                 # „*“ allein könnte einen Namen einsetzen, der wie ein Schalter aussieht
        if inhalt and name[0] == ".":
            raise Unklar("pattern")                 # „.*“ kann auch „..“ oder „.env“ sein
        if inhalt and not (_log(voll) or re.search(r"\.log(?:[.*?\d]|$)", name)):
            raise Unklar("pattern")
    if not inhalt:
        return
    if re.match(r"/dev(?:/|$)", voll) and voll != "/dev/null":
        raise Unklar("device")
    if re.match(r"/inet[46]?(?:/|$)", voll):        # für gawk keine Datei, sondern eine Verbindung ins Netz
        raise Unklar("network connection")
    if re.match(r"/proc(?:/|$)", voll) and not _PROC.fullmatch(voll) or re.match(r"/sys(?:/|$)", voll) and not _SYS.fullmatch(voll):
        raise Unklar("kernel interface")
    ohne = voll                                     # .my.cnf.bak, .bash_history.1 und .my.cnf.gz sind so geheim wie das Original
    for _ in range(4):
        ohne = re.sub(r"\.(?:gz|xz|bz2|zst|zip)$", "", geheimdateien._SICHERUNG.sub("", ohne), flags=re.I)
    if _GEHEIM.search(voll) or _GEHEIM.search(ohne) or geheimdateien.ist_geheimdatei(ohne) or geheimdateien.ist_geheimdatei(voll):
        raise Unklar("may contain credentials")


# ------------------------------------------------------------------------------------------- Programme
class P(NamedTuple):
    """kurz: Schalter ohne Wert; wert: mit Wert; lang, langwert: dasselbe für --name; angaben: prüft, was übrig bleibt."""
    kurz: str = ""
    wert: str = ""
    lang: str = ""
    langwert: str = ""
    angaben: Callable[[list[Wort], set[str], str], None] | None = None
    zahl: bool = False              # „-20“
    zahlwert: str = ""              # Schalter mit freiwilligem Wert: Nur eine Zahl dahinter gehört sicher dazu


def _nichts(rest, _s, _o) -> None:
    if rest:
        raise Unklar("argument")


def _dateien(rest, _s, ort) -> None:
    for w in rest:
        if w.text != "-":                           # die Ausgabe des Befehls davor
            _pfad(w, ort)


def _namen(rest, _s, ort) -> None:
    for w in rest:
        _pfad(w, ort, False)


def _passt(muster: str):
    rx = re.compile(muster, re.ASCII)

    def pruefe(rest, _s, _o) -> None:
        if any(w.muster or not rx.fullmatch(w.text) for w in rest):
            raise Unklar("argument")
    return pruefe


def _text(rest, _s, _o) -> None:
    if any(w.muster for w in rest):
        raise Unklar("pattern")


def _grep(rest, schalter, ort) -> None:
    if not {"-e", "--regexp"} & schalter:
        if not rest or rest[0].muster:
            raise Unklar("search pattern")
        rest = rest[1:]
    _dateien(rest, schalter, ort)
    # Ganze Ordner: Darin könnten Zugangsdaten stehen, die am Namen des Ordners nicht zu erkennen sind
    if {"-r", "-R", "--recursive"} & schalter and not (rest and all(_log(w.text.rstrip("/") + "/x") for w in rest)):
        raise Unklar("recursive search")


def _sed(rest, schalter, ort) -> None:
    if "-n" not in schalter or not rest or rest[0].muster or not re.fullmatch(r"(?:\d+|\$)(?:,(?:\d+|\$))?p", rest[0].text, re.ASCII):
        raise Unklar("sed")
    _dateien(rest[1:], schalter, ort)


def _awk(rest, schalter, ort) -> None:
    if not rest or rest[0].muster or not re.fullmatch(
            r"\s*(?:NR\s*(?:==|>=?|<=?)\s*\d+\s*)?\{\s*print(?:\s+|(?=\s*\}))(?:(?:\$\d+|\$NF|NR|\"[^\"\\$`|>]*\")[\s,]*)*\}\s*", rest[0].text, re.ASCII):
        raise Unklar("awk")
    _dateien(rest[1:], schalter, ort)


def _jq(rest, schalter, ort) -> None:
    if not rest or rest[0].muster or re.search(r"env|import|include|input|debug|modulemeta", rest[0].text, re.I):
        raise Unklar("jq")
    _dateien(rest[1:], schalter, ort)


def _top(rest, schalter, _o) -> None:
    if rest or not {"-b", "-n"} <= schalter:
        raise Unklar("top")


def _date(rest, _s, _o) -> None:
    if len(rest) > 1 or rest and not rest[0].text.startswith("+"):
        raise Unklar("sets the clock")


def _ps(rest, _s, _o) -> None:
    if len(rest) > 1 or rest and not re.fullmatch(r"[auxwfl]+|\d+", rest[0].text, re.ASCII):
        raise Unklar("ps")                          # „e“ zeigt die Umgebung der Programme, darin stehen oft Zugangsdaten


def _braucht(schalter: str, dann):
    def pruefe(rest, s, ort) -> None:
        if schalter not in s:
            raise Unklar(f"only with {schalter}")
        dann(rest, s, ort)
    return pruefe


def _einer(rest, s, ort) -> None:
    if len(rest) != 1:                              # eine zweite Angabe geht an ps
        raise Unklar("argument")
    _passt(r"[\w.-]+")(rest, s, ort)


_EINHEIT = _passt(r"[\w@.:\\*?-]+")
_CAT = P("nbsAETev", lang="--number --show-all", angaben=_dateien)
_GREP = P("ivnclLowxEFGPHhrRsqaT", "eABCm", "--ignore-case --invert-match --line-number --count --files-with-matches --only-matching "
          "--word-regexp --extended-regexp --fixed-strings --perl-regexp --recursive --no-messages --text --color",
          "--regexp --after-context --before-context --context --max-count --include --exclude --exclude-dir --color", _grep, True)
_SUMME = P("bt", angaben=_dateien)

PROGRAMME: dict[str, P] = {
    # System
    "uptime": P("ps", lang="--pretty --since", angaben=_nichts), "whoami": P(angaben=_nichts), "id": P("unGgr", angaben=_passt(r"[\w.-]+")),
    "groups": P(angaben=_nichts), "hostname": P("fiIsdA", angaben=_nichts), "uname": P("asrmnvpio", angaben=_nichts),
    "arch": P(angaben=_nichts), "nproc": P(lang="--all", angaben=_nichts), "pwd": P("P", angaben=_nichts),
    "date": P("uRI", lang="--utc", angaben=_date), "lsb_release": P("aidrcs", angaben=_nichts),
    "hostnamectl": P(angaben=_passt("status")), "timedatectl": P(angaben=_passt("status")),
    "w": P("hsfi", angaben=_nichts), "who": P("abHqu", angaben=_nichts), "last": P("aFwix", "n", angaben=_nichts, zahl=True),
    "free": P("hmgbkwt", angaben=_nichts), "df": P("hHTikmPal", "tx", "--human-readable --total", angaben=_namen),
    "du": P("shacmkx", "d", "--summarize --human-readable --total", "--max-depth", _namen),
    "lsblk": P("fapmnl", "o", angaben=_nichts), "mount": P("l", angaben=_nichts), "findmnt": P("lnr", angaben=_nichts),
    "lscpu": P("e", angaben=_nichts), "lsusb": P("tv", angaben=_nichts), "lspci": P("vkn", angaben=_nichts), "lsmod": P(angaben=_nichts),
    "vmstat": P("sdanw", angaben=_passt(r"\d{1,2}")), "sensors": P("fuAj", angaben=_nichts),
    "vcgencmd": P(angaben=_passt(r"measure_temp|measure_volts|measure_clock|get_throttled|version|arm|core")),
    "ps": P("efFlALHyT", "opuUCgG", "--forest --no-headers", "--sort --format --pid --user", _ps),
    "pgrep": P("aflxcon", "u", angaben=_text), "top": P("bciHS", "nopuw", angaben=_top, zahlwert="-w"),
    # Netz
    "ss": P("tulnpaemiso460xwrH", angaben=_nichts), "netstat": P("tulnpariesW46", angaben=_nichts),
    "ifconfig": P("a", angaben=_nichts), "arp": P("na", angaben=_nichts), "route": P("n", angaben=_braucht("-n", _nichts)),
    # Dateien
    "ls": P("aAlhtrSR1dFipnogGsQUXZcu", lang="--all --almost-all --human-readable --color --full-time --group-directories-first",
            langwert="--color --sort --time-style", angaben=_namen),
    "stat": P("fLt", "c", langwert="--format", angaben=_namen), "readlink": P("femn", angaben=_namen), "realpath": P("ems", angaben=_namen),
    "basename": P(angaben=_text), "dirname": P(angaben=_text),
    "cat": _CAT, "tac": P(angaben=_dateien), "zcat": P(angaben=_dateien), "head": P("qv", "nc", langwert="--lines --bytes", angaben=_dateien, zahl=True),
    "tail": P("qv", "nc", langwert="--lines --bytes", angaben=_dateien, zahl=True), "wc": P("lcwmL", angaben=_dateien),
    "file": P("bi", angaben=_dateien), "md5sum": _SUMME, "sha1sum": _SUMME, "sha256sum": _SUMME, "cksum": P(angaben=_dateien),
    "grep": _GREP, "egrep": _GREP, "fgrep": _GREP, "sed": P("nE", angaben=_sed), "awk": P("", "F", angaben=_awk),
    "sort": P("nruhVMgfbc", "kt", "--numeric-sort --reverse --unique --human-numeric-sort", "--key", _dateien),
    "uniq": P("cdui", "fsw", "--count", angaben=_nichts),          # eine zweite Angabe wäre die Datei, in die es schreibt
    "cut": P("s", "dfcb", langwert="--delimiter --fields", angaben=_dateien), "tr": P("dsc", angaben=_text),
    "column": P("t", "s", angaben=_nichts), "jq": P("rcSen", angaben=_jq), "true": P(angaben=_nichts),
    "which": P("a", angaben=_passt(r"[\w.+-]+")), "whereis": P("b", angaben=_passt(r"[\w.+-]+")), "type": P(angaben=_passt(r"[\w.+-]+")),
    # Protokolle
    "journalctl": P("xerkaqb", "unpotSUg", "--no-pager --boot --dmesg --reverse --list-boots --disk-usage --user --system --utc --no-hostname "
                    "--catalog --quiet --all --pager-end", "--since --until --unit --lines --priority --output --grep --identifier --boot --user-unit",
                    _passt(r"[A-Z_]+=[\w.@/-]+"), True, "-n --lines"),
    "dmesg": P("TxkurtP", "lf", "--ctime --kernel --decode --nopager", "--level --facility", _nichts),
    # Pakete und Aufträge
    "apt-cache": P(angaben=_passt(r"[\w.+:-]+")), "dpkg": P("lLsS", angaben=_text), "rpm": P("qailR", angaben=_text),
    "crontab": P("l", angaben=_braucht("-l", _nichts)),
}

# Programme, bei denen das erste Wort (bei docker compose die ersten zwei) sagt, was sie tun
_DOCKER_LOGS = P("t", "n", "--timestamps --details", "--tail --since --until", _passt(r"[\w.-]+"))
_DOCKER_PS = P("aqsln", "nf", "--all --quiet --no-trunc --size --latest", "--filter --format --last", _nichts)
_DOCKER = {
    "ps": _DOCKER_PS, "container ls": _DOCKER_PS, "images": P("aq", "f", "--all --digests --no-trunc", "--filter --format", _passt(r"[\w./:-]+")),
    "image ls": P("aq", angaben=_nichts), "logs": _DOCKER_LOGS, "version": P(angaben=_nichts), "info": P(angaben=_nichts),
    "stats": P("a", lang="--no-stream --no-trunc", langwert="--format", angaben=_braucht("--no-stream", _passt(r"[\w.-]+"))),
    "top": P(angaben=_einer), "port": P(angaben=_passt(r"[\w./-]+")), "network ls": P(angaben=_nichts),
    "volume ls": P(angaben=_nichts), "system df": P("v", angaben=_nichts),
    "compose ps": P("aq", lang="--all", angaben=_passt(r"[\w.-]+")), "compose ls": P("a", angaben=_nichts),
    "compose logs": P("t", "n", "--timestamps --no-color --no-log-prefix", "--tail --since --until", _passt(r"[\w.-]+")),
}
_SYSTEMCTL = ("laq", "tpno", "--no-pager --all --full --user --plain --no-legend --failed --quiet --value",
              "--type --state --property --lines --output")
_IP = _passt(r"show|list|ls|dev|up|get|[\w.:/@-]*[\d.:@/][\w.:/@-]*|lo|[a-z]+\d+")
UNTER: dict[str, dict[str, P]] = {
    "systemctl": {u: P(*_SYSTEMCTL, _EINHEIT) for u in ("status", "is-active", "is-enabled", "is-failed", "list-units", "list-unit-files",
                                                       "list-timers", "list-sockets", "list-dependencies", "show", "cat")}
    | {u: P(angaben=_nichts) for u in ("get-default", "is-system-running")},
    "docker": _DOCKER, "podman": _DOCKER,
    "apt": {"list": P(lang="--installed --upgradable --all-versions", angaben=_passt(r"[\w.+:-]+")), "show": P(angaben=_passt(r"[\w.+:-]+")),
            "policy": P(angaben=_passt(r"[\w.+:-]+"))},
    "snap": {"list": P(angaben=_nichts), "services": P(angaben=_nichts)},
    "ufw": {"status": P(angaben=_passt("verbose|numbered"))},
}
UNTER["docker-compose"] = {k.split()[1]: v for k, v in _DOCKER.items() if k.startswith("compose ")}
_FASSUNG = {"node", "npm", "python3", "python", "php", "nginx", "docker", "git", "java", "go", "ruby", "perl", "gcc", "psql", "mysql", "mariadb",
            "redis-server", "apache2", "podman", "ssh", "openssl", "systemctl", "bash"}
_FIND_WERT = {"-name", "-iname", "-path", "-ipath", "-type", "-size", "-mtime", "-mmin", "-atime", "-ctime", "-maxdepth", "-mindepth", "-user",
              "-group", "-perm", "-printf"}
_FIND_OHNE = {"-not", "!", "-o", "-or", "-a", "-and", "-print", "-print0", "-empty", "-ls", "-xdev", "-mount"}
_ENDLOS = re.compile(r"(?:^|[|;&\s])(?:tail(?=\s)[^|;&]*\s(?:-\w*[fF]\w*\b|--follow)|(?:journalctl|(?:docker|podman)\s+(?:compose\s+)?logs|"
                     r"docker-compose\s+logs)(?=\s)[^|;&]*\s(?:-\w*f\w*\b|--follow)|dmesg(?=\s)[^|;&]*\s(?:-w\b|--follow)|watch\s)")


def endlos(befehl: str) -> bool:
    """Läuft von selbst nie zu Ende („tail -f“)."""
    return bool(_ENDLOS.search(befehl)) and not re.search(r"\btimeout\s", befehl)


_ZAHLWERT = re.compile(r"[+-]?\d+[A-Za-z]?", re.ASCII)


def _wert(p: P, name: str, worte: list[Wort], i: int, rest: list[Wort]) -> None:
    """Das Wort hinter einem Schalter: Ist es wirklich dessen Wert und nicht ein eigener Schalter oder eine Datei?"""
    if i >= len(worte) or worte[i].muster:
        raise Unklar("value missing")
    t = worte[i].text
    if _ZAHLWERT.fullmatch(t):
        return
    if t.startswith("-") or p.zahlwert and name in p.zahlwert.split():
        raise Unklar(f"value of {name}")
    if rest and p.angaben in (_dateien, _grep, _sed, _awk, _jq):
        raise Unklar("option after a file")         # auf BSD enden die Schalter mit der ersten Datei, der Wert wäre dort auch eine


def _schalter(p: P, worte: list[Wort], ort: str) -> None:
    """Jeden Schalter gegen die Liste halten; was übrig bleibt, prüft das Programm selbst."""
    lang, langwert = set(p.lang.split()), set(p.langwert.split())
    rest, da, i = [], set(), 0
    while i < len(worte):
        w = worte[i]
        t = w.text
        i += 1
        if not t.startswith("-") or t == "-":
            rest.append(w)
            continue
        if w.muster:
            raise Unklar("pattern in option")
        if t == "--":
            rest += worte[i:]
            break
        if t.startswith("--"):
            name, gleich, _ = t.partition("=")
            if gleich and name in langwert or not gleich and name in lang:
                da.add(name)
            elif not gleich and name in langwert:
                _wert(p, name, worte, i, rest)
                da.add(name)
                i += 1
            else:
                raise Unklar(f"option {name}")
            continue
        if p.zahl and re.fullmatch(r"-\d+", t):
            continue
        for k, c in enumerate(t[1:], 1):
            if c in p.wert:
                da.add("-" + c)
                if k == len(t) - 1:
                    _wert(p, "-" + c, worte, i, rest)
                    i += 1
                break
            if c not in p.kurz:
                raise Unklar(f"option -{c}")
            da.add("-" + c)
    if p.angaben:
        p.angaben(rest, da, ort)


def _find(worte: list[Wort], ort: str) -> None:
    i = 0
    while i < len(worte) and not worte[i].text.startswith(("-", "!")):
        _pfad(worte[i], ort, False)
        i += 1
    while i < len(worte):
        t = worte[i].text
        if t in _FIND_WERT and i + 1 < len(worte) and not worte[i + 1].muster:
            i += 2
        elif t in _FIND_OHNE:
            i += 1
        else:
            raise Unklar(f"find {t}")


def _ip(worte: list[Wort]) -> None:
    rest = [w.text for w in worte]
    while rest and rest[0] in ("-4", "-6", "-br", "-brief", "-s", "-c", "-color", "-o", "-j", "-d"):
        rest.pop(0)
    if not rest or rest.pop(0) not in ("a", "addr", "address", "l", "link", "r", "route", "n", "neigh", "rule"):
        raise Unklar("ip")
    if rest and rest.pop(0) not in ("show", "list", "ls"):
        raise Unklar("ip")
    if any(w.muster for w in worte) or not all(re.fullmatch(r"dev|up|default|[a-z][\w.@-]*\d[\w.@-]*|lo|[\da-f.:]+(?:/\d+)?", x, re.ASCII) for x in rest):
        raise Unklar("ip")


def _pruefe(worte: list[Wort], ort: str, zusatz: dict[str, tuple[str, ...]], system: str) -> None:
    name, rest = worte[0].text, worte[1:]
    if worte[0].muster:
        raise Unklar("program")
    texte = [w.text for w in rest]
    if name in _FASSUNG and len(rest) == 1 and texte[0] in ("--version", "-v", "-V", "-version") and not (name in ("python", "python3", "bash", "perl") and texte[0] == "-v"):
        return
    if any(w.muster for w in rest) and name not in PROGRAMME and name != "find":
        raise Unklar("pattern")
    if name in zusatz:                              # Befehle eines Plugins, das der Nutzer eingeschaltet hat
        if any(re.fullmatch(m, " ".join(texte), re.ASCII) for m in zusatz[name]):
            return
        raise Unklar(name)
    if name == "echo":
        return _text(rest, set(), ort)
    if name == "find":
        return _find(rest, ort)
    if name == "ip":
        return _ip(rest)
    if name == "ps" and texte and re.fullmatch(r"-aux[wf]*", texte[0]):       # die Schreibweise ist verbreitet und meint „ps aux“
        return _schalter(PROGRAMME["ps"], rest[1:], ort)
    if name == "ps" and (any(re.search(r"env", t, re.I) for t in texte) or "BSD" in system and any(re.match(r"-\w*e", t) for t in texte)):
        raise Unklar("environment")
    if name == "command":
        if len(rest) == 2 and texte[0] == "-v" and re.fullmatch(r"[\w.+-]+", texte[1], re.ASCII):
            return
        raise Unklar(name)
    if name == "service":
        if texte == ["--status-all"] or len(rest) == 2 and re.fullmatch(r"[\w.@-]+", texte[0], re.ASCII) and texte[1] == "status":
            return
        raise Unklar(name)
    if name == "apt-cache" and texte[:1] and texte[0] not in ("policy", "show"):
        raise Unklar(name)
    if name in ("dpkg", "rpm") and not (texte and re.fullmatch(r"-[lLsS]" if name == "dpkg" else r"-q[ailR]*", texte[0])):
        raise Unklar(name)
    if name in UNTER:
        if name == "systemctl" and texte == ["--failed"] or name == "systemctl" and not texte:
            return
        vorn = []                                   # „systemctl --no-pager status x“
        while name == "systemctl" and rest and rest[0].text in ("--no-pager", "--user", "--full", "-l"):
            vorn.append(rest.pop(0))
        for k in (2, 1):
            if p := UNTER[name].get(" ".join(w.text for w in rest[:k])):
                return _schalter(p, rest[k:], ort)
        raise Unklar(name)
    if name not in PROGRAMME:
        raise Unklar(f"unknown program {name}")
    _schalter(PROGRAMME[name], rest, ort)


def pruefen(befehl: str, zusatz: dict[str, tuple[str, ...]] | None = None, system: str = "Linux") -> str:
    """Der Befehl, wie er zum Server geht, wenn er sicher nur liest; sonst Unklar mit dem Grund (englisch, fürs Modell)."""
    befehl = str(befehl).strip()
    if len(befehl) > MAX or re.search(r"[\x00-\x08\x0b-\x1f\x7f\x85\u2028\u2029]", befehl):
        raise Unklar("length or control characters")
    teile, ort, out = _zerlegen(befehl), "~", []
    for nr, (trenner, worte, um) in enumerate(teile):
        if worte[0].text == "cd":
            # nur am Anfang und mit &&: Sonst stünde nicht fest, in welchem Ordner der Rest läuft
            if nr or len(teile) < 2 or teile[1][0] != "&&" or len(worte) != 2 or worte[1].muster or not re.match(r"/|~/|~$", worte[1].text):
                raise Unklar("cd")
            if any(t not in ("&&", "|") for t, _, _ in teile[1:]):
                raise Unklar("; or || after cd")      # gibt es den Ordner nicht, liefe der Rest woanders
            _pfad(worte[1], ort, False)
            ort = worte[1].text.rstrip("/")
        else:
            _pruefe(worte, ort, zusatz or {}, system)
        out.append((f" {trenner} " if trenner not in ("", ";") else "; " if trenner else "") + " ".join(map(_schreiben, worte)) + um)
    return "".join(out)
