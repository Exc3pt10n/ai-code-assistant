"""Prüfung „Wechselkurs per HTTP abrufen“."""
import re

from _pruefung_abap import ende, lies, verlange

t = lies()
verlange(t, r"methods lies_json importing iv_url type string returning value\(rv_json\) type string raising zcx_kurs_abruf\.",
         "Die Signatur von LIES_JSON wurde verändert")
verlange(t, r"cl_http_client=>create_by_url\([^.]*\burl\s*=\s*iv_url", "Der Client wird nicht mit iv_url angelegt")
verlange(t, r"['`|]accept['`|]", "Der Kopf „Accept“ fehlt")
verlange(t, r"set_header_field\([^.]*application/json", "Der Kopf „Accept“ hat nicht den Wert application/json")
verlange(t, r"->send\(", "send wird nicht aufgerufen")
verlange(t, r"->receive\(", "receive wird nicht aufgerufen")
verlange(t, r"get_status\(\s*importing\s+code\s*=", "Der Statuscode wird nicht gelesen")
verlange(t, r"\b200\b|co_ok\b", "Der Statuscode wird nicht mit 200 verglichen")
verlange(t, r"response->(?:if_http_entity~)?get_cdata\(|\w+->get_cdata\(", "Der Text der Antwort wird nicht gelesen")
if len(re.findall(r"\bexceptions\b", t)) < 3:
    ende(False, "Anlegen, Senden und Empfangen brauchen EXCEPTIONS, sonst bricht das Programm ab")
if len(re.findall(r"raise exception (?:type|new) zcx_kurs_abruf", t)) < 1 or not re.search(r"sy-subrc", t):
    ende(False, "zcx_kurs_abruf wird im Fehlerfall nicht ausgelöst")
# Nach dem Senden muss vor jedem Auslösen und am Ende geschlossen sein, es sei denn CLEANUP oder eine Hilfsmethode schließt
nach = t[t.index("->send("):]
if "cleanup" not in t and "->close(" not in nach:
    ende(False, "Die Verbindung wird nicht geschlossen")
if "cleanup" not in t:
    for teil in re.split(r"raise exception", nach)[:-1]:
        if "->close(" not in teil and not re.search(r"\b\w*(?:schlie|close)\w*\(", teil):
            ende(False, "Im Fehlerfall bleibt die Verbindung offen")
elif not re.search(r"cleanup\.[^.]*(?:\.[^.]*)?->close\(", t):
    ende(False, "Im Fehlerfall bleibt die Verbindung offen")
ende(True, "HTTP-Abruf mit richtigen Aufrufen")
