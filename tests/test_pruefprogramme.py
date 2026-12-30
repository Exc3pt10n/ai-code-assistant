"""shellcheck, actionlint, osv-scanner und gitleaks vor dem Pull-Request (kern/pruefprogramme.py)."""
import io
import json
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import gitchat, lint, pruefprogramme as pp, werkzeuge  # noqa: E402
from kern.tools import ToolResult  # noqa: E402
from test_ghpruefung import Gh, _ablauf  # noqa: E402
from test_iobroker import _box, _git, _repo  # noqa: E402

CI = """on:
  pull_request:
jobs:
  scripts:
    name: Skripte (shellcheck, actionlint)
    steps:
      - name: shellcheck
        run: |
          docker run --rm -v "$PWD:/mnt" -w /mnt koalaman/shellcheck:v0.11.0 -S warning -e SC2034 \\
            deploy/*.sh ../weg/*.sh /etc/*.sh
      - name: actionlint
        run: docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:1.7.12
      - run: |
          docker run --rm -v "$PWD:/repo" zricethezav/gitleaks:v8.28.0 git /repo --redact
      - run: |
          docker run --rm -v "$PWD:/src" ghcr.io/google/osv-scanner:v2.2.2 \\
            scan source --lockfile /src/bun.lock --format json > osv.json || true
          python3 scripts/gate.py osv.json
"""


def _ci(schritt: str) -> pp.Lauf:
    return pp.lesen([f"on: pull_request\njobs:\n  a:\n    steps:\n      - {schritt}\n      - run: npm test\n"])


def test_reads_what_github_runs():
    lauf = pp.lesen([CI])
    assert lauf.programme == set(pp.NAMEN)
    assert (lauf.stufe, lauf.ohne, lauf.muster) == ("warning", {"SC2034"}, ["deploy/*.sh"])      # nichts außerhalb des Projekts
    assert (lauf.listen, lauf.schwelle) == (["bun.lock"], pp.SCHWELLE)                             # ein Skript wertet den Bericht aus


@pytest.mark.parametrize("schritt, programme", [
    ("run: shellcheck a.sh", {"shellcheck"}), ("run: find . -name '*.sh' | xargs shellcheck", {"shellcheck"}),
    ("uses: gitleaks/gitleaks-action@v2", {"gitleaks"}), ("uses: ludeeus/action-shellcheck@2.0.0", {"shellcheck"}),
    ("run: sudo apt-get install -y shellcheck", set()), ("run: shellcheck a.sh || true", set()), ("name: shellcheck", set()),
    ("run: echo shellcheck", set()), ("run: actionlint\n        continue-on-error: true", set()),
    ("run: osv-scanner scan -L bun.lock || true", set()), ("run: osv-scanner scan -L bun.lock", {"osv-scanner"})])
def test_recognizes_only_checks_that_can_fail(schritt, programme):
    assert _ci(schritt).programme == programme


def test_osv_threshold_and_accepted(tmp_path):
    assert _ci("run: osv-scanner scan -L bun.lock").schwelle == 0
    (tmp_path / "security").mkdir()
    (tmp_path / "security/osv-accepted.txt").write_text("GHSA-ok # Grund\n", encoding="utf-8")

    def paket(name, kennung, schwere):
        fest = {"id": kennung, "affected": [{"package": {"name": name}, "ranges": [{"events": [{"introduced": "0"}, {"fixed": "1.2.4"}]}]}]}
        return {"package": {"name": name, "version": "1.2.3"}, "groups": [{"ids": [kennung], "max_severity": schwere}], "vulnerabilities": [fest]}
    aus = "Scanned 3 packages\n" + json.dumps({"results": [{"packages": [
        paket("a", "GHSA-1", "8.1"), paket("b", "GHSA-ok", "9.0"), paket("c", "GHSA-3", "5.0"), paket("d", "GHSA-4", "")]}]})
    assert pp.osv_funde(tmp_path, aus, 7.0) == ["a@1.2.3: CVSS 8.1, GHSA-1, fixed in 1.2.4"]
    assert len(pp.osv_funde(tmp_path, aus, 0.0)) == 3
    assert pp.osv_funde(tmp_path, "error when retrieving vulns: Forbidden", 7.0) is None


def test_missing_programs_do_not_stop_the_pull_request(tmp_path, monkeypatch):
    monkeypatch.setattr(pp.shutil, "which", lambda n, *a, **k: None if n in pp.NAMEN else shutil.which(n, *a, **k))
    root = tmp_path / "p"
    (root / "deploy").mkdir(parents=True)
    (root / "deploy/a.sh").write_text("cd $1\n")
    (root / "bun.lock").write_text("{}")
    _ablauf(root, CI)
    _repo(root)
    tb = _box(root)
    assert tb._vor_pull_request(root, "fix/a", Gh()) is None
    assert set(tb.pr_ungeprueft["fix/a"]) == set(pp.NAMEN)


def test_findings_stop_it_once(tmp_path, monkeypatch):
    root = tmp_path / "p"
    (root / "deploy").mkdir(parents=True)
    (root / "deploy/a.sh").write_text("cd $1\n")
    (root / "bun.lock").write_text("{}")
    _ablauf(root, CI)
    _repo(root)
    monkeypatch.setattr(pp, "shellcheck", lambda r, rel, t, stufe, ohne: [(1, "SC2164", "Use cd || exit")])
    monkeypatch.setattr(pp, "actionlint", lambda *a: [])
    monkeypatch.setattr(pp, "gitleaks", lambda *a: [("x.py", 3, "aws-access-token", "(commit abc)")])
    monkeypatch.setattr(pp.shutil, "which", lambda n, *a, **k: n)
    tb = _box(root)
    befehle = []
    monkeypatch.setattr(tb, "t_run_command", lambda c, timeout=None: befehle.append(c) or ToolResult('{"results": []}', "ok"))
    r = tb._vor_pull_request(root, "fix/a", Gh())
    assert not r.ok and "deploy/a.sh:1: SC2164" in r.text and "x.py:3: aws-access-token" in r.text and "actionlint" not in r.text
    assert befehle == ["osv-scanner scan source --lockfile bun.lock --format json"] and tb.pr_ungeprueft["fix/a"] == []
    assert tb._vor_pull_request(root, "fix/a", Gh()) is None


def test_offered_only_where_github_runs_them(tmp_path, monkeypatch):
    monkeypatch.setattr(werkzeuge, "_which", lambda n: None)
    assert not werkzeuge.braucht_pruefer(tmp_path)
    assert "pruefer" not in [x["id"] for x in werkzeuge.plan([], tmp_path)]
    _ablauf(tmp_path, CI)
    assert next(x for x in werkzeuge.plan([], tmp_path) if x["id"] == "pruefer")["checked"]
    assert werkzeuge.baustein_zu("actionlint")["id"] == "pruefer"


def test_every_system_has_a_checksum():
    systeme = {frozenset(d) for _, d in pp.FASSUNGEN.values()}
    assert len(systeme) == 1 and pp.system() in next(iter(systeme))
    assert all(len(s) == 64 for _, d in pp.FASSUNGEN.values() for _, s in d.values())


def test_broken_download_keeps_the_old_programs(tmp_path, monkeypatch):
    monkeypatch.setattr(werkzeuge, "base", lambda: tmp_path)
    (tmp_path / "pruefer").mkdir()
    (tmp_path / "pruefer/alt").write_text("x")

    def laden(url, sha, progress=None):
        p = tmp_path / "geladen.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("LICENSE", io.StringIO("x").read())
        return p
    monkeypatch.setattr(werkzeuge, "download", laden)
    monkeypatch.setattr(pp, "quelle", lambda repo: ("1", "https://example.com/a.zip", "0"))
    with pytest.raises(werkzeuge.ToolError):
        werkzeuge.install_pruefer(lambda t: None, None)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["pruefer"] and (tmp_path / "pruefer/alt").exists()


# ---------------------------------------------------------------- mit echten Programmen, wenn sie da sind
@pytest.mark.skipif(not shutil.which("shellcheck"), reason="shellcheck fehlt")
def test_real_shellcheck_reports_only_new_problems(tmp_path):
    alt = "#!/bin/bash\r\ncd $1\r\n"
    (tmp_path / "a.sh").write_bytes(alt.encode())
    used, funde = lint.check(tmp_path, {"a.sh": (alt, alt + "cd /tmp/x\r\n")})
    assert "shellcheck" in used and [(i.line, i.code) for i in funde if i.tool == "shellcheck"] == [(3, "SC2164")]


@pytest.mark.skipif(not shutil.which("actionlint"), reason="actionlint fehlt")
def test_real_actionlint(tmp_path):
    _ablauf(tmp_path, text := "on: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo ${{ github.gibtsnicht }}\n")
    used, funde = lint.check(tmp_path, {".github/workflows/ci.yml": (None, text)})
    assert "actionlint" in used and any("gibtsnicht" in i.msg and i.line == 6 for i in funde)


@pytest.mark.skipif(not shutil.which("gitleaks"), reason="gitleaks fehlt")
def test_real_gitleaks_looks_at_new_commits_and_hides_the_value(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    _repo(tmp_path)
    basis = gitchat.git(tmp_path, "rev-parse", "HEAD").strip()
    wert = "gh" + "p_" + "kQ7vZ2mX9rT4bN6cW1sD8fG3hJ5lPaYeUiRo"
    (tmp_path / "b.py").write_text(f'github = "{wert}"\n')
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "b")
    funde = pp.gitleaks(tmp_path, basis)
    assert [(f[0], f[1]) for f in funde] == [("b.py", 1)] and wert not in str(funde)
