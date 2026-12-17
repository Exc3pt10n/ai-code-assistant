import pytest


@pytest.fixture(autouse=True)
def _eigener_datenordner(tmp_path, monkeypatch):
    # Jeder Test bekommt einen eigenen Datenordner (Sitzungen, Messwerte …) –
    # nie den echten der Anwendung, und nicht im Projektordner des Tests.
    home = tmp_path.parent / (tmp_path.name + "_kern_home")
    monkeypatch.setenv("KERN_HOME", str(home))
    # Installierte Sprachserver (pyright …) nicht benutzen – Tests sollen überall gleich laufen.
    # Die Tests zu V2 schalten einen eigenen Schein-Server ein.
    monkeypatch.setenv("KERN_LSP", "aus")
