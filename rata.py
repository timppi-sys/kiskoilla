"""Ratalinjan haku Vaylan infra-rajapinnasta ja pisteytys tasavalein."""
import gzip
import json
import math
import time
import urllib.request
from pathlib import Path

DATA = Path(__file__).parent / "data"
API = "https://rata.digitraffic.fi/infra-api/latest"
BBOX = "60.40,22.00,60.65,22.60"  # lat,lon,lat,lon: Turun seutu
MAX_IKA = 14 * 86400

# Mitattavat osuudet: nimi -> raiteen tunniste
OSUUDET = {
    "maaria": ("Maaria - Turku", "1.2.246.586.1.44.141240"),
    "kupittaa": ("Kupittaa - Turku", "1.2.246.586.1.44.215923"),
    "raisio": ("Turku - Raisio", "1.2.246.586.1.44.217790"),
    "piikkio": ("Piikkiö - Turku", "1.2.246.586.1.44.215907"),
}


def hae(nimi):
    """Palauttaa infra-rajapinnan kohteet; tulos sailyy levylla kaksi viikkoa."""
    DATA.mkdir(exist_ok=True)
    tied = DATA / f"{nimi}.geojson"
    if not tied.exists() or time.time() - tied.stat().st_mtime > MAX_IKA:
        url = f"{API}/{nimi}.geojson?srsName=epsg:4326&bbox={BBOX}"
        pyynto = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
        with urllib.request.urlopen(pyynto, timeout=60) as v:
            raaka = v.read()
            if v.headers.get("Content-Encoding") == "gzip":
                raaka = gzip.decompress(raaka)
        kohteet = json.loads(raaka)["features"]
        if nimi != "tunnelit" and not kohteet:
            raise RuntimeError(f"Rajapinta ei palauttanut kohteita: {nimi}")
        tied.write_bytes(raaka)
    return json.loads(tied.read_text(encoding="utf8"))["features"]


def viivat(kohde):
    g = kohde.get("geometry")
    if not g:
        return []
    if g["type"] == "MultiLineString":
        return g["coordinates"]
    if g["type"] == "LineString":
        return [g["coordinates"]]
    return []


def metreina(lat0):
    """Asteiden pituus metreina WGS84-ellipsoidilla leveysasteella lat0."""
    f = math.radians(lat0)
    return (111132.954 - 559.822 * math.cos(2 * f) + 1.175 * math.cos(4 * f),
            111412.84 * math.cos(f) - 93.5 * math.cos(3 * f))


def etaisyys(a, b):
    ky, kx = metreina((a[0] + b[0]) / 2)
    return math.hypot((a[0] - b[0]) * ky, (a[1] - b[1]) * kx)


class Linja:
    """Murtoviiva, jolla liikutaan etaisyyden (m) mukaan."""

    def __init__(self, pisteet):
        self.p = [pisteet[0]]
        self.s = [0.0]
        for q in pisteet[1:]:
            d = etaisyys(self.p[-1], q)
            if d > 0.001:
                self.p.append(q)
                self.s.append(self.s[-1] + d)
        self.pituus = self.s[-1]

    def kohta(self, s):
        s = min(max(s, 0.0), self.pituus)
        lo, hi = 0, len(self.s) - 1
        while hi - lo > 1:
            m = (lo + hi) // 2
            if self.s[m] <= s:
                lo = m
            else:
                hi = m
        u = (s - self.s[lo]) / (self.s[hi] - self.s[lo])
        a, b = self.p[lo], self.p[hi]
        return a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1])

    def projisoi(self, q):
        """Lahin kohta viivalla: (etaisyys alusta, sivuetaisyys)."""
        ky, kx = metreina(q[0])
        paras = (0.0, 1e12)
        for i in range(1, len(self.p)):
            ax, ay = (self.p[i-1][1] - q[1]) * kx, (self.p[i-1][0] - q[0]) * ky
            bx, by = (self.p[i][1] - q[1]) * kx, (self.p[i][0] - q[0]) * ky
            dx, dy = bx - ax, by - ay
            u = max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
            d = math.hypot(ax + u * dx, ay + u * dy)
            if d < paras[1]:
                paras = (self.s[i-1] + u * (self.s[i] - self.s[i-1]), d)
        return paras


def rakenna(avain, vali):
    """Osuuden mittauspisteet ja rakenteet (sillat, tunnelit, ylikulut)."""
    nimi, oid = OSUUDET[avain]
    raide = next((r for r in hae("raiteet") if r["properties"]["tunniste"] == oid), None)
    if raide is None:
        raise RuntimeError(f"Raidetta {oid} ({nimi}) ei löytynyt rajapinnasta")
    osat = viivat(raide)
    if len(osat) != 1:
        raise RuntimeError(f"{nimi}: geometria on {len(osat)} osassa, odotettiin yhtä")
    linja = Linja([tuple(c[:2]) for c in osat[0]])

    rakenteet = []

    def lisaa(kohde, tyyppi):
        ss = []
        for v in viivat(kohde):
            for c in v:
                s, d = linja.projisoi(c[:2])
                if d < 6:
                    ss.append(s)
        if len(ss) >= 2 and max(ss) - min(ss) > 0.5:
            rakenteet.append({"tyyppi": tyyppi, "nimi": kohde["properties"].get("nimi") or tyyppi,
                              "alku": round(min(ss), 1), "loppu": round(max(ss), 1)})

    for silta in hae("sillat"):
        p = silta["properties"]
        if oid in (p.get("ylittavatRaiteet") or []):
            lisaa(silta, "silta")
        elif oid in (p.get("alittavatRaiteet") or []):
            lisaa(silta, "ylikulku")
    for tunneli in hae("tunnelit"):
        lisaa(tunneli, "tunneli")
    rakenteet.sort(key=lambda r: r["alku"])

    n = max(1, round(linja.pituus / vali))
    pisteet = []
    for i in range(n + 1):
        s = linja.pituus * i / n
        lat, lon = linja.kohta(s)
        pisteet.append({"s": round(s, 2), "lat": lat, "lon": lon})
    return {"avain": avain, "nimi": nimi, "pituus": linja.pituus, "linja": linja,
            "pisteet": pisteet, "rakenteet": rakenteet}
