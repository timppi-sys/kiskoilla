"""Radan omat sillat teiden ja vesien yli ratapihojen ulkopuolella.

Sillat kootaan valmiista paloista (paketti harraste-suomi-radat) samaan korkeuteen, jolla junat kulkevat.
Ratapihojen sillat ovat mukana ratapihojen omissa malleissa.
"""
import math

from liikenne import Vaunu
from rata import etaisyys
from seuranta import VALI, Reitti, korkeuspisteet, laske_profiili
from verkko import kaanna, yhdista

PALAT = [(20.0, "Juna silta 20 m"), (10.0, "Juna silta 10 m"), (5.0, "Juna silta 5 m")]
PILARI = "Juna siltapilari"
LYHIN = 4.0         # m: lyhyemmät ovat rumpuja
PILARIVALI = 22.0   # m
VARA = 260.0        # m: korkeus lasketaan sillan molemmin puolin näin pitkältä


def yhdistetyt(rakenteet, vara=3.0):
    """Raiteen sillat [(alku, loppu)], päällekkäiset yhdistettynä."""
    ulos = []
    for a, b in sorted((x, y) for t, x, y in rakenteet if t == "silta"):
        if ulos and a - ulos[-1][1] < vara:
            ulos[-1] = (ulos[-1][0], max(b, ulos[-1][1]))
        else:
            ulos.append((a, b))
    return ulos


def pilarit(a, b):
    """Tukien paikat: maatuet päissä ja pilarit pitkän sillan alla."""
    n = max(1, round((b - a) / PILARIVALI))
    return [a + (b - a) * i / n for i in range(n + 1)]


class Silta:
    """Yhden raiteen silta. Samat kentät kuin seisovalla letkalla, joten NakyvaLetka osaa näyttää sen."""

    def __init__(self, verkko, avain, a, b):
        self.avain, self.a, self.b = (avain, round(a)), a, b
        self.raide = avain
        linja = verkko.linjat[avain]
        taakse = kaanna(verkko.jatka(avain, a, -1, VARA))
        eteen = verkko.jatka(avain, a, 1, b - a + VARA)
        alku = -sum(abs(y - x) for _, x, y in taakse)  # S = 0 sillan alussa
        self.reitti = Reitti(verkko, alku, yhdista(taakse + eteen), [])
        L = b - a
        pituus, malli = next(((p, m) for p, m in PALAT if p <= L), PALAT[-1])
        n = max(1, math.ceil(L / pituus - .05))
        self.osat = [(malli, L * (i + .5) / n, pituus) for i in range(n)] + [(PILARI, s, 4.0) for s in pilarit(0, L)]
        self.vaunut = [Vaunu((m, ""), p, p) for m, _, p in self.osat]
        self.pisteet = [(r, i, self.reitti.kohta(S)) for S, r, i in korkeuspisteet(self.reitti, self.reitti.alku, self.reitti.loppu)]
        self.paikka = linja.kohta((a + b) / 2)
        self.asennot = None

    def laske(self, korkeudet):
        """Laskee palojen asennot. Palauttaa puuttuvat mittauspisteet."""
        puuttuu = [p for p in self.pisteet if korkeudet.hae(p[0], p[1]) is None]
        if len(puuttuu) > .1 * len(self.pisteet):
            return puuttuu
        pr, _ = laske_profiili(self.reitti, self.reitti.alku, self.reitti.loppu, korkeudet.hae, korkeudet.valmis)
        if pr:
            self.asennot = [self.reitti.vaunu(S, p, pr) for _, S, p in self.osat]
            # junat ajavat tästä lähtien täsmälleen sillan kannella
            for i in range(math.ceil(self.a / VALI), int(self.b // VALI) + 1):
                korkeudet.kiskot.setdefault(self.raide, {})[i] = pr.korkeus(i * VALI - self.a)
        return []


class Siltasuunnittelija:
    """Etsii taustasäikeessä koneen lähellä olevat sillat. Pääsäie lukee listaa valmiit."""

    def __init__(self, korkeudet, sade, enintaan):
        self.korkeudet, self.sade, self.enintaan = korkeudet, sade, enintaan
        self.sillat, self.valmiit = {}, []
        self._verkko = self._paikka = None

    def paivita(self, q, verkko):
        if not self.enintaan or (verkko is self._verkko and etaisyys(q, self._paikka) < 700):
            return
        self._verkko, self._paikka = verkko, q
        uudet = {}
        for avain in verkko.linjat:
            if avain[0] not in verkko.kohteet:
                continue
            for a, b in yhdistetyt(verkko.rakenteet(avain)):
                tunnus = avain, round(a)
                if b - a < LYHIN or etaisyys(q, verkko.linjat[avain].kohta((a + b) / 2)) > self.sade + 700:
                    continue
                if tunnus in self.sillat:
                    uudet[tunnus] = self.sillat[tunnus]
                elif not self._ratapihalla(avain, a, b):
                    uudet[tunnus] = Silta(verkko, avain, a, b)
        self.sillat = uudet

    def _ratapihalla(self, avain, a, b):
        """Onko silta jo ratapihan omassa mallissa?"""
        valmiit = self.korkeudet.kiskot.get(avain, {})
        return any(i in valmiit for i in range(int(a // VALI), math.ceil(b / VALI) + 1))

    def laske(self, q):
        """Palauttaa mittaamattomat pisteet [(avain, i, paikka)] lähimmästä sillasta alkaen."""
        valmiit, puuttuu, paloja = [], [], 0
        for s in sorted(self.sillat.values(), key=lambda s: etaisyys(q, s.paikka) - (700 if s in self.valmiit else 0)):
            paloja += len(s.osat)
            if paloja > self.enintaan:
                break
            if s.asennot is None:
                puuttuu += s.laske(self.korkeudet)
            if s.asennot:
                valmiit.append(s)
        self.valmiit = valmiit
        return puuttuu
