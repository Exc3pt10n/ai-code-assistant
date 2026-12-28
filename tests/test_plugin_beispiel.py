"""Das Beispiel aus docs/PLUGINS.md läuft als Plugin, und die Anleitung nennt alle Anschlüsse."""
import inspect
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import lint, plugins  # noqa: E402
from kern.plugins import schnittstelle  # noqa: E402
from kern.project import Project  # noqa: E402
from kern.tools import Toolbox  # noqa: E402
from test_core import settings  # noqa: E402

DOCS = Path(__file__).resolve().parents[1] / "docs"


@pytest.fixture
def beispiel(monkeypatch):
    monkeypatch.setattr(plugins, "__path__", [*plugins.__path__, str(DOCS / "plugin-beispiel")])
    monkeypatch.setattr(plugins, "ORDNER", (*plugins.ORDNER, "sprachdateien"))
    plugins.alle.cache_clear()
    yield
    plugins.alle.cache_clear()
    sys.modules.pop("kern.plugins.sprachdateien", None)


def test_example_runs_as_plugin(tmp_path, beispiel):
    root = tmp_path / "p"
    (root / "locales").mkdir(parents=True)
    alt, neu = json.dumps({"start": {"titel": "Hallo"}}), json.dumps({"start": {"titel": "Hallo", "text": "Neu"}})
    (root / "locales" / "de.json").write_text(neu, encoding="utf-8")
    (root / "locales" / "en.json").write_text(alt, encoding="utf-8")
    s = settings(tmp_path)
    assert "locales/de.json" in plugins.anweisungen(root, s)
    _, funde = lint.check(root, {"locales/de.json": (alt, neu)})
    assert [(i.path, "start.text" in i.msg) for i in funde] == [("locales/en.json", True)]
    p = Project(str(root))
    p.refresh()
    r = Toolbox(p, s, lambda *a, **k: "ja", lambda: False).run("translation_gaps", {})
    assert r.ok and r.text == "locales/en.json: missing start.text"


@pytest.mark.parametrize("datei", ["PLUGINS.md", "PLUGINS.en.md"])
def test_guide_names_every_part_of_the_interface(datei):
    """Neue Anschlüsse bitte auch in der Anleitung nennen."""
    text = (DOCS / datei).read_text(encoding="utf-8")
    klassen = [k for k in vars(schnittstelle).values() if inspect.isclass(k) and k.__module__ == schnittstelle.__name__]
    namen = {k.__name__ for k in klassen}
    for k in (schnittstelle.Plugin, schnittstelle.App, *(k for k in klassen if k.__name__ in ("Ablauf", "Pruefung", "Werkzeug"))):
        namen |= {n for n in (*vars(k), *getattr(k, "__dataclass_fields__", {})) if not n.startswith("_")}
    assert not sorted(n for n in namen if f"`{n}" not in text and f".{n}" not in text)
