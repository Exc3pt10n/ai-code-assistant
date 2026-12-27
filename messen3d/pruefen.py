"""Prüft ein STL gegen ein Soll-Teil: geschlossen, ein Körper, überall innerhalb der Toleranz (mm)."""
import itertools

import numpy as np
import trimesh
from manifold3d import Manifold, Mesh

T = 0.3


def quader(x0, x1, y0, y1, z0, z1):
    return Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def zyl(r, z0, z1, x=0.0, y=0.0, n=128):
    return Manifold.cylinder(z1 - z0, r, r, n).translate((x, y, z0))


def platte(t):
    m = quader(-40 - t, 40 + t, -25 - t, 25 + t, -t, 5 + t)
    for x, y in itertools.product((-32, 32), (-17, 17)):
        m -= zyl(2.5 - t, -9, 19, x, y)
    return m


def winkel(t):
    m = quader(-t, 40 + t, -t, 30 + t, -t, 4 + t) + quader(-t, 4 + t, -t, 30 + t, -t, 40 + t)
    m -= zyl(2.5 - t, -9, 9 + t, 26, 15)
    return m - zyl(2.5 - t, -9, 9).rotate((0, 90, 0)).translate((0, 15, 26))


def mutter(t):
    r = (6.5 + t) / np.cos(np.pi / 6)
    return zyl(r, -t, 6.5 + t, n=6) - zyl(4.2 - t, -9, 19)


def gehaeuse(t):
    return quader(-40 - t, 40 + t, -25 - t, 25 + t, -t, 30 + t) - quader(-38 + t, 38 - t, -23 + t, 23 - t, 2 + t, 99)


def deckel(t):
    return quader(-40 - t, 40 + t, -25 - t, 25 + t, -t, 2 + t) + quader(-37.8 - t, 37.8 + t, -22.8 - t, 22.8 + t, -3 - t, 1)


def flansch(t):
    m = zyl(30 + t, -t, 6 + t) + zyl(15 + t, -t, 25 + t)
    m -= zyl(10 - t, -9, 99)
    for i in range(6):
        w = np.pi / 3 * i
        m -= zyl(2.5 - t, -9, 99, 22.5 * np.cos(w), 22.5 * np.sin(w))
    return m


AUFGABEN = {
    "platte": (platte, "Eine Montageplatte, 80 mm lang, 50 mm breit und 5 mm dick, mit vier durchgehenden Löchern von 5 mm Durchmesser. "
                       "Die Mitte jedes Lochs liegt 8 mm von den beiden nächsten Außenkanten entfernt."),
    "winkel": (winkel, "Ein L-förmiger Haltewinkel, 30 mm breit. Beide Schenkel sind 4 mm dick und außen gemessen 40 mm lang. In jedem Schenkel sitzt mittig zur "
                       "Breite ein durchgehendes Loch von 5 mm Durchmesser, dessen Mitte 26 mm von der Außenseite des anderen Schenkels entfernt ist."),
    "mutter": (mutter, "Eine Sechskantmutter ohne Gewinde: Schlüsselweite 13 mm (Abstand gegenüberliegender Flächen), 6,5 mm hoch, mit einer durchgehenden Bohrung "
                       "von 8,4 mm Durchmesser in der Mitte."),
    "gehaeuse": (gehaeuse, "Ein oben offenes Gehäuse ohne Deckel: außen 80 mm lang, 50 mm breit und 30 mm hoch, Wände und Boden 2 mm dick."),
    "deckel": (deckel, "Ein Deckel für ein Gehäuse: eine Platte 80 mm x 50 mm, 2 mm dick, und mittig darunter ein massiver Block von 75,6 mm x 45,6 mm, der 3 mm nach unten "
                       "aus der Platte ragt. Gesamthöhe also 5 mm, alles ein Körper."),
    "flansch": (flansch, "Ein Flansch: eine runde Scheibe mit 60 mm Durchmesser und 6 mm Dicke, darauf mittig ein Rohrstutzen mit 30 mm Außendurchmesser, so dass das Teil insgesamt "
                         "25 mm hoch ist. Durch alles geht mittig eine Bohrung von 20 mm Durchmesser. Dazu sechs durchgehende Löcher von 5 mm Durchmesser in der Scheibe, "
                         "gleichmäßig verteilt auf einem Lochkreis von 45 mm Durchmesser."),
}

DREHUNGEN = [d for p in itertools.permutations(range(3)) for s in itertools.product((1, -1), repeat=3)
             if np.linalg.det(d := np.eye(3)[list(p)] * np.array(s)[:, None]) > 0]


def masse(pfad):
    m = trimesh.load(pfad, force="mesh")
    return {"groesse": [round(float(x), 2) for x in m.extents], "volumen": round(float(abs(m.volume)), 1), "geschlossen": bool(m.is_watertight),
            "koerper": int(m.body_count)}, m


def pruefen(pfad, aufgabe):
    d, m = masse(pfad)
    d["ok"] = False
    if not (m.is_watertight and m.is_winding_consistent and m.volume > 0):
        return d
    klein, gross = AUFGABEN[aufgabe][0](-T), AUFGABEN[aufgabe][0](T)
    soll = AUFGABEN[aufgabe][0](0.0)
    b = np.array(soll.bounding_box()).reshape(2, 3)
    winkel_z = [0, 30] if aufgabe in ("mutter", "flansch") else [0]
    beste = None
    for dr, wz in itertools.product(DREHUNGEN, winkel_z):
        v = (m.vertices - m.bounds.mean(0)) @ dr.T
        a = np.radians(wz)
        v = v @ np.array([[np.cos(a), np.sin(a), 0], [-np.sin(a), np.cos(a), 0], [0, 0, 1]])
        v = v - (v.min(0) + v.max(0)) / 2 + b.mean(0)
        ist = Manifold(Mesh(vert_properties=v.astype(np.float32), tri_verts=m.faces.astype(np.uint32)))
        if ist.is_empty():
            d["hinweis"] = str(ist.status())
            return d
        zuviel, fehlt = (ist - gross).volume(), (klein - ist).volume()
        if beste is None or zuviel + fehlt < beste[0] + beste[1]:
            beste = (zuviel, fehlt)
    d["zuviel_mm3"], d["fehlt_mm3"] = (round(float(x), 2) for x in beste)
    d["ok"] = sum(beste) < 0.5 and d["koerper"] == 1
    return d
