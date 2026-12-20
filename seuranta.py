"""Yhden junan sijainnit raideverkolla ja siitä laskettu ajettava reitti.

Etäisyys S kasvaa junan kulkusuuntaan. S on junan keulan paikka.
"""
import bisect
import itertools
import math
from collections import namedtuple

from rata import etaisyys, metreina
from tasoitus import rakenteella, tasoita
from verkko import kaanna, yhdista

OSUMA = 12.0      # m: sijainti voi olla näin kaukana raiteesta
ARVAUKSIA = 6
HANTA = 2500.0    # m: kuljettua reittiä säilytetään näin paljon
VALI = 20.0       # m: korkeuspisteiden väli
TASOITUSVARA = 500.0  # m: profiilia lasketaan junan molemmin puolin näin pitkälle
TUNNELISSA_ALAS = 30.0
ENNUSTE = 30.0    # s: näin pitkään juna jatkaa, jos sijainteja ei tule

POLVET = itertools.count()
Piste = namedtuple("Piste", "t s v")


class Arvaus:
    """Yksi mahdollinen kuljettu reitti."""
    __slots__ = ("hinta", "alku", "s", "palat", "pisteet", "paikka")

    def __init__(self, hinta, alku, s, palat, pisteet, paikka):
        self.hinta, self.alku, self.s = hinta, alku, s
        self.palat, self.pisteet, self.paikka = palat, pisteet, paikka


class Seuranta:
    """Sovittaa sijainnit raiteille. Pitää rinnalla usean vaihtoehdon, kunnes vaihteen suunta selviää."""

    def __init__(self, verkko):
        self.verkko, self.arvaukset, self.ohi, self.polvi = verkko, [], 0, next(POLVET)
        self.t = -1e18
        self.edellinen = None
        self.ohitetut = []  # peräkkäiset sijainnit, joihin mikään reitti ei sopinut
        self.valittu = None  # (raide, suunta): tasatilanteessa pidetään aiempi valinta

    def vaihda_verkko(self, verkko):
        self.verkko = verkko
        if any(p[0] not in verkko.linjat for a in self.arvaukset for p in [*a.palat, a.paikka]):
            self.nollaa()

    def nollaa(self):
        self.arvaukset, self.ohi, self.edellinen, self.ohitetut = [], 0, None, []
        self.t = -1e18
        self.polvi = next(POLVET)  # uusi S:n nollakohta

    def lisaa(self, t, q, v, historia=False):
        """t = aika (s), q = (lat, lon), v = nopeus (m/s). Palauttaa True, jos sijainti kelpasi."""
        if t <= self.t:
            return False
        if self.edellinen and not historia and min(v, self.edellinen[2]) > 4 and t - self.t < 90:
            odotus = v * (t - self.t)
            if odotus > 12 and etaisyys(q, self.edellinen[1]) < .2 * odotus:
                return False  # palvelin toistaa vanhaa paikkaa uudella kellonajalla
        osumat = self.verkko.lahella(q, OSUMA)[:5]
        if not osumat:
            return self._ohi(t, q, v)
        if not self.arvaukset:
            self.arvaukset = [Arvaus(d * d / 2 + (0 if i == 0 else .5), 0.0, 0.0, [], [Piste(t, 0.0, v)], (a, s, suunta))
                              for i, (d, a, s) in enumerate(osumat) for suunta in (1, -1)]
            self.t, self.edellinen = t, (t, q, v)
            return True
        dt, linnun = t - self.t, etaisyys(q, self.edellinen[1])
        odotus = max(linnun, dt * (v + self.edellinen[2]) / 2 if dt < 30 else linnun)
        raja = 1.6 * odotus + 80
        uudet = {}
        for arv in self.arvaukset:
            for d, a, s in osumat:
                hinta, tulos = d * d / 2, None
                oa, os_, od = arv.paikka
                taakse = (os_ - s) * od if a == oa else -1
                if 0 <= taakse <= 40:  # paikannuksen heitto, juna ei peruuta
                    tulos, hinta = (0.0, [], od), hinta + (taakse / 12) ** 2
                    paikka = arv.paikka
                else:
                    tulos = self.verkko.reitti(arv.paikka, a, s, raja)
                    if tulos is None:
                        continue
                    hinta += ((tulos[0] - linnun) / (8 + .05 * linnun)) ** 2
                    paikka = (a, s, tulos[2])
                hinta += .9 * arv.hinta  # vanhat virheet unohtuvat vähitellen
                k = paikka[0], paikka[2]
                if k not in uudet or hinta < uudet[k][0]:
                    uudet[k] = (hinta, arv, tulos, paikka)
        if not uudet or min(u[0] for u in uudet.values()) > 400:
            return self._ohi(t, q, v)
        self.arvaukset = []
        for hinta, arv, (m, palat, _), paikka in sorted(uudet.values(), key=lambda u: u[0])[:ARVAUKSIA]:
            s = arv.s + m
            uusi = Arvaus(hinta, arv.alku, s, yhdista(arv.palat + palat), [*arv.pisteet[-40:], Piste(t, s, v)], paikka)
            while uusi.palat and uusi.s - uusi.alku - abs(uusi.palat[0][2] - uusi.palat[0][1]) > HANTA:
                uusi.alku += abs(uusi.palat[0][2] - uusi.palat[0][1])
                uusi.palat.pop(0)
            self.arvaukset.append(uusi)
        self.t, self.edellinen, self.ohi, self.ohitetut = t, (t, q, v), 0, []
        return True

    def _ohi(self, t, q, v):
        self.ohi += 1
        self.ohitetut.append((t, q, v))
        if self.ohi >= 3:  # väärä raide tai kulkusuunta vaihtui: aloitetaan alusta
            uudet = self.ohitetut[-3:]
            self.nollaa()
            for p in uudet:
                if self.verkko.lahella(p[1], OSUMA):
                    self.lisaa(*p)
        return False

    def reitti(self, pituus):
        """Paras reitti, jatkettuna taakse junan pituudelta ja eteen ennustetta varten."""
        if not self.arvaukset:
            return None
        ehdokkaat = []
        pohja = min(a.hinta for a in self.arvaukset)
        for nro, arv in enumerate(self.arvaukset):
            if arv.hinta > pohja + 3:
                continue
            tarve = pituus + TASOITUSVARA + 40 * arv.pisteet[-1].v - (arv.s - arv.alku)  # näkyvä juna kulkee jäljessä
            hanta = []
            if tarve > 0:
                a, s, d = (arv.palat[0][0], arv.palat[0][1], 1 if arv.palat[0][2] > arv.palat[0][1] else -1) \
                    if arv.palat else arv.paikka
                hanta = kaanna(self.verkko.jatka(a, s, -d, tarve))
            mahtuu = arv.s - arv.alku + sum(abs(p[2] - p[1]) for p in hanta) >= pituus
            # pääteasemalla seisova juna lähtee todennäköisemmin poispäin raiteen päästä
            edessa = sum(abs(p[2] - p[1]) for p in self.verkko.jatka(*arv.paikka, 600))
            sama = self.valittu == (arv.paikka[0], arv.paikka[2])
            ehdokkaat.append((arv.hinta + (0 if mahtuu else 2) + (0 if edessa > 590 else 1) - (2.5 if sama else 0), nro, arv, hanta))
        _, _, arv, hanta = min(ehdokkaat)
        self.valittu = arv.paikka[0], arv.paikka[2]
        eteen = self.verkko.jatka(*arv.paikka, arv.pisteet[-1].v * (ENNUSTE + 60) + TASOITUSVARA)
        alku = arv.alku - sum(abs(p[2] - p[1]) for p in hanta)
        return Reitti(self.verkko, alku, yhdista(hanta + arv.palat + eteen), arv.pisteet, self.polvi)


class Reitti:
    """Valmis, muuttumaton reitti: paikka etäisyyden S mukaan ja keulan liike ajan mukaan."""

    def __init__(self, verkko, alku, palat, pisteet, polvi=0):
        self.alku, self.palat, self.pisteet, self.polvi = alku, palat, pisteet, polvi
        self.S, self.lat, self.lon, self.palojen_alut = [], [], [], []
        s = alku
        for a, s0, s1 in palat:
            linja = verkko.linjat[a]
            lo, hi = min(s0, s1), max(s0, s1)
            i, j = bisect.bisect_right(linja.s, lo + .01), bisect.bisect_left(linja.s, hi - .01)
            kohdat = [(lo, linja.kohta(lo)), *zip(linja.s[i:j], linja.p[i:j]), (hi, linja.kohta(hi))]
            if s1 < s0:
                kohdat.reverse()
            self.palojen_alut.append(s)
            for k, (sk, p) in enumerate(kohdat):
                S = s + abs(sk - s0)
                if self.S and S <= self.S[-1] + 1e-3:
                    continue
                self.S.append(S)
                self.lat.append(p[0])
                self.lon.append(p[1])
            s += abs(s1 - s0)
        self.loppu = self.S[-1] if self.S else alku
        self.tunnelit = []
        self.rakenteet = []
        for (a, s0, s1), S0 in zip(palat, self.palojen_alut):
            for tyyppi, x, y in verkko.rakenteet(a):
                x, y = max(x, min(s0, s1)), min(y, max(s0, s1))
                if y > x:
                    p = sorted((S0 + abs(x - s0), S0 + abs(y - s0)))
                    self.rakenteet.append({"tyyppi": tyyppi, "alku": p[0], "loppu": p[1]})
        self.tunnelit = [(r["alku"], r["loppu"]) for r in self.rakenteet if r["tyyppi"] == "tunneli"]

    def kohta(self, S):
        n = len(self.S)
        i = min(max(bisect.bisect_right(self.S, S) - 1, 0), n - 2)
        u = (S - self.S[i]) / (self.S[i + 1] - self.S[i])  # päiden ulkopuolella jatkuu suoraan
        return (self.lat[i] + u * (self.lat[i + 1] - self.lat[i]),
                self.lon[i] + u * (self.lon[i + 1] - self.lon[i]))

    def raiteella(self, S):
        """Raide ja kohta raiteella."""
        i = max(bisect.bisect_right(self.palojen_alut, S) - 1, 0)
        a, s0, s1 = self.palat[i]
        return a, s0 + (S - self.palojen_alut[i]) * (1 if s1 > s0 else -1)

    def keula(self, t):
        """(S, nopeus) hetkellä t: Hermite-käyrä sijaintien välissä, ennuste niiden jälkeen."""
        p = self.pisteet
        if t <= p[0].t:
            return p[0].s, 0.0
        if t >= p[-1].t:
            dt, v = t - p[-1].t, p[-1].v
            if dt <= ENNUSTE:
                S, vv = p[-1].s + v * dt, v
            else:  # hidastetaan pysähdyksiin 20 sekunnissa
                x = min(dt - ENNUSTE, 20.0)
                S, vv = p[-1].s + v * (ENNUSTE + x - x * x / 40), v * (1 - x / 20)
            return (S, vv) if S < self.loppu else (self.loppu, 0.0)
        i = bisect.bisect_right(p, t, key=lambda q: q.t) - 1
        a, b = p[i], p[i + 1]
        h = b.t - a.t
        k = (b.s - a.s) / h
        va, vb = min(a.v, 3 * k), min(b.v, 3 * k)  # pitää käyrän nousevana
        u = (t - a.t) / h
        S = ((1 + 2 * u) * (1 - u) ** 2 * a.s + u * (1 - u) ** 2 * h * va
             + u * u * (3 - 2 * u) * b.s + u * u * (u - 1) * h * vb)
        v = (6 * u * (u - 1) * (a.s - b.s) / h + (1 - u) * (1 - 3 * u) * va + u * (3 * u - 2) * vb)
        return S, max(v, 0.0)

    def vaunu(self, S, teli, profiili):
        """Vaunun (lat, lon, korkeus, pituuskallistus, suunta), kun sen keskikohta on S."""
        a, b = S - teli / 2, S + teli / 2
        (la, lo), (lb, lob) = self.kohta(a), self.kohta(b)
        ha, hb = profiili.korkeus(a), profiili.korkeus(b)
        ky, kx = metreina(la)
        pohj, ita = (lb - la) * ky, (lob - lo) * kx
        h = (ha + hb) / 2
        for x, y in self.tunnelit:
            if x <= S <= y:
                h -= TUNNELISSA_ALAS
        return ((la + lb) / 2, (lo + lob) / 2, h,
                -math.degrees(math.atan2(hb - ha, math.hypot(pohj, ita))), math.degrees(math.atan2(ita, pohj)) % 360)


class Profiili:
    """Kiskon korkeus reitillä tasavälein."""

    def __init__(self, alku, vali, h):
        self.alku, self.vali, self.h = alku, vali, h

    def korkeus(self, S):
        x = min(max((S - self.alku) / self.vali, 0.0), len(self.h) - 1.000001)
        i = int(x)
        return self.h[i] + (x - i) * (self.h[i + 1] - self.h[i])


def korkeuspisteet(reitti, S0, S1):
    """Raiteiden kiinteät mittauspisteet välillä S0..S1: [(S, avain, i)]."""
    ulos = []
    for (a, s0, s1), P in zip(reitti.palat, reitti.palojen_alut):
        d = 1 if s1 > s0 else -1
        x, y = max(S0, P), min(S1, P + abs(s1 - s0))
        if x >= y:
            continue
        sx, sy = sorted((s0 + d * (x - P), s0 + d * (y - P)))
        ulos += [(P + abs(i * VALI - s0), a, i) for i in range(math.ceil(sx / VALI), math.floor(sy / VALI) + 1)]
    ulos.sort(key=lambda u: u[0])
    return ulos


def rakennettuun(s, z, kiskot):
    """Siirtää profiilin mallinnettujen kiskojen korkeudelle niiden kohdalla ja loivasti molemmin puolin."""
    if not kiskot:
        return z
    ero = [None] * len(s)
    k = 0
    for i, x in enumerate(s):
        while k + 1 < len(kiskot) and kiskot[k + 1][0] < x:
            k += 1
        a, b = kiskot[k], kiskot[min(k + 1, len(kiskot) - 1)]
        if a[0] <= x <= b[0] and b[0] - a[0] <= 2.1 * VALI:
            u = (x - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 0
            ero[i] = a[1] + u * (b[1] - a[1]) - z[i]
        elif min(abs(a[0] - x), abs(b[0] - x)) < 1:
            ero[i] = (a[1] if abs(a[0] - x) < 1 else b[1]) - z[i]
    ulos = list(z)
    for i in range(len(s)):
        if ero[i] is not None:
            ulos[i] += ero[i]
            continue
        paino = summa = suurin = 0.0
        for suunta in (-1, 1):
            for m in range(1, 7):
                j = i + suunta * m
                if 0 <= j < len(s) and ero[j] is not None:
                    w = 1 - m / 7
                    paino, summa, suurin = paino + w, summa + w * ero[j], max(suurin, w)
                    break
        if paino:
            ulos[i] += summa / paino * suurin
    return ulos


def laske_profiili(reitti, S0, S1, maa, valmis=None):
    """maa(avain, i) -> korkeus tai None, valmis(avain, i) -> mallinnetun kiskon korkeus tai None.

    Palauttaa (Profiili tai None, mitattujen osuus)."""
    S0, S1 = max(S0, reitti.alku), min(S1, reitti.loppu)
    n = round((S1 - S0) / VALI)
    if n < 4:
        return None, 0.0
    mitatut = [(S, h) for S, a, i in korkeuspisteet(reitti, S0, S1) if (h := maa(a, i)) is not None]
    if len(mitatut) < 3:
        return None, 0.0
    vali = (S1 - S0) / n
    s = [S0 + i * vali for i in range(n + 1)]
    y, k = [None] * (n + 1), 0
    for i, x in enumerate(s):
        while k + 1 < len(mitatut) and mitatut[k + 1][0] < x:
            k += 1
        a, b = mitatut[k], mitatut[min(k + 1, len(mitatut) - 1)]
        if a[0] <= x <= b[0] and b[0] - a[0] <= 3.1 * VALI:
            u = (x - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 0
            y[i] = a[1] + u * (b[1] - a[1])
        elif min(abs(a[0] - x), abs(b[0] - x)) < VALI:
            y[i] = a[1] if abs(a[0] - x) < abs(b[0] - x) else b[1]
    vapaat = [i for i in range(n + 1) if not rakenteella(s[i], reitti.rakenteet, 40.0, True)]
    osuus = sum(y[i] is not None for i in vapaat) / len(vapaat) if vapaat else 1.0
    rakenteet = reitti.rakenteet
    if sum(y[i] is not None for i in vapaat) < 5:  # pelkkää siltaa tai tunnelia: parempi karkea kuin ei mitään
        rakenteet, osuus = [], sum(v is not None for v in y) / (n + 1)
    try:
        z = tasoita(s, y, rakenteet)
        if valmis:
            z = rakennettuun(s, z, [(S, h) for S, a, i in korkeuspisteet(reitti, S0, S1) if (h := valmis(a, i)) is not None])
        return Profiili(S0, vali, z), osuus
    except ValueError:
        return None, osuus
