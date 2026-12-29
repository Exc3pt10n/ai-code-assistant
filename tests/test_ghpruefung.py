"""Vor dem Pull-Request prüfen, was GitHub prüft (kern/ghpruefung.py), und die Version von Adaptern nicht von Hand eintragen."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import ghpruefung  # noqa: E402
from kern.github import GitHubError  # noqa: E402
from kern.plugins.iobroker import dateien  # noqa: E402
from kern.tools import ToolResult  # noqa: E402
from test_iobroker import NEWS, _adapter, _box, _git, _repo  # noqa: E402

ZENTRAL = "on: workflow_call\njobs:\n  audit:\n    steps:\n      - run: npm ci\n      - name: Audit\n        run: npm audit --omit=dev --audit-level=high\n  release-guard:\n    steps:\n      - run: node guard.js\n"
RUFT = "on:\n  pull_request:\njobs:\n  ci:\n    uses: anna/ablaeufe/.github/workflows/ci.yml@v1\n"
AUDIT = "npm audit --omit=dev --audit-level=high"


class Gh:
    token = "t"

    def __init__(self, text=ZENTRAL):
        self.text, self.gelesen = text, []

    def read(self, repo, path, ref=""):
        self.gelesen.append((repo, path, ref))
        if self.text is None:
            raise GitHubError("weg")
        return {"text": self.text}

    def repo_name(self, root):
        return "anna/ioBroker.demo"

    def _req(self, *a):
        return [], {}


def _ablauf(root, text, name="ci.yml"):
    p = root / ".github/workflows" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def test_reads_reusable_workflows_of_pull_requests_only(tmp_path):
    _ablauf(tmp_path, RUFT)
    _ablauf(tmp_path, "on: push\njobs: {a: {steps: [{run: npm audit}]}}\n", "nacht.yml")
    g = Gh()
    texte = ghpruefung.ablaeufe(tmp_path, g)
    assert g.gelesen == [("anna/ablaeufe", ".github/workflows/ci.yml", "v1")] and len(texte) == 2
    assert dateien.verlangt_version(texte)
    assert len(ghpruefung.ablaeufe(tmp_path, Gh(None))) == 1          # nicht lesbar: kein Fehler
    assert ghpruefung.ablaeufe(tmp_path / "leer", g) == []


@pytest.mark.parametrize("lauf, erwartet", [
    ("npm audit --omit=dev --audit-level=high", AUDIT),
    ("npm audit --production --audit-level high; rm -rf x", "npm audit --production --audit-level=high"),
    ("npm audit --registry=http://boese.example --omit=dev", "npm audit --omit=dev"),
    ("npm audit --audit-level=${{ inputs.stufe }}", "npm audit --audit-level=high"),
    ("npm audit || true", None), ("npm audit fix", None), ("npm audit\n        continue-on-error: true", None), ("npm test", None)])
def test_audit_command_is_built_from_known_flags(tmp_path, lauf, erwartet):
    text = f"jobs:\n  a:\n    steps:\n      - name: A\n        run: {lauf}\n      - run: npm test\n"
    assert ghpruefung.audit_befehl(tmp_path, [text]) is None          # ohne Paketliste gibt es nichts zu prüfen
    (tmp_path / "package-lock.json").write_text("{}")
    assert ghpruefung.audit_befehl(tmp_path, [text]) == erwartet


def test_only_real_vulnerabilities_count():
    assert ghpruefung.luecken("node-forge\n1 high severity vulnerability") and ghpruefung.luecken("5 vulnerabilities (1 low, 4 high)")
    assert not ghpruefung.luecken("found 0 vulnerabilities") and not ghpruefung.luecken("npm error code ENOTFOUND")


@pytest.mark.parametrize("text, ja", [
    (ZENTRAL, True), ("run: |\n git diff origin/${{ github.base_ref }} -- package.json\n # version", True),
    ("jobs:\n  check-and-lint:\n    uses: ioBroker/testing-action-check@v1\n    with: {node-version: 22}\n", False)])
def test_knows_if_github_wants_a_new_version(text, ja):
    assert dateien.verlangt_version([text]) is ja


def test_checks_once_per_commit_before_the_pull_request(tmp_path, monkeypatch):
    root = _adapter(tmp_path)
    _repo(root)
    _ablauf(root, RUFT)
    g = Gh()
    tb = _box(root, g)
    lauf = {"r": ToolResult("node-forge\n1 high severity vulnerability", "Exit 1", ok=False)}
    befehle = []
    monkeypatch.setattr(tb, "t_run_command", lambda c, timeout=None: befehle.append(c) or lauf["r"])
    r = tb._vor_pull_request(root, "fix/a", g)
    assert not r.ok and "still have 0.2.1" in r.text and "Call adapter_version" in r.text and "node-forge" in r.text
    assert befehle == [AUDIT]
    assert tb._vor_pull_request(root, "fix/a", g) is None and len(befehle) == 1      # derselbe Commit: das Modell will es so
    # Version steht da, aber ohne Commit; npm audit scheitert nur am Netz
    lauf["r"] = ToolResult("npm error code ENOTFOUND", "Exit 1", ok=False)
    _git(root, "commit", "-q", "--allow-empty", "-m", "a")
    assert tb.run("adapter_version", {"version": "patch", "news": NEWS}).ok
    r = tb._vor_pull_request(root, "fix/a", g)
    assert "already in the files: commit it" in r.text and "npm audit" not in r.text
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "0.2.2")
    assert tb._vor_pull_request(root, "fix/a", g) is None


def test_nothing_is_demanded_that_github_does_not_check(tmp_path):
    root = _adapter(tmp_path)
    _repo(root)
    assert _box(root)._vor_pull_request(root, "fix/a", Gh()) is None
    _ablauf(root, RUFT)
    assert _box(root)._vor_pull_request(root, "fix/a", Gh("jobs: {}")) is None


# ---------------------------------------------------------------- Version von Hand
def _hand(tb, rel, alt, neu):
    tb.run("read_file", {"path": rel})
    return tb.run("edit_file", {"path": rel, "old_text": alt, "new_text": neu})


def test_manual_version_is_sent_to_the_tool_once(tmp_path):
    root = _adapter(tmp_path)
    vorher = (root / "package.json").read_bytes()
    tb = _box(root)
    r = _hand(tb, "package.json", '"version": "0.2.1"', '"version": "0.3.0"')
    assert not r.ok and "Call adapter_version once" in r.text and (root / "package.json").read_bytes() == vorher
    assert "adapter_version" in _hand(tb, "README.md", "### 0.2.1 (2026", "### 0.3.0 (2026-02-02)\n\n- Neu\n\n### 0.2.1 (2026").text
    assert "adapter_version" in _hand(tb, "io-package.json", '"news": {', '"news": {\n"0.3.0": {"en": "New"},').text
    r = tb.run("write_file", {"path": "package.json", "content": vorher.decode().replace("0.2.1", "0.4.0")})
    assert not r.ok and "0.4.0" in r.text
    assert _hand(tb, "package.json", '"version": "0.2.1"', '"version": "0.3.0"').ok        # zweites Mal: Absicht
    # Angleichen an die schon eingetragene Version ist keine Handarbeit
    assert _hand(tb, "io-package.json", '"version": "0.2.1"', '"version": "0.3.0"').ok


def test_other_edits_and_release_script_are_not_touched(tmp_path):
    root = _adapter(tmp_path)
    tb = _box(root)
    assert _hand(tb, "package.json", '"name": "iobroker.demo"', '"name": "iobroker.demo2"').ok
    assert _hand(tb, "README.md", "- (alt) Kleinigkeit", "- (alt) Kleine Sache").ok
    assert dateien.von_hand(root, "package.json", '<<<<<<< a\n"version": "1"', '{"version": "9.0.0"}') is None
    skript = _adapter(tmp_path / "b", devDependencies={"@alcalzone/release-script": "1"})
    assert _hand(_box(skript), "package.json", '"version": "0.2.1"', '"version": "0.3.0"').ok
    assert json.loads((skript / "package.json").read_text())["version"] == "0.3.0"
