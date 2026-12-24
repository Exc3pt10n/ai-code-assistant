import os

import pytest


def pytest_collection_modifyitems(config, items):
    """CI: Tests auf mehrere Rechner verteilen. KERN_TEIL=2/4 führt jeden vierten Test aus, ab dem zweiten.
    Alle Teile zusammen ergeben genau die ganze Testreihe; ohne die Variable laufen alle Tests."""
    teil = os.environ.get("KERN_TEIL")
    if not teil:
        return
    k, n = (int(x) for x in teil.split("/"))
    if not 1 <= k <= n:
        raise pytest.UsageError(f"KERN_TEIL={teil}: erwartet wird z. B. 2/4")
    total, mine = len(items), items[k - 1::n]
    config.hook.pytest_deselected(items=[i for j, i in enumerate(items) if j % n != k - 1])
    items[:] = mine
    print(f"\nKERN_TEIL {teil}: {len(mine)} von {total} Tests")


@pytest.fixture(autouse=True)
def _eigener_datenordner(tmp_path, monkeypatch):
    # Jeder Test bekommt einen eigenen Datenordner (Sitzungen, Messwerte …) –
    # nie den echten der Anwendung, und nicht im Projektordner des Tests.
    home = tmp_path.parent / (tmp_path.name + "_kern_home")
    monkeypatch.setenv("KERN_HOME", str(home))
    # Installierte Sprachserver (pyright …) nicht benutzen – Tests sollen überall gleich laufen.
    # Die Tests zu V2 schalten einen eigenen Schein-Server ein.
    monkeypatch.setenv("KERN_LSP", "aus")
    # Die Tests vergleichen deutsche Meldungen, auch auf einem englischen Rechner. test_sprache.py stellt um.
    monkeypatch.setenv("KERN_SPRACHE", os.environ.get("TESTSPRACHE", "de"))
