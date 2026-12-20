"""Raiteiden yhteinen korkeuslinjaus mitatusta maanpinnasta.

Simun maasto seuraa siltoja, asemakansia ja taloja. Siksi korkeutta ei oteta maasta suoraan, vaan kaikille alueen raiteille
haetaan yhtä aikaa tasaiset profiilit: vaihteissa raiteet ovat samassa tasossa, vierekkäiset raiteet pysyvät yhdessä,
kaltevuus on rajattu ja eri tasoissa risteävien raiteiden väliin jää junan mentävä tila.
"""
import bisect
import hashlib
import json
import math
import subprocess
from pathlib import Path

import asetukset
from rata import metreina
from tasoitus import rakenteella

KANSIO = Path(__file__).parent
VALIMUISTI = KANSIO / "data" / "linjaus"
BLENDER = asetukset.blender()  # numpy tulee Blenderin mukana
VALI = 20.0
AALTO = 520.0       # m: tätä lyhyemmät aallot vaimenevat
KALTEVUUS = .0125
ALIKULKU = 6.6      # m: kiskosta ylemmän radan kiskoon
IRTI = 1.5          # m: näin kaukana avoimen korkeusmallin maasta profiilia aletaan vetää takaisin
RISTEYS = 15.0      # astetta: loivemmat leikkaukset ovat vaihteita


class Linjaus:
    """Kutsu (avain, s) palauttaa radan alustan korkeuden, tai None alueen ulkopuolella."""

    def __init__(self, verkko, korkeudet, q, sade, kaltevuus=KALTEVUUS, valitut=None, kiinni=None):
        """valitut: lasketaan vain nämä raiteet. kiinni: {(avain, i): h} jo päätettyjä korkeuksia."""
        self.kaltevuus, self.kiinni, self.avoin = kaltevuus, kiinni or {}, valitut is not None
        self.verkko, self.q = verkko, q
        self.ky, self.kx = metreina(q[0])
        self.sade = sade + 400  # reunalla profiili tarvitsee jatkoa
        self.solmut, self.paikat, self.h0 = {}, {}, []  # paikat: avain -> ([s], [muuttuja])
        self.maa = {}  # avain -> {i: mitattu maa}
        for avain, linja in sorted(verkko.linjat.items()):
            if avain in valitut if valitut is not None else \
                    any(self._etaisyys(linja.kohta(min(s, linja.pituus))) < self.sade for s in range(0, int(linja.pituus) + 100, 100)):
                self._raide(avain, linja, korkeudet)
        self.yht = {}
        for avain in self.paikat:
            self._maa(avain)
        self._sileys()
        self._naapurit()
        self._risteykset()
        self.h = self._ratkaise()

    def _etaisyys(self, p):
        return math.hypot((p[0] - self.q[0]) * self.ky, (p[1] - self.q[1]) * self.kx)

    def _raide(self, avain, linja, korkeudet):
        jako = dict(zip(self.verkko.jaot[avain], self.verkko.jakosolmut[avain]))
        ss = sorted(jako)
        for i in range(int(linja.pituus // VALI) + 1):
            if all(abs(i * VALI - s) > 4 for s in jako):
                ss.append(i * VALI)
        ss.sort()
        self.maa[avain] = {i: h for i in range(int(linja.pituus // VALI) + 1) if (h := self.kiinni.get((avain, i), None) or korkeudet.hae(avain, i)) is not None}
        mm = []
        for s in ss:
            n = jako.get(s)
            if n is not None and n in self.solmut:
                mm.append(self.solmut[n])
                continue
            m = len(self.h0)
            self.h0.append(None)
            if n is not None:
                self.solmut[n] = m
            mm.append(m)
        self.paikat[avain] = ss, mm
        for s, m in zip(ss, mm):
            if self.h0[m] is None and self.maa[avain]:
                self.h0[m] = self.maa[avain][min(self.maa[avain], key=lambda i: abs(i * VALI - s))]

    def _lisaa(self, laji, raja, puoli, termit, b, w):
        y = self.yht.setdefault(laji, {"i": [], "c": [], "b": [], "w": [], "raja": raja, "puoli": puoli})
        y["i"].append([t[0] for t in termit])
        y["c"].append([t[1] for t in termit])
        y["b"].append(b)
        y["w"].append(w)

    def _termit(self, avain, s):
        """Korkeus kohdassa s kahden muuttujan summana: [(muuttuja, kerroin)] * 2."""
        ss, mm = self.paikat[avain]
        i = min(max(bisect.bisect_right(ss, s) - 1, 0), len(ss) - 2)
        u = min(1.0, max(0.0, (s - ss[i]) / (ss[i + 1] - ss[i])))
        return [(mm[i], 1 - u), (mm[i + 1], u)]

    def _maa(self, avain):
        rak = [{"tyyppi": t, "alku": a, "loppu": b} for t, a, b in self.verkko.rakenteet(avain)]
        for i, h in self.maa[avain].items():
            if (avain, i) in self.kiinni:
                self._lisaa("kiinni", 1, "nelio", self._termit(avain, i * VALI), self.kiinni[avain, i], 300.0)
                continue
            if not rakenteella(i * VALI, rak, 40, True):
                termit = self._termit(avain, i * VALI)
                if not self.avoin:
                    self._lisaa("maa", .6, "kaksi", termit, h, 1.0)
                    continue
                # avoimessa korkeusmallissa ei ole taloja eikä siltoja, joten profiili ei saa irrota siitä kauas
                self._lisaa("maa", 1.2, "kaksi", termit, h, 1.0)
                self._lisaa("pohja", 1, "alas", termit, h - IRTI, 3.0)
                self._lisaa("katto", 1, "alas", [(m, -k) for m, k in termit], -h - IRTI, 3.0)

    def _sileys(self):
        lam = 1 / (2 * math.sin(math.pi * VALI / AALTO)) ** 4

        def taite(a, b, c, d1, d2):
            if d1 < .5 or d2 < .5 or len({a, b, c}) < 3:
                return
            d = max((d1 + d2) / 2, 5.0)
            self._lisaa("sileys", 1, "nelio", [(a, VALI / d1), (b, -VALI / d1 - VALI / d2), (c, VALI / d2)], 0.0, lam * VALI / d)
        for avain, (ss, mm) in self.paikat.items():
            for i in range(1, len(ss) - 1):
                taite(*mm[i - 1:i + 2], ss[i] - ss[i - 1], ss[i + 1] - ss[i])
            for i in range(len(ss) - 1):
                d = ss[i + 1] - ss[i]
                for e in (1, -1):  # kaltevuusraja molempiin suuntiin
                    self._lisaa("kaltevuus", 1, "alas", [(mm[i], e * VALI / d), (mm[i + 1], -e * VALI / d)], -self.kaltevuus * VALI, 400.0)
            # raiteen päästä profiili jatkuu suoraan seuraavalle raiteelle
            for d, k in ((1, len(self.verkko.jaot[avain]) - 1), (-1, 0)):
                for _, toinen, j, dd in self.verkko._jatkot(avain, k, d):
                    if toinen == avain or toinen not in self.paikat:
                        continue
                    ts, tm = self.paikat[toinen]
                    n = ts.index(self.verkko.jaot[toinen][j])
                    if 0 <= n + dd < len(ts):
                        oma = (mm[-2], mm[-1], ss[-1] - ss[-2]) if d > 0 else (mm[1], mm[0], ss[1] - ss[0])
                        taite(oma[0], oma[1], tm[n + dd], oma[2], abs(ts[n + dd] - ts[n]))

    def _naapurit(self):
        """Vierekkäiset raiteet ovat samalla penkereellä."""
        for avain, (ss, _) in self.paikat.items():
            linja = self.verkko.linjat[avain]
            for s in ss:
                if s in self.verkko.jaot[avain]:
                    continue
                u = self.verkko.suunta(avain, s, 1)
                for d, b, sb in self.verkko.lahella(linja.kohta(s), 6.5):
                    if b == avain or d < .05 or b not in self.paikat:
                        continue
                    v = self.verkko.suunta(b, sb, 1)
                    if abs(u[0] * v[0] + u[1] * v[1]) > .97:
                        a1, a2 = self._termit(avain, s)
                        b1, b2 = self._termit(b, sb)
                        self._lisaa("naapuri", .5, "kaksi", [a1, a2, (b1[0], -b1[1]), (b2[0], -b2[1])], 0.0, 3.0)

    def _risteykset(self):
        """Eri tasoissa risteävät raiteet. Ylempi on sillalla tai alempi tunnelissa."""
        self.risteykset = []
        for a, (ss, _) in self.paikat.items():
            linja = self.verkko.linjat[a]
            for s in range(2, int(linja.pituus), 4):
                u = self.verkko.suunta(a, s, 1)
                for d, b, sb in self.verkko.lahella(linja.kohta(s), 2.2):
                    if b <= a or b not in self.paikat:
                        continue
                    v = self.verkko.suunta(b, sb, 1)
                    if abs(u[0] * v[0] + u[1] * v[1]) > math.cos(math.radians(RISTEYS)) or \
                            min(sb, self.verkko.linjat[b].pituus - sb, s, linja.pituus - s) < 25 or \
                            any(x[0] == a and x[2] == b and abs(x[1] - s) < 60 for x in self.risteykset):
                        continue
                    ta, tb = self._taso(a, s), self._taso(b, sb)
                    if ta != tb:
                        self.risteykset.append((a, s, b, sb, 1 if ta > tb else -1))
        for a, s, b, sb, e in self.risteykset:
            (a1, a2), (b1, b2) = self._termit(a, s), self._termit(b, sb)
            self._lisaa("risteys", 1, "alas", [(a1[0], e * a1[1]), (a2[0], e * a2[1]), (b1[0], -e * b1[1]), (b2[0], -e * b2[1])],
                        ALIKULKU, 200.0)

    def _taso(self, avain, s):
        tyypit = {t for t, x, y in self.verkko.rakenteet(avain) if x - 15 <= s <= y + 15}
        return 1 if "silta" in tyypit else -1 if tyypit & {"tunneli", "kate", "ylikulku"} else 0

    def _ratkaise(self):
        tunnetut = [h for h in self.h0 if h is not None]
        if not tunnetut:
            return None
        taso = sorted(tunnetut)[len(tunnetut) // 2]
        syote = json.dumps({"n": len(self.h0), "h0": [taso if h is None else h for h in self.h0], "yhtalot": self.yht})
        ratkaisin = KANSIO / "mallit" / "ratkaise.py"
        VALIMUISTI.mkdir(parents=True, exist_ok=True)
        tied = VALIMUISTI / (hashlib.sha1(syote.encode() + ratkaisin.read_bytes()).hexdigest()[:16] + ".json")
        tulos = Path(str(tied) + ".tulos")
        if not tulos.exists():
            tied.write_text(syote, encoding="utf8")
            t = subprocess.run([BLENDER, "-b", "--factory-startup", "--python", str(ratkaisin), "--", str(tied)],
                               capture_output=True, text=True, encoding="utf8", errors="replace")
            tied.unlink()
            if "RATKAISTU" not in t.stdout:
                raise OSError("Korkeuslinjausta ei saatu laskettua:\n" + t.stdout[-800:] + t.stderr[-800:])
            self.loki = next(r for r in t.stdout.splitlines() if "RATKAISTU" in r)
        return json.loads(tulos.read_text(encoding="utf8"))

    def __call__(self, avain, s):
        if not self.h or avain not in self.paikat:
            return None
        return sum(self.h[m] * k for m, k in self._termit(avain, s))
