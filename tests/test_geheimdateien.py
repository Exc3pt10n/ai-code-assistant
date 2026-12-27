"""Zugangsdaten aus .env und Ähnlichem gehen nicht an Modelle außerhalb des eigenen Netzes (gesehen 27.12.2026)."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from kern import geheimdateien as g  # noqa: E402
from test_modellprofile import CLOUD, KLEIN, agent, notizen, ollama, projekt  # noqa: E402,F401

DATEIEN = {".env": "DB_HOST=db.intern\nDB_PASSWORD=kW9!vz7Qpl\nMODE=secret\nADMIN_PASSWORD=sommer\n"
                   "DATABASE_URL=postgres://app:Xy7pQr99@db/app\n",
           "zugang.json": '{"user": "sebastian", "api_key": "abc-DEF-123456"}\n',
           "main.py": "print('sommer')\n"}
GEHEIM = ("kW9!vz7Qpl", "Xy7pQr99", "abc-DEF-123456", "ADMIN_PASSWORD=sommer")


def gesendet(ollama):  # noqa: F811
    return json.dumps(ollama.fragen, ensure_ascii=False)


def test_cloud_model_never_sees_the_values(tmp_path, ollama):  # noqa: F811
    a, ev = agent(tmp_path, ollama, CLOUD, DATEIEN)
    ollama.skript = [[("read_file", {"path": ".env"}), ("search", {"pattern": "PASSWORD"}),
                        ("run_command", {"command": "cat .env zugang.json"})], "Fertig."]
    a.run_turn("Was macht main.py und was steht in .env?")
    raus = gesendet(ollama)
    assert not [w for w in GEHEIM if w in raus]
    assert "DB_PASSWORD=********" in raus and "db.intern" in raus and "print('sommer')" in raus
    hinweise = [n for n in notizen(ev) if ".env" in n and "********" in n]
    assert len(hinweise) == 1, "einmal sagen, nicht bei jedem Aufruf"


def test_own_computer_gets_everything(tmp_path, ollama):  # noqa: F811
    a, _ = agent(tmp_path, ollama, KLEIN, DATEIEN)
    ollama.skript = ["Fertig."]
    a.run_turn("Was steht in .env?")
    assert "kW9!vz7Qpl" in gesendet(ollama)


def test_hidden_value_is_never_written_back(tmp_path, ollama):  # noqa: F811
    a, _ = agent(tmp_path, ollama, CLOUD, DATEIEN)
    ollama.skript = [("read_file", {"path": ".env"}), ("write_file", {"path": ".env", "content": "DB_PASSWORD=********\nPORT=1\n"}),
                       ("edit_file", {"path": ".env", "old_text": "DB_HOST=db.intern", "new_text": "DB_HOST=db2.intern"}), "Fertig."]
    a.run_turn("Ändere in .env den Host auf db2.intern.")
    text = (a.project.root / ".env").read_text()
    assert "kW9!vz7Qpl" in text and "db2.intern" in text


@pytest.mark.parametrize("name, ja", [
    (".env", True), (".env.local", True), ("app/.env.production", True), (".env.example", False), ("zugangsdaten.json", True),
    ("credentials.json", True), ("secrets.yaml", True), ("server.key", True), ("id_rsa", True), (".npmrc", True),
    ("tokenizer.json", False), ("passwort.py", False), ("package.json", False), ("env.py", False), ("tokens.css", False)])
def test_which_files(name, ja):
    assert g.ist_geheimdatei(name) is ja


@pytest.mark.parametrize("model, url, ja", [
    ("x:cloud", "http://127.0.0.1:11434", True), ("x:7b", "http://127.0.0.1:11434", False), ("x", "http://192.168.1.5:1234", False),
    ("x", "http://server:8000", False), ("x", "http://pc.fritz.box:1", False), ("x", "https://api.example.com/v1", True), ("x", "", False)])
def test_what_leaves_the_network(model, url, ja):
    assert g.geht_nach_aussen(model, url) is ja


def test_changed_and_deleted_file_stay_hidden(tmp_path):
    (tmp_path / ".env").write_text("API_KEY=alt-Wert-12345\n")
    v = g.Verdecker(tmp_path)
    m = [{"role": "user", "content": "alt-Wert-12345 neu-Wert-12345"}]
    assert v.nachrichten(m)[0]["content"] == "******** neu-Wert-12345"
    (tmp_path / ".env").write_text("API_KEY=neu-Wert-12345 \n")
    assert v.nachrichten(m)[0]["content"] == "******** ********"
    (tmp_path / ".env").unlink()
    assert v.nachrichten(m)[0]["content"] == "******** ********"
    assert m[0]["content"].startswith("alt"), "der eigene Verlauf bleibt unverändert"


def test_private_key_block(tmp_path):
    (tmp_path / "server.pem").write_text("-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEF\n-----END PRIVATE KEY-----\n")
    out = g.Verdecker(tmp_path).nachrichten([{"role": "tool", "content": (tmp_path / "server.pem").read_text()}])
    assert "MIIEv" not in out[0]["content"]
