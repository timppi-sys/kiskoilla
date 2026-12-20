"""Keksityt säiliöjunat radalle Kerava-Sköldvik, jonka liikenteestä avoimessa datassa näkyy vain pieni osa.

Aikataulu on arvottu eikä perustu oikeisiin kulkuaikoihin. Junia on radalla yksi kerrallaan, vuorotellen kumpaankin suuntaan.
Jos radalla on oikea juna, keksitty juna jää lähtemättä.

Reitti tallennetaan kerran: python keksityt.py
"""
import bisect
import json
import math
import random
from datetime import datetime, timezone
from pathlib import Path

from liikenne import SAILIOVAUNU, SR1, TAVARAVAUNUJA, VETURI
from rata import etaisyys, metreina

REITTI = Path(__file__).parent / "data" / "skoldvik.json"
KERAVA, SKOLDVIK = (60.4043, 25.1060), (60.3060, 25.4818)
NUMERO = 990000        # junanumerot ovat oikeiden numeroiden ulkopuolella
VUOROJA = 5            # junia vuorokaudessa
VUORO = 86400 / VUOROJA  # s
VIIVE = 10800.0        # s: lähtöaika arvotaan vuoron alusta näin pitkältä väliltä
NOPEUS = 60 / 3.6, 75 / 3.6  # m/s
KIIHTYY, JARRUTTAA = .10, .15  # m/s²
SEISOO = 240.0         # s: juna seisoo perillä hetken ennen kuin katoaa
KERAVALLA = 2500.0     # m: pääradan viereinen osuus, jolla oikeat junat eivät estä lähtöä


class Sailiojunat:
    def __init__(self, reitti=None, siirto=0.0):
        self.siirto = siirto  # s: koko aikataulu näin paljon myöhemmäksi, kuvausta varten
        self.p = [tuple(q) for q in (reitti or json.loads(REITTI.read_text(encoding="utf8")))]
        self.s = [0.0]
        for a, b in zip(self.p, self.p[1:]):
            self.s.append(self.s[-1] + etaisyys(a, b))
        self.matka = self.s[-1]
        self.paatos = {}  # vuoro -> lähteekö juna

    def vuoro(self, k):
        """(lähtöaika, nopeus, kohti Sköldvikia)"""
        r = random.Random(f"sailio/{k}")
        return self.siirto + k * VUORO + r.uniform(0, VIIVE), r.uniform(*NOPEUS), k % 2 == 0

    def kesto(self, v):
        return self.matka / v + v / KIIHTYY / 2 + v / JARRUTTAA / 2

    def liike(self, t, v):
        """Matka ja nopeus t sekuntia lähdöstä."""
        loppu = self.kesto(v)
        if t <= 0:
            return 0.0, 0.0
        if t >= loppu:
            return self.matka, 0.0
        if t < v / KIIHTYY:
            return KIIHTYY * t * t / 2, KIIHTYY * t
        if t > loppu - v / JARRUTTAA:
            j = loppu - t
            return self.matka - JARRUTTAA * j * j / 2, JARRUTTAA * j
        return v * v / KIIHTYY / 2 + v * (t - v / KIIHTYY), v

    def kohta(self, m):
        i = min(max(bisect.bisect_right(self.s, m) - 1, 0), len(self.p) - 2)
        u = (m - self.s[i]) / ((self.s[i + 1] - self.s[i]) or 1)
        return tuple(a + (b - a) * u for a, b in zip(self.p[i], self.p[i + 1]))

    def varattu(self, junat):
        """Onko radalla oikea juna?"""
        lat, lon = [q[0] for q in self.p], [q[1] for q in self.p]
        for x in junat:
            lo, la = x["location"]["coordinates"]
            if not (min(lat) - .002 < la < max(lat) + .002 and min(lon) - .004 < lo < max(lon) + .004):
                continue
            ky, kx = metreina(la)
            for i, (a, b) in enumerate(zip(self.p, self.p[1:])):
                if self.s[i + 1] < KERAVALLA:
                    continue
                ax, ay, bx, by = (a[1] - lo) * kx, (a[0] - la) * ky, (b[1] - lo) * kx, (b[0] - la) * ky
                d2 = (bx - ax) ** 2 + (by - ay) ** 2 or 1
                u = min(1, max(0, -(ax * (bx - ax) + ay * (by - ay)) / d2))
                if math.hypot(ax + (bx - ax) * u, ay + (by - ay) * u) < 100:
                    return True
        return False

    def _sijainti(self, k, t):
        lahto, v, ulos = self.vuoro(k)
        m, nopeus = self.liike(t - lahto, v)
        la, lo = self.kohta(m if ulos else self.matka - m)
        hetki = datetime.fromtimestamp(t, timezone.utc)
        return {"trainNumber": NUMERO + k % 10000, "departureDate": datetime.fromtimestamp(lahto, timezone.utc).strftime("%Y-%m-%d"),
                "timestamp": hetki.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                "location": {"type": "Point", "coordinates": [lo, la]}, "speed": nopeus * 3.6, "vuoro": k}

    def sijainnit(self, nyt, junat=()):
        """Nyt liikkeellä oleva keksitty juna samassa muodossa kuin rajapinnan sijainnit."""
        k = int((nyt - self.siirto) // VUORO)
        for k in (k, k - 1):
            lahto, v, _ = self.vuoro(k)
            if lahto <= nyt < lahto + self.kesto(v) + SEISOO:
                if k not in self.paatos:
                    self.paatos = {k: not self.varattu(junat)}
                return [self._sijainti(k, nyt)] if self.paatos[k] else []
        return []

    def oma(self, nro):
        return NUMERO <= nro < NUMERO + 10000

    def historia(self, nro, nyt):
        """Sijainnit viimeisten minuuttien ajalta, jotta kulkusuunta on heti selvä."""
        for x in self.sijainnit(nyt):
            if x["trainNumber"] == nro:
                lahto = self.vuoro(x["vuoro"])[0]
                return [self._sijainti(x["vuoro"], t) for t in (nyt - 15 * i for i in range(1, 25)) if t >= lahto]
        return []

    def juna(self, nro, paiva=""):
        """Veturi ja pelkkiä säiliövaunuja."""
        r = random.Random(f"sailio/{paiva}/{nro}")
        return r.choice(([SR1], [SR1], [VETURI], [SR1, SR1])) + [SAILIOVAUNU] * r.randint(*TAVARAVAUNUJA)


def tee_reitti():
    from verkko import lataa_verkko, ruudut
    r = set()
    for i in range(21):
        r |= set(ruudut(*(a + (b - a) * i / 20 for a, b in zip(KERAVA, SKOLDVIK)), 4000))
    verkko = lataa_verkko(sorted(r))
    parhaat = []
    for _, a, s in verkko.lahella(KERAVA, 60):
        for suunta in (1, -1):
            for _, b, t in verkko.lahella(SKOLDVIK, 80):
                x = verkko.reitti((a, s, suunta), b, t, 60000)
                if x:
                    parhaat.append((x[0], a, x[1]))
    matka, _, palat = min(parhaat)
    p = []
    for a, s0, s1 in palat:
        linja, d = verkko.linjat[a], 1 if s1 > s0 else -1
        for s in [s0, *(x for x in linja.s[::d] if min(s0, s1) < x < max(s0, s1)), s1]:
            q = linja.kohta(s)
            if not p or etaisyys(p[-1], q) > .05:
                p.append(q)
    REITTI.write_text(json.dumps([[round(a, 8), round(b, 8)] for a, b in p]), encoding="utf8")
    print(f"Reitti {matka / 1000:.1f} km, {len(p)} pistettä")


if __name__ == "__main__":
    tee_reitti()
