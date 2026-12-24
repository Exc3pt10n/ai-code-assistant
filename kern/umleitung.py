"""Anfragen mit einem Schlüssel: Leitet der Server weiter, geht der Schlüssel nur an denselben Rechner mit.

GitHub leitet umbenannte Repositories innerhalb der eigenen Schnittstelle um – dort wird der Schlüssel gebraucht.
Archive liegen auf anderen Rechnern, dorthin gehört er nicht. Von https auf http folgt die App nie.
"""
from __future__ import annotations

import urllib.error
import urllib.request
from urllib.parse import urlsplit

from . import sprache


def _rechner(url: str) -> tuple:
    u = urlsplit(url)
    return u.scheme, u.hostname, u.port or {"https": 443, "http": 80}.get(u.scheme)


class _GleicherRechner(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(req.full_url).scheme == "https" and urlsplit(newurl).scheme != "https":
            raise urllib.error.URLError(sprache.t("Weiterleitung auf eine unverschlüsselte Adresse abgelehnt"))
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and _rechner(req.full_url) != _rechner(newurl):
            new.remove_header("Authorization")
        return new


def oeffnen(req: urllib.request.Request, timeout: float):
    return urllib.request.build_opener(_GleicherRechner).open(req, timeout=timeout)
