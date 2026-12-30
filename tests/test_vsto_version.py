"""Version eines Office-Add-ins samt Änderungsliste in einem Schritt (kern/plugins/vsto/fassung.py)."""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import plugins  # noqa: E402
from kern.plugins.vsto import fassung  # noqa: E402
from test_iobroker import _box  # noqa: E402

HAUPT = ('<?xml version="1.0" encoding="utf-8"?>\n<Project ToolsVersion="15.0" xmlns="http://schemas.microsoft.com/developer/msbuild/2003">\n  <PropertyGroup>\n'
         "    <ApplicationVersion>2.0.1.7</ApplicationVersion>\n  </PropertyGroup>\n  <ItemGroup>\n    <PackageReference Include=\"X\"><Version>2.0.1</Version>"
         '</PackageReference>\n    <Compile Include="Properties\\AssemblyInfo.cs" />\n  </ItemGroup>\n'
         '  <Import Project="$(VSToolsPath)\\OfficeTools\\Microsoft.VisualStudio.Tools.Office.targets" />\n</Project>\n')
INFO = '// [assembly: AssemblyVersion("1.0.*")]\n[assembly: AssemblyVersion("2.0.1")]\n[assembly: AssemblyFileVersion("2.0.1.0")]\n'
CORE = '<Project Sdk="Microsoft.NET.Sdk">\n  <PropertyGroup>\n    <Version>{0}</Version>\n  </PropertyGroup>\n</Project>\n'
LISTE = ("# Änderungsprotokoll\n\nText.\n\n## [Unveröffentlicht]\n\n### Intern\n- Schon da.\n\n## [2.0.1] – 2026-12-01\n\n### Behoben\n- Alt.\n")


def _projekt(root, liste=LISTE):
    for rel, t in {"Demo/Demo.csproj": HAUPT, "Demo/Properties/AssemblyInfo.cs": INFO, "Demo.Core/Demo.Core.csproj": CORE.format("2.0.1"),
                   "Fremd/Fremd.csproj": CORE.format("7.1.0"), "CHANGELOG.md": liste}.items():
        if t is not None:
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(b"\xef\xbb\xbf" * rel.endswith(".cs") + t.replace("\n", "\r\n").encode())
    return root


def _text(root, rel):
    return (root / rel).read_bytes().decode("utf-8-sig").replace("\r\n", "\n")


def test_all_places_and_the_changelog_in_one_step(tmp_path):
    root = _projekt(tmp_path / "p")
    r = _box(root).run("addin_version", {"version": "patch", "changes": {"fixed": ["- Summe stimmt."]}})
    assert r.ok and r.summary == "2.0.1 → 2.0.2", r.text
    assert "<ApplicationVersion>2.0.2.0<" in _text(root, "Demo/Demo.csproj") and "<Version>2.0.1<" in _text(root, "Demo/Demo.csproj")
    assert _text(root, "Demo/Properties/AssemblyInfo.cs") == INFO.replace("2.0.1", "2.0.2")
    assert "2.0.2" in _text(root, "Demo.Core/Demo.Core.csproj") and "7.1.0" in _text(root, "Fremd/Fremd.csproj")
    assert ("## [Unveröffentlicht]\n\n## [2.0.2] – noch nicht veröffentlicht\n\n### Behoben\n- Summe stimmt.\n\n### Intern\n- Schon da.\n\n"
            "## [2.0.1] – 2026-12-01\n\n### Behoben\n- Alt.\n") in _text(root, "CHANGELOG.md")
    roh = (root / "Demo/Properties/AssemblyInfo.cs").read_bytes()
    assert roh.startswith(b"\xef\xbb\xbf") and b"\r\n" in roh


def test_raised_only_once_per_release_and_level_follows(tmp_path):
    root = _projekt(tmp_path / "p")
    tb = _box(root)
    assert tb.run("addin_version", {"version": "patch", "changes": {"fixed": ["A."]}}).ok
    (root / "Demo/Demo.csproj").write_text(_text(root, "Demo/Demo.csproj").replace("2.0.2.0", "2.0.2.5"), encoding="utf-8")
    r = tb.run("addin_version", {"version": "patch", "changes": {"fixed": ["B."]}})
    assert r.ok and "stays" in r.text and "2.0.2.5" in _text(root, "Demo/Demo.csproj")      # Visual Studio hat gezählt, das bleibt
    r = tb.run("addin_version", {"version": "minor", "changes": {"added": ["C."]}})
    assert r.summary == "2.0.2 → 2.1.0" and "2.1.0.0" in _text(root, "Demo/Demo.csproj")
    t = _text(root, "CHANGELOG.md")
    assert "2.0.2" not in t and "### Hinzugefügt\n- C.\n\n### Behoben\n- A.\n- B.\n\n### Intern" in t
    assert tb.run("addin_version", {"version": "none", "changes": {"internal": ["D."]}}).ok
    assert "- Schon da.\n- D.\n\n## [2.0.1]" in _text(root, "CHANGELOG.md")


def test_internal_change_does_not_raise_the_version(tmp_path):
    root = _projekt(tmp_path / "p")
    assert _box(root).run("addin_version", {"version": "none", "changes": {"internal": ["Nur Tests."]}}).ok
    assert "## [Unveröffentlicht]\n\n### Intern\n- Schon da.\n- Nur Tests.\n\n## [2.0.1]" in _text(root, "CHANGELOG.md")
    assert "2.0.1.7" in _text(root, "Demo/Demo.csproj")


@pytest.mark.parametrize("version, changes", [("2.0.1", {"fixed": ["A"]}), ("1.9.0", {"fixed": ["A"]}), ("bald", {"fixed": ["A"]}), ("patch", {})])
def test_refuses_without_changing_anything(tmp_path, version, changes):
    root = _projekt(tmp_path / "p")
    assert not _box(root).run("addin_version", {"version": version, "changes": changes}).ok
    assert "2.0.1.7" in _text(root, "Demo/Demo.csproj") and _text(root, "CHANGELOG.md") == LISTE


def test_tag_counts_as_released_and_english_changelog(tmp_path):
    root = _projekt(tmp_path / "p", "# Changes\n\n## [Unreleased]\n")
    for a in (["init", "-q"], ["add", "-A"], ["-c", "user.name=x", "-c", "user.email=x@example.com", "commit", "-qm", "a"], ["tag", "v2.0.1"]):
        subprocess.run(["git", *a], cwd=root, check=True, capture_output=True)
    assert _box(root).run("addin_version", {"version": "major", "changes": {"breaking": ["Gone."]}}).ok
    assert _text(root, "CHANGELOG.md") == "# Changes\n\n## [Unreleased]\n\n## [3.0.0] – not released yet\n\n### Changed (breaking)\n- Gone.\n"


def test_without_changelog_the_version_is_still_set(tmp_path):
    root = _projekt(tmp_path / "p", None)
    r = _box(root).run("addin_version", {"version": "minor", "changes": {"added": ["A."]}})
    assert r.ok and "CHANGELOG.md is missing" in r.text and "2.1.0.0" in _text(root, "Demo/Demo.csproj")


def test_by_hand_is_sent_to_the_tool_once_and_mismatch_is_reported(tmp_path):
    root = _projekt(tmp_path / "p")
    tb = _box(root)
    tb.run("read_file", {"path": "Demo.Core/Demo.Core.csproj"})
    hand = {"path": "Demo.Core/Demo.Core.csproj", "old_text": "2.0.1", "new_text": "2.0.2"}
    r = tb.run("edit_file", hand)
    assert not r.ok and "addin_version" in r.text
    assert tb.run("edit_file", hand).ok
    alt, neu = CORE.format("2.0.1"), CORE.format("2.0.2")
    funde = [i for _, f in plugins.pruefen(root, {"Demo.Core/Demo.Core.csproj": (alt, neu)}) for i in f]
    assert {i.path for i in funde} == {"Demo/Demo.csproj", "Demo/Properties/AssemblyInfo.cs"} and all("2.0.2 elsewhere" in i.msg for i in funde)


def test_long_entries_are_wrapped_like_the_rest():
    t = fassung.eintragen(LISTE, None, {"added": ["wort " * 40]}, "2.0.1")
    assert max(map(len, t.splitlines())) <= 118 and "\n  wort" in t
