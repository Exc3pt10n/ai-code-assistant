import io
import os
import re
import zipfile

import pytest

from kern import werkzeuge as w


def test_php_source_picks_newest_nts_x64():
    idx = {"8.3": {"version": "8.3.9", "nts-vs16-x64": {"zip": {"path": "php-8.3.9-nts-Win32-vs16-x64.zip", "sha256": "a" * 64}}},
           "8.10": {"version": "8.10.1", "ts-vs18-x64": {"zip": {"path": "ts.zip", "sha256": "b" * 64}},
                    "nts-vs18-x64": {"zip": {"path": "php-8.10.1-nts-Win32-vs18-x64.zip", "sha256": "c" * 64}}}}
    assert w.php_source(idx) == ("8.10.1", "php-8.10.1-nts-Win32-vs18-x64.zip", "c" * 64)


def test_git_source_uses_digest_or_release_notes():
    rel = {"tag_name": "v2.56.1.windows.1", "assets": [
        {"name": "MinGit-2.56.1-busybox-64-bit.zip", "browser_download_url": "x", "digest": "sha256:" + "1" * 64},
        {"name": "MinGit-2.56.1-64-bit.zip", "browser_download_url": "https://e/m.zip", "digest": "sha256:" + "2" * 64}]}
    assert w.git_source(rel) == ("v2.56.1.windows.1", "https://e/m.zip", "2" * 64)
    rel["assets"][1].pop("digest")
    rel["body"] = "| MinGit-2.56.1-64-bit.zip | " + "3" * 64 + " |"
    assert w.git_source(rel)[2] == "3" * 64


def test_download_rejects_wrong_checksum(tmp_path, monkeypatch):
    src = tmp_path / "a.bin"
    src.write_bytes(b"hallo")
    url = src.as_uri()
    import hashlib
    ok = w.download(url, hashlib.sha256(b"hallo").hexdigest())
    assert ok.read_bytes() == b"hallo"
    ok.unlink()
    with pytest.raises(w.ToolError):
        w.download(url, "0" * 64)


def test_extract_strips_top_folder_and_blocks_escape(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("node-v1-win-x64/node.exe", "x")
        z.writestr("node-v1-win-x64/../../boese.txt", "y")
        z.writestr("node-v1-win-x64/lib/a.js", "z")
    arc = tmp_path / "n.zip"
    arc.write_bytes(buf.getvalue())
    dest = tmp_path / "werkzeuge" / "node"
    w.extract(arc, dest, strip=1)
    assert (dest / "node.exe").read_text() == "x" and (dest / "lib" / "a.js").exists()
    assert not (tmp_path / "boese.txt").exists() and not (tmp_path / "werkzeuge" / "boese.txt").exists()


def test_activate_puts_app_tools_first(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "/usr/bin")
    d = w._dirs(tmp_path)["npm"]
    d.mkdir(parents=True)
    assert w.activate(tmp_path) == [str(d)]
    assert os.environ["PATH"].split(os.pathsep)[0] == str(d)
    assert w.activate(tmp_path) == []          # nicht doppelt


def test_php_ini_enables_extensions(tmp_path):
    (tmp_path / "php.ini-development").write_text(';extension_dir = "ext"\n;extension=mbstring\n;extension=openssl\n')
    w.php_ini(tmp_path)
    t = (tmp_path / "php.ini").read_text()
    assert 'extension_dir = "ext"' in t and "\nextension=mbstring" in t and "\nextension=openssl" in t


def test_failed_step_skips_dependents(monkeypatch, tmp_path):
    monkeypatch.setenv("KERN_HOME", str(tmp_path))
    calls = []

    def boom(log, progress):
        raise w.ToolError("kein Netz")
    monkeypatch.setitem(w.INSTALLERS, "node", boom)
    monkeypatch.setitem(w.INSTALLERS, "sprachserver", lambda log, progress: calls.append("npm") or "x")
    r = w.install(["sprachserver", "node"], log=lambda m: None)
    assert [x["id"] for x in r] == ["node", "sprachserver"] and not r[0]["ok"] and not r[1]["ok"]
    assert "Voraussetzung" in r[1]["text"] and calls == []


def test_mmap_off_only_when_model_fits_on_own_gpu(monkeypatch):
    from kern.backends import OllamaBackend, set_mmap
    be = OllamaBackend("http://127.0.0.1:1", 100)
    monkeypatch.setattr(be, "_file_sizes", lambda: {"gross:31b": 20 * 2**30, "klein:7b": 5 * 2**30})
    be.vram_bytes = 24 * 2**30
    assert be.load_opts("gross:31b") == {"use_mmap": False}      # 20 von 24 GB: passt
    assert be.load_opts("klein") == {}                           # unbekannte Größe: Ollama-Standard
    assert be.load_opts("gpt-oss:120b-cloud") == {}
    be.vram_bytes = 8 * 2**30
    assert be.load_opts("gross:31b") == {}                       # teilweise auf der CPU: Standard
    assert be.load_opts("klein:7b") == {"use_mmap": False}
    set_mmap(be, True)
    assert be.load_opts("gross:31b") == {"use_mmap": False}
    set_mmap(be, False)
    assert be.load_opts("klein:7b") == {}
    be.vram_bytes = 0
    import kern.hardware as hw
    monkeypatch.setattr(hw, "gpu_info", lambda: {"vram_gb": 16, "vendor": "intel", "integrated": True})
    set_mmap(be, "auto")
    assert be.vram_bytes == 0 and be.load_opts("klein:7b") == {}   # gemeinsamer Speicher: nichts ändern


def test_python_version_picks_newest_stable():
    from kern.werkzeuge import python_version
    assert python_version(["3.9.9", "3.14.11", "3.15.3", "3.16.0-a3", "2.7.18"]) == "3.15.3"


def test_download_checks_nuget_sha512(tmp_path, monkeypatch):
    import base64, hashlib, io
    from kern import werkzeuge
    data = b"paket"
    good = base64.b64encode(hashlib.sha512(data).digest()).decode()

    class R(io.BytesIO):
        headers = {}
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(werkzeuge.urllib.request, "urlopen", lambda *a, **k: R(data))
    f = werkzeuge.download("https://x/p.nupkg", None, sha512_b64=good)
    assert f.read_bytes() == data
    f.unlink()
    import pytest
    with pytest.raises(werkzeuge.ToolError):
        werkzeuge.download("https://x/p.nupkg", None, sha512_b64=base64.b64encode(b"x" * 64).decode())


def test_install_hints_fit_the_system():
    """Außerhalb von Windows hilft winget nicht."""
    import json
    from kern import datenbank, sprachen
    hinweise = json.dumps([sprachen.TOOLS, datenbank.TYPES])
    assert ("winget" in hinweise) == (os.name == "nt")


def test_only_fixed_versions_without_install_scripts():
    assert all(re.fullmatch(r"@?[^@]+@\d+\.\d+\.\d+", p) for p in w.NPM_PACKAGES)
    assert w.NPM_SCHUTZ == ["--ignore-scripts"]
