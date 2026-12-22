"""Umgebung rechts: Messwerte und Zweigwechsel."""
import os
import subprocess
import time

import pytest

from kern import hardware as h
from kern.github import GitHub, GitHubError
from kern.project import git_info, git_info_reset


def g(root, *a):
    return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *a], cwd=root, check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    src, clone = tmp_path / "src", tmp_path / "clone"
    src.mkdir()
    g(src, "init", "-q", "-b", "master")
    (src / "a.txt").write_text("eins\n")
    g(src, "add", "."), g(src, "commit", "-qm", "Erster Stand")
    g(src, "switch", "-qc", "fix/größe#1")
    (src / "a.txt").write_text("zwei\n")
    g(src, "commit", "-qam", "Fehler | behoben")
    g(src, "switch", "-q", "master")
    g(tmp_path, "clone", "-q", str(src), str(clone))
    return clone


def test_branches_include_those_only_on_github(repo):
    b = GitHub("").branches(repo)
    assert [(x["name"], x["local"], x["default"]) for x in b] == [("master", True, True), ("fix/größe#1", False, False)]
    assert b[1]["subject"] == "Fehler | behoben" and b[1]["time"] > 0


def test_switch_to_remote_branch_and_back(repo):
    gh = GitHub("")
    gh.switch(repo, "fix/größe#1")
    assert (repo / "a.txt").read_text() == "zwei\n"
    git_info_reset(repo)
    info = git_info(repo)
    assert info["last"]["subject"] == "Fehler | behoben" and info["default_branch"] == "master"
    gh.switch(repo, "master")
    assert (repo / "a.txt").read_text() == "eins\n"


def test_switch_refuses_open_changes_and_unknown_names(repo):
    gh = GitHub("")
    (repo / "a.txt").write_text("offen\n")
    with pytest.raises(GitHubError, match="offene Änderungen"):
        gh.switch(repo, "fix/größe#1")
    assert (repo / "a.txt").read_text() == "offen\n"
    for bad in ("--detach", "gibtsnicht", "", "HEAD~1"):
        with pytest.raises(GitHubError, match="gibt es nicht"):
            gh.switch(repo, bad)


def test_switch_works_without_github(tmp_path):
    g(tmp_path, "init", "-q", "-b", "main")
    (tmp_path / "a.txt").write_text("x")
    g(tmp_path, "add", "."), g(tmp_path, "commit", "-qm", "x"), g(tmp_path, "branch", "neu")
    GitHub("").switch(tmp_path, "neu")
    assert g(tmp_path, "branch", "--show-current").strip() == "neu"


def test_adl_values_only_plausible():
    raw = {"clock": (1, 2480), "temp": (1, 61), "mem_temp": (0, 70), "fan_rpm": (1, 0), "hotspot": (1, 65535),
           "asic_power": (0, 0), "board_power": (1, 301)}
    assert h.adl_values(raw) == {"clock": 2480, "temp": 61, "fan_rpm": 0, "power": 301}
    assert h.adl_values({"asic_power": (1, 180), "board_power": (0, 0)}) == {"power": 180}
    assert h.adl_values({"temp": (1, 0)}) == {}


def test_pick_adapters_never_guesses_between_two_cards():
    big, igpu = (0, 3, "AMD Radeon RX 7900 XTX"), (4, 16, "AMD Radeon(TM) Graphics")
    assert h.pick_adapters([big, (1, 3, big[2]), igpu], "AMD Radeon RX 7900 XTX") == [0, 1]
    assert h.pick_adapters([big, igpu], "etwas anderes") == []
    assert h.pick_adapters([big, (1, 3, big[2])], "etwas anderes") == [0, 1]


def test_ollama_processes():
    assert all(h.is_ollama_process(n) for n in ("ollama.exe", "Ollama app.exe", "llama-server.exe", "ollama_llama_server"))
    assert not any(h.is_ollama_process(n) for n in ("llama-server-tool.exe", "python.exe", "notollama.exe"))


def test_ollama_usage_sums(monkeypatch):
    monkeypatch.setattr(h, "IS_WINDOWS", False)
    monkeypatch.setattr(h, "_linux_processes", lambda: {5: ("ollama", 2**30), 6: ("llama-server", 2**30)})
    assert h.ollama_usage({6: 20 * 2**30, 99: 2**30}) == {"ram_gb": 2.0, "vram_gb": 20.0}
    assert h.ollama_usage() == {"ram_gb": 2.0, "vram_gb": None}
    monkeypatch.setattr(h, "_linux_processes", dict)
    assert h.ollama_usage() is None


def test_live_has_all_parts():
    h.live()
    time.sleep(1.2)
    d = h.live()
    assert d["ram"]["total_gb"] > 0 and d["cpu_info"]["name"] and d["cpu_info"]["threads"] and d["disk"]["total_gb"] > 0
    if os.name == "nt":
        print(d)
        assert d["cpu_info"]["mhz"] and "Family" not in d["cpu_info"]["name"]


@pytest.mark.skipif(os.name != "nt", reason="nur unter Windows")
def test_windows_process_list_reads_memory(monkeypatch):
    monkeypatch.setattr(h, "is_ollama_process", lambda n: n.lower().startswith("python"))
    procs = h._windows_processes()
    assert procs[os.getpid()][1] > 5 * 2**20
    assert h._amd_sensors("AMD Radeon RX 7900 XTX") == {}      # kein AMD-Treiber auf dem Testrechner: kein Absturz


def test_ui_prefs_survive_a_restart_and_are_escaped(tmp_path, monkeypatch):
    """Die App hat bei jedem Start einen anderen Port; Anzeige-Einstellungen müssen deshalb beim Server liegen."""
    import json
    import urllib.request
    from html import unescape
    from kern.server import App, clean_prefs, serve
    monkeypatch.setenv("KERN_HOME", str(tmp_path / "h"))
    app = App()
    app.update_settings({"ui_prefs": {"aca.envext": "1", "aca.x": '"><script>alert(1)</script>', "fremd": "nein"}})
    app.update_settings({"ui_prefs": {"aca.env": "1", "aca.envext": None}})
    neu = App()                                              # Neustart
    httpd = serve(neu, 0)
    try:
        html = urllib.request.urlopen(f"http://127.0.0.1:{httpd.server_address[1]}/?token={neu.token}").read().decode()
    finally:
        httpd.shutdown()
    assert "<script>alert" not in html
    raw = html.split('name="ui-prefs" content="')[1].split('">')[0]
    assert json.loads(unescape(raw)) == {"aca.x": '"><script>alert(1)</script>', "aca.env": "1"}
    assert clean_prefs("quatsch") == {} and len(clean_prefs({f"aca.k{i}": "1" for i in range(200)})) == 60
    assert clean_prefs({"aca.lang": "x" * 5000}) == {}
