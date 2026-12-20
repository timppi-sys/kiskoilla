r"""Kiskot ja ajolangat ratapihalle kahdessa vaiheessa samalla komennolla.

1. Simu auki: siirtää koneen raiteiden ylle, mittaa maanpinnan ja palauttaa koneen. Mittaa lähimmän ratapihan
   tai valinnalla --kaikki kaikki Suomen isot ratapihat.
2. Simu kiinni: rakentaa mitatuista ratapihoista mallit ja asentaa ne.
Sen jälkeen junat.py näyttää kiskot ja ajolangat aina, kun olet ratapihan lähellä.
"""
import argparse
import bisect
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path

import asetukset
import maasto
from liikenne import Korkeudet
from korkeusmalli import Arvio
from linjaus import Linjaus
from mittaus import Keskeytys, Mittaaja
from rata import API, Linja, etaisyys, metreina, viivat
from seuranta import VALI
from siirto import Siirtaja
from sillat import PALAT, PILARI, pilarit, yhdistetyt
from simconnect import Sim, SimVirhe
from tasoitus import rakenteella
from verkko import lataa_verkko, pyyda, ruudut

KANSIO = Path(__file__).parent
PIHAT = KANSIO / "data" / "ratapihat"
RADAT = KANSIO / "data" / "radat.json"
SUUNNITELTU = KANSIO / "data" / "radat_suunniteltu.json"
RAKENNE = KANSIO / "data" / "rakenne.json"
TARKISTUS = KANSIO / "data" / "maa_tarkistus.json"  # asennetun maanmuokkauksen korkeuksia
BLENDER = asetukset.blender()
PAKETTI = "harraste-suomi-radat"

SIGMA = 20.0         # m: maaston tasoitus
NOSTO = 20.0         # m: näin laajalta rata nousee kohdassa, jossa maa muuten puhkaisisi sepelin
VARA = .2            # m: maa saa olla enintään näin paljon tasoitettua pintaa ylempänä
KISKO = .30          # m maasta junien vertailukorkeuteen; kiskon pinta on tästä .15 m ylempänä kuten junien --nosto
LEIJUNTA = 250.0     # m: kone mittaa vain näin kokoisen ruudun kerrallaan
LEIJUNTAKORKEUS = 60.0  # m: ylempää simu antaa karkeamman maaston
RUUTU = 600.0        # m: yhden mallin koko
TUKIVALI = 60.0      # m: ajolangan tukien väli
PINTA = .45          # m tasoitetusta maasta kiskon pintaan (sama kuin rakenna_radat.py:ssä)
SILTAVARA = 45.0     # m: maanpinta sillan luiskissa ei kelpaa, joten korkeus vedetään suoraan näin kaukaa
NOSTO_LINJA = 45.0   # m: tasaisen linjauksen vastaava nousu on loivempi
NOSTO_ENINT = 1.2    # m: tätä korkeampaa maata (kansi, talo, silta) ei väistetä, vaan rata menee sen ali
LANKA, KANNATIN = 6.1, 7.35  # m kiskon pinnasta


# ------------------------------------------------------------------ ratapihan haku ja mittaus
def keskus(verkko, q, sade=6000):
    """Raiteiden tihein kohta koneen lähellä."""
    ky, kx = metreina(q[0])
    solut = {}
    for linja in verkko.linjat.values():
        for s in range(0, int(linja.pituus) + 1, 40):
            p = linja.kohta(s)
            x, y = (p[1] - q[1]) * kx, (p[0] - q[0]) * ky
            if math.hypot(x, y) < sade:
                c = math.floor(x / 300), math.floor(y / 300)
                solut[c] = solut.get(c, 0) + 1
    if not solut:
        return None

    def tiheys(c):
        return sum(solut.get((c[0] + i, c[1] + j), 0) for i in range(-3, 4) for j in range(-3, 4))
    c = max(solut, key=tiheys)
    alue = [(i, j, solut.get((i, j), 0)) for i in range(c[0] - 3, c[0] + 4) for j in range(c[1] - 3, c[1] + 4)]
    n = sum(a[2] for a in alue)
    return (q[0] + sum((j + .5) * 300 * w for _, j, w in alue) / n / ky, q[1] + sum((i + .5) * 300 * w for i, _, w in alue) / n / kx)


def asema(q):
    d, _ = pyyda("https://rata.digitraffic.fi/api/v1/metadata/stations")
    s = min((s for s in d if s.get("type") == "STATION"), key=lambda s: etaisyys(q, (s["latitude"], s["longitude"])))
    return re.sub(r"\s+asema$", "", s["stationName"])


def mittauspisteet(verkko, q, sade):
    """Joka toinen korkeuspiste vuorotellen: raiteet ovat niin lähekkäin, että maasto tulee silti katettua."""
    ulos = []
    for k, (avain, linja) in enumerate(sorted(verkko.linjat.items())):
        rak = [{"tyyppi": t, "alku": a, "loppu": b} for t, a, b in verkko.rakenteet(avain)]
        for i in range(int(linja.pituus // VALI) + 1):
            p = linja.kohta(i * VALI)
            if (i + k) % 2 == 0 and etaisyys(p, q) < sade + 60 and not rakenteella(i * VALI, rak, 40, True):
                ulos.append((avain, i, p))
    return ulos


def etsi_pihat(vahintaan):
    """Suomen ratapihat suurimmasta alkaen: [(raidekilometrejä 2 km:n ruudussa, (lat, lon))]."""
    d, _ = pyyda(f"{API}/raiteet.geojson?srsName=epsg:4326&propertyName=tunniste,geometria", 180)
    solut = {}
    ky = metreina(64.0)[0]
    for r in d["features"]:
        for v in viivat(r):
            if len(v) < 2:
                continue
            linja = Linja([tuple(c[:2]) for c in v])
            for s in range(0, int(linja.pituus) + 1, 40):
                q = linja.kohta(s)
                c = math.floor(q[0] * ky / 300), math.floor(q[1] * metreina(round(q[0]))[1] / 300)
                solut[c] = solut.get(c, 0) + 1
    tiheys = sorted(((sum(solut.get((c[0] + i, c[1] + j), 0) for i in range(-3, 4) for j in range(-3, 4)) * .04, c)
                     for c in solut), reverse=True)
    ulos = []
    for km, c in tiheys:
        if km < vahintaan:
            break
        if all(math.hypot(c[0] - x[0], c[1] - x[1]) * 300 > 3000 for _, x in ulos):
            ulos.append((km, c))
    pihat = []
    for km, c in ulos:
        lat = (c[0] + .5) * 300 / ky
        pihat.append((km, (lat, (c[1] + .5) * 300 / metreina(round(lat))[1])))
    return pihat


def sopiva_sade(verkko, q, enintaan):
    """Säde, jonka sisään mahtuu valtaosa ratapihan rinnakkaisista raiteista."""
    d = []
    for linja in verkko.linjat.values():
        for s in range(0, int(linja.pituus) + 1, 40):
            p = linja.kohta(s)
            if etaisyys(p, q) < enintaan and len(verkko.lahella(p, 25)) >= 4:
                d.append(etaisyys(p, q))
    d.sort()
    return min(enintaan, max(600.0, round(d[int(.93 * len(d))] + 150, -1))) if d else 600.0


def ruuduittain(pisteet, q):
    """Jakaa pisteet leijuntapaikkoihin. Palauttaa [(paikka, pisteet)] lyhyttä reittiä pitkin."""
    ky, kx = metreina(q[0])
    solut = {}
    for p in pisteet:
        solut.setdefault((math.floor((p[2][0] - q[0]) * ky / LEIJUNTA), math.floor((p[2][1] - q[1]) * kx / LEIJUNTA)), []).append(p)
    jaljella = [((sum(p[2][0] for p in o) / len(o), sum(p[2][1] for p in o) / len(o)), o) for o in solut.values()]
    ulos, nyt = [], q
    while jaljella:
        seuraava = min(jaljella, key=lambda x: etaisyys(nyt, x[0]))
        jaljella.remove(seuraava)
        ulos.append(seuraava)
        nyt = seuraava[0]
    return ulos


def tolpat(p):
    """Portaalin tai yksittäispylvään tolppien paikat."""
    return [(p["x"] + math.cos(p["kulma"]) * r, p["y"] - math.sin(p["kulma"]) * r) for r in (p["r0"], p["r1"]) if r is not None]


def harvenna(portaalit, raja=5.0):
    """Jättää pois yksittäispylväät, joiden vieressä on jo toinen tolppa. Ajolanka pysyy ennallaan."""
    ulos = [p for p in portaalit if p["r1"] is not None]
    paikat = [q for p in ulos for q in tolpat(p)]
    for p in portaalit:
        if p["r1"] is None:
            (x, y), = tolpat(p)
            if any(abs(x - a) < raja and math.hypot(x - a, y - b) < raja for a, b in paikat):
                continue
            paikat.append((x, y))
            ulos.append(p)
    return ulos


class Kierros:
    """Mittaa ratapihoja siirtämällä konetta raiteiden päällä. Kaukaa mitattu maasto on simussa liian karkea."""

    def __init__(self, sim, korkeudet):
        from junat import PIILOSSA, YLHAALLA, valmistele_anturi
        self.malli, piilossa, nro = valmistele_anturi(sim)
        self.korkeus = -PIILOSSA if piilossa else YLHAALLA
        self.m, self.korkeudet = Mittaaja(sim), korkeudet
        self.m.nro = nro
        self.kone = self.m.paikanna()[:2]
        self.siirtaja = None

    def _lue(self, pisteet):
        tulos = {}
        self.m.mittaa(self.malli, [{"lat": p[2][0], "lon": p[2][1]} for p in pisteet], tulos, rinnan=12, korkeus=self.korkeus)
        return tulos

    def _leiju(self, q, odotus=2.0):
        self.siirtaja.siirra(q, self.m.kayttaja[3], 110)
        self.m.odota(lambda: False, .4)
        self.siirtaja.siirra(q, self.m.kayttaja[3], LEIJUNTAKORKEUS)
        self.m.odota(lambda: False, odotus)

    def _perille(self, q, pisteet):
        """Pitkä siirto: odottaa, kunnes uuden paikan maasto on ladattu."""
        self.siirtaja.siirra(q)
        self.m.odota(lambda: False, 6)
        edellinen = None
        for _ in range(12):
            self._leiju(q, 2.5)
            t = self._lue(pisteet[:8])
            if edellinen and t and all(i in edellinen and abs(t[i][0] - edellinen[i][0]) < .02 for i in t):
                return
            edellinen = t
        print("  Maasto ei vakiintunut, mittaan silti")

    def piha(self, q, enintaan, nimi=None, linja=False):
        nimi = nimi or asema(q)
        verkko = lataa_verkko(ruudut(*q, enintaan + 500))
        sade = enintaan if linja else sopiva_sade(verkko, q, enintaan)
        kaikki = mittauspisteet(verkko, q, sade)
        uudet = [p for p in kaikki if (*p[0], p[1]) not in self.korkeudet.tarkat]
        alku = time.monotonic()
        print(f"{nimi}: säde {sade:.0f} m, {len(kaikki)} pistettä, joista mittaamatta {len(uudet)}")
        if uudet:
            if not self.siirtaja:
                self.siirtaja = Siirtaja(self.m)
            paikat = ruuduittain(uudet, q)
            self._perille(*paikat[0])
            for paikka, pisteet in paikat:
                self._leiju(paikka)
                for i, (h, d) in self._lue(pisteet).items():
                    self.korkeudet.aseta(pisteet[i][0], pisteet[i][1], h, d, tarkka=True)
                self.korkeudet.tallenna()
            paikka, pisteet = paikat[0]  # toistokoe: saadaanko samat korkeudet uudelleen?
            self._leiju(paikka)
            erot = sorted(abs(h - self.korkeudet.hae(pisteet[i][0], pisteet[i][1])) for i, (h, _) in self._lue(pisteet[:24]).items())
            if erot:
                print(f"  {len(paikat)} leijuntapaikkaa, {time.monotonic() - alku:.0f} s, toistokokeen suurin ero {erot[-1]:.2f} m")
        puuttuu = sum((*p[0], p[1]) not in self.korkeudet.tarkat for p in kaikki)
        if puuttuu > .15 * len(kaikki):
            print(f"  {puuttuu} pistettä jäi mittaamatta, ratapihaa ei oteta mukaan. Aja sama komento uudelleen.")
            return False
        PIHAT.mkdir(parents=True, exist_ok=True)
        tieto = {"nimi": nimi, "lat": q[0], "lon": q[1], "sade": sade}
        if linja:
            tieto["maa"] = True
        (PIHAT / f"{tunnus(nimi)}{'_linja' if linja else ''}.json").write_text(json.dumps(tieto, ensure_ascii=False), encoding="utf8")
        return True

    def tarkista(self, enintaan=120):
        """Vertaa simun maata asennettuun maanmuokkaukseen koneen lähellä."""
        tieto = json.loads(TARKISTUS.read_text(encoding="utf8"))
        kohdat = sorted((p for p in tieto["pisteet"]), key=lambda p: etaisyys(self.kone, p[:2]))
        if not kohdat or etaisyys(self.kone, kohdat[0][:2]) > 20000:
            raise Keskeytys("Muokattua rataa ei ole 20 km:n säteellä koneesta")
        pisteet = [(None, i, (p[0], p[1])) for i, p in enumerate(kohdat[:enintaan])]
        self.siirtaja = Siirtaja(self.m)
        paikat = ruuduittain(pisteet, self.kone)
        self._perille(*paikat[0])
        erot, tulos = [], []
        for paikka, osa in paikat:
            self._leiju(paikka)
            for i, (h, _) in self._lue(osa).items():
                k = kohdat[osa[i][1]]
                erot.append(h - k[2])
                tulos.append([*k[:3], h])
        erot.sort()
        if not erot:
            raise Keskeytys("Maan korkeutta ei saatu luettua")
        m = erot[len(erot) // 2]
        print(f"{len(erot)} pistettä: simun maa - suunniteltu maa on keskimäärin {m:+.2f} m, "
              f"vaihtelu {erot[len(erot) // 10]:+.2f} ... {erot[-1 - len(erot) // 10]:+.2f} m")
        (KANSIO / "data" / "maa_tulos.json").write_text(json.dumps(tulos), encoding="utf8")  # [lat, lon, suunniteltu, simu]


def mittaa(sim, korkeudet, arg):
    kierros = Kierros(sim, korkeudet)
    if arg.tarkista:
        try:
            kierros.tarkista(arg.tarkista)
        finally:
            if kierros.siirtaja:
                kierros.siirtaja.palauta()
                print("Kone on palautettu lähtöpaikkaan.")
        return
    if arg.linja:
        jono = [(tuple(arg.paikka) if arg.paikka else kierros.kone, arg.nimi)]
    elif arg.kaikki:
        print("Etsin Suomen ratapihat...")
        pihat, nyt = [q for _, q in etsi_pihat(arg.kaikki)], kierros.kone
        jono = []
        while pihat:
            nyt = min(pihat, key=lambda q: etaisyys(nyt, q))
            pihat.remove(nyt)
            jono.append((nyt, None))
    else:
        q = keskus(lataa_verkko(ruudut(*kierros.kone, 6000)), kierros.kone)
        if not q:
            raise Keskeytys("Koneen lähellä (6 km) ei ole ratapihaa")
        jono = [(q, arg.nimi)]
    alku, valmiita = time.monotonic(), 0
    try:
        for n, (q, nimi) in enumerate(jono):
            try:
                valmiita += kierros.piha(q, arg.sade, nimi, arg.linja)
            except OSError as e:
                if len(jono) == 1:
                    raise
                print(f"  Ratatietojen haku ei onnistunut, ohitetaan: {e}")
            if len(jono) > 1 and n + 1 < len(jono):
                print(f"  {n + 1}/{len(jono)} käyty, jäljellä noin {(time.monotonic() - alku) / (n + 1) * (len(jono) - n - 1) / 60:.0f} min")
    except KeyboardInterrupt:
        print("\nKeskeytetään. Mitattu säilyy, ja sama komento jatkaa tästä. Odota, että kone palautetaan...")
    finally:
        korkeudet.tallenna()
        if kierros.siirtaja:
            kierros.siirtaja.palauta()
            print("Kone on palautettu lähtöpaikkaan.")
    print(f"\nMitattu {valmiita} ratapihaa. Sulje simu ja aja ratapiha.bat uudelleen, niin kiskot rakennetaan ja asennetaan.")


def tunnus(nimi):
    return re.sub(r"[^a-z0-9]+", "_", nimi.lower().translate(str.maketrans("äåö", "aao"))).strip("_")


# ------------------------------------------------------------------ korkeuskenttä
class Kentta:
    """Tasoitettu maanpinta mittauspisteistä. Maa on mittauspisteissä enintään VARA pinnan yläpuolella."""

    def __init__(self, pisteet):  # [(x, y, h)]
        self.solut = {}
        for p in pisteet:
            self.solut.setdefault((math.floor(p[0] / 100), math.floor(p[1] / 100)), []).append(p)
        self.nostot = {}
        for x, y, h in pisteet:
            yli = h - VARA - self._tasoitettu(x, y)
            if yli > 0:
                self.nostot.setdefault((math.floor(x / 80), math.floor(y / 80)), []).append((x, y, yli))

    def __call__(self, x, y):
        h = self._tasoitettu(x, y)
        if h is None:
            return None
        ci, cj = math.floor(x / 80), math.floor(y / 80)
        return h + max((yli * math.exp(-((a - x) ** 2 + (b - y) ** 2) / (2 * NOSTO ** 2))
                        for i in (ci - 1, ci, ci + 1) for j in (cj - 1, cj, cj + 1)
                        for a, b, yli in self.nostot.get((i, j), ())), default=0.0)

    def _tasoitettu(self, x, y):
        ci, cj = math.floor(x / 100), math.floor(y / 100)
        for sigma in (SIGMA, 2 * SIGMA):
            w = h = 0.0
            for i in (ci - 1, ci, ci + 1):
                for j in (cj - 1, cj, cj + 1):
                    for a, b, c in self.solut.get((i, j), ()):
                        g = math.exp(-((a - x) ** 2 + (b - y) ** 2) / (2 * sigma * sigma))
                        w, h = w + g, h + g * c
            if w > .05:
                return h / w
        return None


def karsi(pisteet, raja=.03):
    """Douglas-Peucker: [(s, x, y)] -> säilyvien indeksit."""
    pidä, pino = {0, len(pisteet) - 1}, [(0, len(pisteet) - 1)]
    while pino:
        a, b = pino.pop()
        (_, ax, ay), (_, bx, by) = pisteet[a], pisteet[b]
        L = math.hypot(bx - ax, by - ay) or 1
        paras, k = raja, None
        for i in range(a + 1, b):
            d = abs((pisteet[i][1] - ax) * (by - ay) - (pisteet[i][2] - ay) * (bx - ax)) / L
            if d > paras:
                paras, k = d, i
        if k:
            pidä.add(k)
            pino += [(a, k), (k, b)]
    return sorted(pidä)


# ------------------------------------------------------------------ ratapihan geometria
class Piha:
    def __init__(self, verkko, korkeudet, tieto, muut=()):
        """muut: [(lat, lon, säde)] ratapihat, joiden alue on jo mallinnettu."""
        self.muut, self.korkeudet = muut, korkeudet
        self.verkko, self.q, self.sade = verkko, (tieto["lat"], tieto["lon"]), tieto["sade"]
        self.ky, self.kx = metreina(self.q[0])
        if tieto.get("arvio"):  # mittaamaton alue: korkeudet avoimesta korkeusmallista
            korkeudet = self.korkeudet = Arvio(verkko, korkeudet, tieto.get("N") or maasto.geoidi(*self.q))
        pisteet = []
        for avain, i, p in mittauspisteet(verkko, self.q, self.sade):
            h = korkeudet.hae(avain, i)
            if h is not None:
                pisteet.append((*self.xy(p), h))
        self.maa = bool(tieto.get("maa"))  # maa muokataan radan mukaan, joten rata saa kulkea tasaisesti
        self.pisteet = pisteet
        self.kentta = None if self.maa else Kentta(pisteet)
        self.linjaus = Linjaus(verkko, korkeudet, self.q, self.sade, tieto.get("kaltevuus", .0125)) if self.maa else None
        self.nostot = {}
        if self.maa and not maasto.TOIMII:
            self._nosta()
        self.raiteet = {}  # avain -> [(s, x, y, h, suunta)]
        for avain, linja in sorted(verkko.linjat.items()):
            for osa in self._osat(avain, linja):
                self.raiteet[avain] = osa
        self.tuet = self._tue()

    def xy(self, p):
        return (p[1] - self.q[1]) * self.kx, (p[0] - self.q[0]) * self.ky

    def _nosta(self):
        """Kun simun maata ei voi muokata, rata nousee vähän siellä, missä maa muuten peittäisi kiskot."""
        for avain, i, p in mittauspisteet(self.verkko, self.q, self.sade):
            h, taso = self.korkeudet.hae(avain, i), self.linjaus(avain, i * VALI)
            if h is not None and taso is not None and 0 < h - VARA - taso < NOSTO_ENINT:
                x, y = self.xy(p)
                c = math.floor(x / 150), math.floor(y / 150)
                self.nostot.setdefault(c, []).append((x, y, h - VARA - taso))

    def alusta(self, avain, s, x, y):
        """Radan alustan korkeus raiteen kohdassa."""
        if not self.maa:
            return self.kentta(x, y)
        h = self.linjaus(avain, s)
        if h is None or not self.nostot:
            return h
        ci, cj = math.floor(x / 150), math.floor(y / 150)
        return h + max((yli * math.exp(-((a - x) ** 2 + (b - y) ** 2) / (2 * NOSTO_LINJA ** 2))
                        for i in (ci - 1, ci, ci + 1) for j in (cj - 1, cj, cj + 1)
                        for a, b, yli in self.nostot.get((i, j), ())), default=0.0)

    def _osat(self, avain, linja):
        """Raiteen pisin ympyrän sisällä oleva osa murtoviivana, enintään 20 m välein."""
        ss = sorted({*linja.s, *(i * VALI for i in range(int(linja.pituus // VALI) + 1))})
        p = [(s, *self.xy(linja.kohta(s))) for s in ss]
        osat, nyt = [], []
        for x in p:
            p_ = self.q[0] + x[2] / self.ky, self.q[1] + x[1] / self.kx
            if math.hypot(x[1], x[2]) < self.sade and all(etaisyys(p_, m[:2]) >= m[2] for m in self.muut):
                nyt.append(x)
            elif nyt:
                osat.append(nyt)
                nyt = []
        osat = [o for o in osat + [nyt] if len(o) > 1 and o[-1][0] - o[0][0] > 3]
        if not osat:
            return []
        o = max(osat, key=lambda o: o[-1][0] - o[0][0])
        valit, ulos = karsi(o), []
        for a, b in zip(valit, valit[1:]):
            n = max(1, math.ceil((o[b][0] - o[a][0]) / VALI))
            ulos += [tuple(o[a][k] + (o[b][k] - o[a][k]) * j / n for k in range(3)) for j in range(n)]
        ulos.append(o[-1])
        rajat = [s for v in self.sillat(avain) for s in v]
        for s in rajat:  # sillan päihin tulee piste
            if ulos[0][0] < s < ulos[-1][0] and min(abs(s - u[0]) for u in ulos) > .05:
                i = bisect.bisect_right(ulos, s, key=lambda u: u[0])
                a, b = ulos[i - 1], ulos[i]
                t = (s - a[0]) / (b[0] - a[0])
                ulos.insert(i, tuple(a[k] + t * (b[k] - a[k]) for k in range(3)))
        # luiskien kohdalla rata kulkee suoraan sillan yli
        valit = []
        for a, b in () if self.maa else self.sillat(avain):
            a, b = a - SILTAVARA, b + SILTAVARA
            if valit and a < valit[-1][1]:
                valit[-1] = valit[-1][0], b
            else:
                valit.append((a, b))
        suorat = []
        for a, b in valit:
            ha, hb = (self.kentta(*self.xy(linja.kohta(s))) if 0 <= s <= linja.pituus else self._jatko(avain, s) for s in (a, b))
            if ha is not None or hb is not None:
                suorat.append((a, b, hb if ha is None else ha, ha if hb is None else hb))
        valmis = []
        for i, (s, x, y) in enumerate(ulos):
            h = next((ha + (hb - ha) * (s - a) / (b - a) for a, b, ha, hb in suorat if a <= s <= b), None)
            if h is None:
                h = self.alusta(avain, s, x, y)
            a, b = ulos[max(i - 1, 0)], ulos[min(i + 1, len(ulos) - 1)]
            valmis.append(None if h is None else (s, x, y, h, math.atan2(b[1] - a[1], b[2] - a[2])))
        paras, nyt = [], []
        for v in valmis + [None]:  # pisin yhtenäinen osa, jonka korkeus tiedetään
            if v:
                nyt.append(v)
            else:
                paras, nyt = max(paras, nyt, key=len), []
        return [paras] if len(paras) > 1 else []

    def _jatko(self, avain, s):
        """Maanpinta raiteen pään takana: sillan luiska voi jatkua seuraavalle raiteelle."""
        linja = self.verkko.linjat[avain]
        d = 1 if s > linja.pituus else -1
        palat = self.verkko.jatka(avain, linja.pituus - .01 if d > 0 else .01, d, abs(s - linja.pituus) if d > 0 else -s)
        if not palat:
            return None
        a, _, loppu = palat[-1]
        return self.kentta(*self.xy(self.verkko.linjat[a].kohta(loppu)))

    def sillat(self, avain):
        return yhdistetyt(self.verkko.rakenteet(avain))

    def peitetyt(self, avain):
        """Tunnelit, joiden päällä oleva maa jätetään ennalleen: pitkät ja ne, joissa simun maa on selvästi radan yläpuolella."""
        ulos = []
        for tyyppi, a, b in self.verkko.rakenteet(avain):
            if tyyppi == "kate":
                r = self.raiteet[avain]
                yli = sorted(h - self.kohta(avain, i * VALI)[2] for i in range(math.ceil(a / VALI), int(b // VALI) + 1)
                             if r[0][0] <= i * VALI <= r[-1][0] and (h := self.korkeudet.hae(avain, i)) is not None)
                if yli and yli[len(yli) // 2] > 4:
                    ulos.append((a, b))
            elif tyyppi == "tunneli":
                ulos.append((a, b))
        return ulos

    def sillalla(self, avain, s):
        return any(a <= s <= b for a, b in self.sillat(avain))

    def kaide(self, pisteet, puoli):
        """Mahtuuko sillalle kaide? Viereisen raiteen junan pitää mahtua ohi."""
        for _, x, y, _, k in pisteet:
            for r in (2.3, 3.4):
                p = self.q[0] + (y - math.sin(k) * puoli * r) / self.ky, self.q[1] + (x + math.cos(k) * puoli * r) / self.kx
                if any(d < 1.0 for d, _, _ in self.verkko.lahella(p, 1.0)):
                    return False
        return True

    def sahko(self, avain):
        return bool(self.verkko.tiedot.get(avain[0], {}).get("sahkoistetty"))

    def kohta(self, avain, s):
        r = self.raiteet[avain]
        i = min(max(bisect.bisect_right(r, s, key=lambda v: v[0]) - 1, 0), len(r) - 2)
        u = (s - r[i][0]) / (r[i + 1][0] - r[i][0])
        return [r[i][k] + u * (r[i + 1][k] - r[i][k]) for k in (1, 2, 3)] + [r[i][4]]

    def vapaa(self, x, y, vara=2.3):
        """Mahtuuko pylväs kohtaan?"""
        q = (self.q[0] + y / self.ky, self.q[1] + x / self.kx)
        return not self.verkko.lahella(q, vara) and not any(
            (x - t["x"]) ** 2 + (y - t["y"]) ** 2 < 1 for t in self.pylvaat)

    def _tue(self):
        """Portaalit ja yksittäispylväät noin 60 m välein sähköistettyjen raiteiden yli.

        Palauttaa {avain: [s]}; self.portaalit ja self.pylvaat täyttyvät samalla.
        """
        self.portaalit, self.pylvaat = [], []
        tuet = {a: [] for a in self.raiteet if self.sahko(a)}
        for avain in sorted(tuet, key=lambda a: -(self.raiteet[a][-1][0] - self.raiteet[a][0][0])):
            s0, s1 = self.raiteet[avain][0][0], self.raiteet[avain][-1][0]
            if s1 - s0 < 25:
                continue
            s = s0 + 15
            while s < s1 - 5:
                if all(abs(s - t) > TUKIVALI * .65 for t in tuet[avain]):
                    self._tuki(avain, s, tuet)
                s += TUKIVALI / 4 if tuet[avain] and all(abs(s - t) > TUKIVALI * .65 for t in tuet[avain]) else TUKIVALI / 2
        self.portaalit = harvenna(self.portaalit)
        return {a: sorted(t) for a, t in tuet.items()}

    def _tuki(self, avain, s, tuet):
        x, y, h, kulma = self.kohta(avain, s)
        ox, oy = math.cos(kulma), -math.sin(kulma)  # oikealle raiteen suunnasta
        osumat = {}
        for r in [k * 2.0 for k in range(-17, 18)]:
            q = (self.q[0] + (y + oy * r) / self.ky, self.q[1] + (x + ox * r) / self.kx)
            for _, b, sb in self.verkko.lahella(q, 1.6):
                if b in tuet and b in self.raiteet and self.raiteet[b][0][0] <= sb <= self.raiteet[b][-1][0]:
                    xb, yb, _, kb = self.kohta(b, sb)
                    if abs(math.cos(kb - kulma)) > .9:
                        osumat[b] = ((xb - x) * ox + (yb - y) * oy, sb)
        osumat[avain] = (0.0, s)
        rivi = sorted((r, b, sb) for b, (r, sb) in osumat.items())
        i = j = next(k for k, v in enumerate(rivi) if v[1] == avain)
        while i > 0 and rivi[i][0] - rivi[i - 1][0] < 7.5 and -rivi[i - 1][0] < 17:
            i -= 1
        while j + 1 < len(rivi) and rivi[j + 1][0] - rivi[j][0] < 7.5 and rivi[j + 1][0] < 17:
            j += 1
        ryhma = rivi[i:j + 1]

        def pylvas(r, suunta):
            for lisa in (2.9, 3.4, 4.0, 4.7, 5.5, 6.5):
                p = x + ox * (r + suunta * lisa), y + oy * (r + suunta * lisa)
                if self.vapaa(*p):
                    return r + suunta * lisa
            return None
        vasen, oikea = pylvas(ryhma[0][0], -1), pylvas(ryhma[-1][0], 1)
        if len(ryhma) > 1 and vasen is not None and oikea is not None:
            self.portaalit.append({"x": x, "y": y, "h": h, "kulma": kulma, "r0": vasen, "r1": oikea, "raiteet": [r for r, _, _ in ryhma],
                                   "silta": self.sillalla(avain, s)})
            rr = (vasen, oikea)
        else:
            ryhma = [(0.0, avain, s)]
            sivut = [r for r in (pylvas(0, 1), pylvas(0, -1)) if r is not None]
            if not sivut:
                return
            r = min(sivut, key=abs)
            self.portaalit.append({"x": x, "y": y, "h": h, "kulma": kulma, "r0": r, "r1": None, "raiteet": [0.0],
                                   "silta": self.sillalla(avain, s)})
            rr = (r,)
        for r in rr:
            self.pylvaat.append({"x": x + ox * r, "y": y + oy * r})
        for _, b, sb in ryhma:
            if all(abs(sb - t) > 8 for t in tuet[b]):
                tuet[b].append(sb)

    def lanka(self, avain):
        """Ajolanka ja kannatin: [(x, y, h, suunta, kannattimen korkeus)] noin 10 m välein."""
        t = self.tuet.get(avain) or []
        s0, s1 = self.raiteet[avain][0][0], self.raiteet[avain][-1][0]
        if not t:
            return []
        ulos, n = [], max(2, math.ceil((s1 - s0) / 10))
        for s in sorted({s0 + (s1 - s0) * i / n for i in range(n + 1)} | set(t)):
            i = bisect.bisect_right(t, s)
            a, b = t[i - 1] if i else s0 - 30, t[i] if i < len(t) else s1 + 30
            u = (s - a) / (b - a) if b > a else 0
            riippuma = min(.95, (b - a) ** 2 / 3800) * 4 * u * (1 - u)
            ulos.append((*self.kohta(avain, s), KANNATIN - riippuma))
        return ulos

    def mallit(self, etuliite):
        """Jakaa kaiken ruutuihin. Palauttaa Blenderille annettavat mallit."""
        ruudut_, ky, kx = {}, self.ky, self.kx

        def ruutu(x, y):
            c = math.floor(x / RUUTU), math.floor(y / RUUTU)
            if c not in ruudut_:
                cx, cy = (c[0] + .5) * RUUTU, (c[1] + .5) * RUUTU
                ruudut_[c] = {"x": cx, "y": cy, "radat": [], "langat": [], "portaalit": [], "pilarit": []}
            return ruudut_[c]

        def jaa(pisteet, laji, **lisa):
            edellinen = None
            for a, b in zip(pisteet, pisteet[1:]):
                r = ruutu((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                if r is not edellinen:
                    r[laji].append({"p": [a], **lisa})
                    edellinen = r
                r[laji][-1]["p"].append(b)
        for k, (avain, r) in enumerate(self.raiteet.items()):
            osat = []  # penger ja sillat vuorotellen
            for a, b in zip(r, r[1:]):
                silta = self.sillalla(avain, (a[0] + b[0]) / 2)
                if not osat or osat[-1][0] != silta:
                    osat.append((silta, [a]))
                osat[-1][1].append(b)
            for silta, p in osat:
                kaiteet = [self.kaide(p, -1), self.kaide(p, 1)] if silta else None
                jaa([(x, y, h, v, s) for s, x, y, h, v in p], "radat", taso=k % 5, silta=kaiteet)
                for s in pilarit(p[0][0], p[-1][0]) if silta else ():
                    x, y, h, v = self.kohta(avain, s)
                    ruutu(x, y)["pilarit"].append({"x": x, "y": y, "h": h, "kulma": v})
            if self.sahko(avain):
                jaa(self.lanka(avain), "langat")
        for p in self.portaalit:
            ruutu(p["x"], p["y"])["portaalit"].append(p)
        ulos = []
        for n, (c, r) in enumerate(sorted(ruudut_.items())):
            kaikki = [p[2] for o in r["radat"] + r["langat"] for p in o["p"]] + [p["h"] for p in r["portaalit"]]
            r["alt"] = sum(kaikki) / len(kaikki)
            r["nimi"], r["otsikko"] = f"rata_{etuliite}_{n:03d}", f"Rata {etuliite} {n:03d}"
            r["lat"], r["lon"] = self.q[0] + r["y"] / ky, self.q[1] + r["x"] / kx
            ulos.append(r)
        return ulos

    def kiskot(self):
        """Junien vertailukorkeus raiteiden kiinteissä pisteissä: [(raide, osa, i, h)]."""
        ulos = []
        for avain, r in self.raiteet.items():
            for i in range(math.ceil(r[0][0] / VALI), int(r[-1][0] // VALI) + 1):
                ulos.append((*avain, i, round(self.kohta(avain, i * VALI)[2] + KISKO, 3)))
        return ulos


def siltapalat():
    """Irralliset siltapalat muualle kuin ratapihoille. Origo on kiskon pinnassa ja pala osoittaa pohjoiseen."""
    def pala(nimi, otsikko, radat, pilarit_):
        return {"nimi": nimi, "otsikko": otsikko, "x": 0.0, "y": 0.0, "alt": 0.0, "radat": radat, "langat": [],
                "portaalit": [], "pilarit": pilarit_}
    ulos = []
    for L, otsikko in PALAT:
        p = [(0.0, -L / 2, -PINTA, 0.0, 0.0), (0.0, L / 2, -PINTA, 0.0, L)]
        ulos.append(pala(f"silta_{L:.0f}m", otsikko, [{"p": p, "taso": 0, "silta": [True, True]}], []))
    return ulos + [pala("silta_pilari", PILARI, [], [{"x": 0.0, "y": 0.0, "h": -PINTA, "kulma": 0.0}])]


def suunnittele(korkeudet):
    """Laskee kaikkien mitattujen ratapihojen mallit. Palauttaa (mallit, radat.json-sisältö)."""
    mallit, ulos = siltapalat(), {"palat": [], "kiskot": [], "rajat": []}
    tehdyt, maat, tarkistus = [], {}, []
    tiedot = [(t, json.loads(t.read_text(encoding="utf8"))) for t in sorted(PIHAT.glob("*.json"))]
    for tied, tieto in sorted(tiedot, key=lambda x: (-x[1]["sade"], x[0])):
        q = tieto["lat"], tieto["lon"]
        if any(etaisyys(q, m[:2]) + tieto["sade"] <= m[2] for m in tehdyt):
            continue  # kokonaan isomman alueen sisällä
        piha = Piha(lataa_verkko(ruudut(tieto["lat"], tieto["lon"], tieto["sade"] + 500)), korkeudet, tieto, tehdyt)
        tehdyt = tehdyt + [(tieto["lat"], tieto["lon"], tieto["sade"])]
        if piha.maa and maasto.TOIMII:
            maat[tied.stem], t = maasto.kaistaleet(piha)
            tarkistus += t
        omat = piha.mallit(tied.stem)
        mallit += omat
        ulos["palat"] += [{"malli": r["otsikko"], "lat": r["lat"], "lon": r["lon"], "alt": r["alt"]} for r in omat]
        ulos["kiskot"] += piha.kiskot()
        ulos["rajat"] += [[*a, round(r[0][0], 2), round(r[-1][0], 2)] for a, r in piha.raiteet.items()]
        km = sum(r[-1][0] - r[0][0] for r in piha.raiteet.values()) / 1000
        print(f"{tieto['nimi']}: raiteita {km:.0f} km, tukia {len(piha.portaalit)}, malleja {len(omat)}")
    SUUNNITELTU.write_text(json.dumps(ulos), encoding="utf8")  # valtarata.py jatkaa rataa näistä reunoista
    return mallit, ulos, maat, tarkistus


def asenna_maa(maat, tarkistus):
    if not maat:
        return
    print(f"Asennan maanmuokkauksen ({sum(map(len, maat.values()))} kaistaletta)...")
    time.sleep(15)  # edellisen käännöksen simuprosessi sulkeutuu
    if simu_auki() or not maasto.asenna(maasto.tee_lahteet(maat)):
        sys.exit("Maanmuokkausta ei asennettu. Sulje simu ja aja: ratapiha.bat --vain-maa")
    TARKISTUS.write_text(json.dumps({"pisteet": tarkistus}), encoding="utf8")


def rakenna(korkeudet):
    mallit, sisalto, maat, tarkistus = suunnittele(korkeudet)
    RAKENNE.write_text(json.dumps(mallit), encoding="utf8")
    print("Rakennan mallit Blenderillä...")
    t = subprocess.run([BLENDER, "-b", "--factory-startup", "--python", str(KANSIO / "mallit" / "rakenna_radat.py")],
                       capture_output=True, text=True, encoding="utf8", errors="replace")
    if "VALMIS" not in t.stdout:
        sys.exit("Mallien rakentaminen epäonnistui:\n" + t.stdout[-1500:] + t.stderr[-1500:])
    print("Käännän ja asennan (muutama minuutti)...")
    import pihat
    pihat.asenna(sisalto)  # kirjoittaa myös radat.json:n, josta junat.py lukee kiskot
    asenna_maa(maat, tarkistus)
    print("Valmis. Käynnistä simu ja sen jälkeen junat.bat.")


def simu_auki():
    t = subprocess.run(["tasklist", "/FI", "IMAGENAME eq FlightSimulator2024.exe", "/NH"], capture_output=True, text=True, errors="replace")
    return "FlightSimulator2024" in t.stdout


def main():
    for virta in (sys.stdout, sys.stderr):
        virta.reconfigure(encoding="utf8", errors="replace", line_buffering=True)
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--sade", type=float, default=2000, help="ratapihan säde enintään, m (2000)")
    a.add_argument("--nimi", help="ratapihan nimi (oletus: lähin asema)")
    a.add_argument("--kaikki", type=float, nargs="?", const=15.0, metavar="KM",
                   help="mittaa kaikki Suomen ratapihat, joilla on raidetta vähintään KM km (15)")
    a.add_argument("--linja", action="store_true", help="mittaa koneen ympäriltä kaikki radat, ja rakennettaessa maa muokataan niiden mukaan")
    a.add_argument("--paikka", type=float, nargs=2, metavar=("LAT", "LON"), help="valinnan --linja keskipiste koneen paikan sijaan")
    a.add_argument("--vain-maa", action="store_true", help="asenna vain maanmuokkaus, kun kiskot on jo asennettu")
    a.add_argument("--tarkista", type=int, nargs="?", const=120, metavar="N",
                   help="vertaa simun maata asennettuun maanmuokkaukseen N pisteessä (120)")
    arg = a.parse_args()
    if not 300 <= arg.sade <= 4000:
        a.error("--sade on 300-4000")
    korkeudet = Korkeudet(KANSIO / "data" / "korkeudet.sqlite")
    try:
        if simu_auki():
            sim = Sim()
            try:
                mittaa(sim, korkeudet, arg)
            finally:
                time.sleep(.3)
                sim.sulje()
        elif arg.tarkista or arg.linja:
            print("Käynnistä ensin simu ja aloita lento.")
        elif arg.vain_maa:
            asenna_maa(*suunnittele(korkeudet)[2:])
            print("Valmis.")
        elif list(PIHAT.glob("*.json")):
            rakenna(korkeudet)
        else:
            print("Yhtään ratapihaa ei ole vielä mitattu. Käynnistä simu, lennä ratapihan lähelle ja aja tämä uudelleen.")
    except KeyboardInterrupt:
        print("\nKeskeytetty. Mitatut korkeudet säilyvät.")
    except (Keskeytys, SimVirhe, OSError) as e:
        sys.exit(f"Virhe: {e}")
    finally:
        korkeudet.sulje()


if __name__ == "__main__":
    main()
