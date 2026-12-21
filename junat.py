r"""Oikeat junat simuun reaaliajassa: koneesi ympärillä kulkevat junat Digitrafficista.

Junamallit asennetaan ensin komennolla mallit\asenna.bat. Ctrl+C lopettaa ja poistaa junat.
"""
import argparse
import ctypes
import gzip
import json
import math
import random
import sys
import time
from pathlib import Path

from aanet import Aanet
from keksityt import REITTI, Sailiojunat
from liikenne import DM12, DR19, DV12, Korkeudet, Liikenne
from lumitila import Lumitila
from mittaus import LUKEMIA, VAKAA_M, YLHAALLA, Keskeytys, Mittaaja
from pimeys import aurinko, pimeys
from rata import etaisyys, metreina
from seisovat import NakyvaLetka, Suunnittelija
from sillat import Siltasuunnittelija
from simconnect import Sim, SimVirhe
from testijuna import Tahti

KANSIO = Path(__file__).parent
ANTURI = KANSIO / "tulokset" / "anturi.json"
PIILOSSA = 150.0     # m: maan alle piilotettujen objektien syvyys
LAHELLA = 5000.0     # m: tätä lähempänä junat liikkuvat joka ruudulla
MITTAUKSIA = 12      # rinnakkaisia mittauksia
SEISOVIEN_SADE = 8000.0  # m koneesta
RATOJEN_SADE = 9000.0
SILTOJEN_SADE = 5000.0
HYPPY = 1500.0       # m: suurempi virhe korjataan hyppäämällä
SUOMI = (59.3, 70.3, 19.0, 32.0)  # lat, lat, lon, lon: junia haetaan vain, kun kone on täällä
VALTARATA = KANSIO / "data" / "valtarata.json.gz"
VALOT = KANSIO / "mallit" / "valot.json"  # lamppujen paikat malleissa
VALO_ETU, VALO_TAKA = ("Juna valo etu", ""), ("Juna valo taka", "")
LUMI_PERA, LUMI_SIVU = ("Juna lumi perä", ""), ("Juna lumi sivu", "")
VALO_ETU_YO, VALO_TAKA_YO = ("Juna valo etu yö", ""), ("Juna valo taka yö", "")
VALO_VAIHDOT = ("Juna valo etu yö b", "Juna valo etu yö c")  # valinta --valo; c on simussa oikein päin, a valaisee taaksepäin
KAARI = ("Juna valokaari", "")
KAARI_KORKEUS = 6.1      # m kiskosta: ajolanka
KAARI_SADE = 4000.0      # m
KAARI_VALI = 22.0, 7.0   # s: kaaria keskimäärin näin harvoin, toinen arvo talvella (kuuraa langassa)
LUMI_NOPEUS = 70 / 3.6   # m/s: tästä alkaen juna nostattaa lunta
LUMI_TAYSI = 95 / 3.6    # m/s: tästä alkaen pölly on täysi
LUMI_NOUSU, LUMI_LASKU = 5.0, 7.0  # s: pölly kasvaa ja häipyy näin hitaasti
LUMI_SADE = 6000.0       # m
LUMIVAUNUJA = 8          # sivupöllyä enintään näin monen vaunun kohdalla
SEKOITUS = 3.0       # s: uuteen korkeusprofiiliin siirrytään näin hitaasti


class Anturit:
    """Mittaa maanpinnan korkeuksia taustalla muun työn lomassa."""

    def __init__(self, nayttamo, malli, piilossa):
        self.n, self.malli, self.piilossa = nayttamo, malli, piilossa
        self.tyot, self.hylatyt, self.valmiita = {}, {}, 0

    def askel(self, nyt, jono, kayttaja):
        tyossa = {t["kohde"] for t in self.tyot.values()}
        for a, i, lat, lon in jono:
            if len(self.tyot) >= MITTAUKSIA:
                break
            if (a, i) in tyossa or self.n.korkeudet.hae(a, i) is not None or self.hylatyt.get((a, i), 0) >= 3:
                continue
            alt = kayttaja[3] + (-PIILOSSA if self.piilossa else YLHAALLA)
            nro = self.n.luo(self.malli, lat, lon, alt)
            self.tyot[nro] = {"kohde": (a, i), "paikka": (lat, lon), "alku": nyt, "obj": None, "luk": []}
        for nro, t in list(self.tyot.items()):
            if t["obj"] is None:
                t["obj"] = self.n.luodut.pop(nro, None)
                if t["obj"]:
                    t["alku"] = nyt
                    self.n.sim.ota_haltuun(t["obj"])
                    self.n.sim.seuraa(t["obj"])
                elif nro in self.n.epaonnistuneet or nyt - t["alku"] > 8:
                    self._valmis(nro, t, None, kayttaja)
                continue
            for lat, lon, _, maa in self.n.data.pop(t["obj"], ()):
                if nyt - t["alku"] > .25 and maa != 0 and etaisyys((lat, lon), t["paikka"]) < 2:
                    t["luk"] = (t["luk"] + [maa])[-LUKEMIA:]
            luk = t["luk"]
            if len(luk) == LUKEMIA and max(luk) - min(luk) <= VAKAA_M:
                self._valmis(nro, t, luk[-1], kayttaja)
            elif nyt - t["alku"] > 6:
                self._valmis(nro, t, None, kayttaja)

    def _valmis(self, nro, t, maa, kayttaja):
        del self.tyot[nro]
        if t["obj"]:
            self.n.poista(t["obj"])
        else:
            self.n.myohassa.add(nro)
        if maa is None:
            self.hylatyt[t["kohde"]] = self.hylatyt.get(t["kohde"], 0) + 1
        else:
            self.valmiita += 1
            self.n.korkeudet.aseta(*t["kohde"], maa, etaisyys(kayttaja[:2], t["paikka"]))


class NakyvaJuna:
    """Yhden junan objektit ja sulava liike."""

    def __init__(self, nayttamo, tila):
        self.n, self.juna = nayttamo, tila.juna
        self.pituus = sum(v.pituus for v in tila.juna)
        self.keskikohdat, s = [], 0.0
        for v in tila.juna:
            self.keskikohdat.append(s + v.pituus / 2)
            s += v.pituus
        self.objektit = [None] * len(tila.juna)
        self.luonnit = {}
        self.S = self.v = None
        self.profiili = self.vanha = None
        self.vaihto, self.polvi = -1e9, tila.reitti.polvi
        self.tila, self.paikat, self.etaisyys = tila, [], tila.etaisyys
        lat, lon = tila.reitti.kohta(tila.reitti.keula(nayttamo.aika())[0])
        for i, v in enumerate(tila.juna):  # luodaan piilossa, näkyviin vasta oikealle paikalle siirrettynä
            self.luonnit[nayttamo.luo(v.malli, lat, lon, nayttamo.kayttaja[3] - PIILOSSA)] = i
        self.valot, self.valoluonnit = {}, {}  # ajovalot ja takavalot
        self.pimeys = None  # millä pimeydellä valot on luotu
        self.paivita_valot(lat, lon)
        self.lumi, self.lumiluonnit = {}, {}  # lumipölly: vaunun numero tai -1 (junan perä) -> objekti
        self.lumipimeys, self.lumivoima, self.lumi_loppuu = 0, 0.0, False
        self.kaari = self.kaariluonti = None  # ajolangan valokaari
        self.virroittimet = [(i, nayttamo.valopaikat[v.malli[0]][3]) for i, v in enumerate(tila.juna)
                             if len(nayttamo.valopaikat.get(v.malli[0], ())) > 3 and nayttamo.valopaikat[v.malli[0]][3] is not None]
        self.kipina, self.palaa = None, False  # (alkaa, loppuu, vaunu, virroittimen paikka)
        self.diesel = any(v.malli in (DR19.malli, DV12.malli, DM12.malli) for v in tila.juna)

    def viimeistele(self):
        """Ottaa valmistuneet objektit haltuun. Palauttaa True, kun kaikki ovat valmiina."""
        for nro, i in list(self.luonnit.items()):
            obj = self.n.luodut.pop(nro, None)
            if obj:
                self.objektit[i] = obj
                self.n.sim.jaadyta(obj)
                del self.luonnit[nro]
            elif nro in self.n.epaonnistuneet:
                raise Keskeytys(f"Mallia \"{self.juna[i].malli[0]}\" ei voitu luoda. Onko malli asennettu "
                                "(mallit\\asenna.bat) ja simu käynnistetty sen jälkeen uudelleen?")
        for nro, malli in list(self.valoluonnit.items()):
            obj = self.n.luodut.pop(nro, None)
            if obj:
                self.valot[malli] = obj
                self.n.sim.jaadyta(obj)
            if obj or nro in self.n.epaonnistuneet:  # juna kulkee ilman valojakin
                del self.valoluonnit[nro]
        if self.kaariluonti is not None:
            obj = self.n.luodut.pop(self.kaariluonti, None)
            if obj:
                self.kaari, self.kaariluonti = obj, None
                self.n.sim.jaadyta(obj)
            elif self.kaariluonti in self.n.epaonnistuneet:
                self.kaariluonti, self.virroittimet = None, []
        for nro, i in list(self.lumiluonnit.items()):
            obj = self.n.luodut.pop(nro, None)
            if obj:
                self.lumi[i] = obj
                self.n.sim.jaadyta(obj)
                del self.lumiluonnit[nro]
            elif nro in self.n.epaonnistuneet:
                self.n.lumi_puuttuu()
                del self.lumiluonnit[nro]
        return not self.luonnit

    def paivita_valot(self, lat, lon):
        """Pimeällä vaihdetaan valoihin, joissa on hohto ja valokeila."""
        if not self.n.valopaikat or self.pimeys == bool(self.n.pimeys):
            return
        self.pimeys = bool(self.n.pimeys)
        self.poista_valot()
        for malli, yo in ((VALO_ETU, self.n.valo_etu_yo), (VALO_TAKA, VALO_TAKA_YO)):
            nro = self.n.luo(yo if self.pimeys else malli, lat, lon, self.n.kayttaja[3] - PIILOSSA)
            self.valoluonnit[nro] = malli

    def poista_valot(self):
        for obj in self.valot.values():
            self.n.poista(obj, seurattu=False)
        self.n.myohassa.update(self.valoluonnit)
        self.valot, self.valoluonnit = {}, {}

    def paivita_kaari(self):
        """Valokaaren objekti on olemassa vain lähellä kulkevilla sähköjunilla. Kutsutaan noin sekunnin välein."""
        on = self.kaari is not None or self.kaariluonti is not None
        sopii = bool(self.virroittimet and self.paikat and self.etaisyys < KAARI_SADE + (500 if on else 0))
        if sopii and not on:
            self.kaariluonti = self.n.luo(KAARI, *self.paikat[0][:2], self.n.kayttaja[3] - PIILOSSA)
        elif on and not sopii:
            self.poista_kaari()

    def poista_kaari(self):
        if self.kaari is not None:
            self.n.poista(self.kaari, seurattu=False)
        if self.kaariluonti is not None:
            self.n.myohassa.add(self.kaariluonti)
        self.kaari, self.kaariluonti, self.kipina, self.palaa = None, None, None, False

    def _kipinoi(self, aika, asennot):
        """Välähdys kestää sekunnin murto-osan ja lepattaa. asennot: vaunu -> (lat, lon, h, pitch, suunta)."""
        if self.kaari is None or not self.virroittimet:
            return
        if self.kipina is None or aika > self.kipina[1] or self.kipina[0] - aika > 300:
            # nopeammin kulkeva virroitin irtoaa langasta useammin
            alku = aika + random.expovariate(1 / KAARI_VALI[bool(self.n.lunta)]) * min(6.0, 25 / max(self.v, 1.0))
            self.kipina = (alku, alku + random.uniform(.08, .35), *random.choice(self.virroittimet))
        alku, _, i, f = self.kipina
        if self.v > 3 and aika >= alku and random.random() < .7:
            lat, lon, h, pitch, hdg = asennot[i]
            f = -f if self.juna[i].perä_edellä else f
            ky, kx = metreina(lat)
            a = math.radians(hdg)
            self.n.sim.aseta(self.kaari, lat + f * math.cos(a) / ky, lon + f * math.sin(a) / kx,
                             h + self.n.nosto + KAARI_KORKEUS - f * math.tan(math.radians(pitch)), 0.0, 0.0, random.uniform(0, 360))
            self.palaa = True
        elif self.palaa:
            lat, lon, h = asennot[i][:3]
            self.n.sim.aseta(self.kaari, lat, lon, h - PIILOSSA, 0.0, 0.0, 0.0)
            self.palaa = False

    def paivita_lumi(self, lunta):
        """Luo lumipöllyn tai antaa sen häipyä ja poistaa sen vasta sitten. Kutsutaan noin sekunnin välein."""
        nakyy = bool(self.lumi or self.lumiluonnit)
        if not nakyy:
            self.lumipimeys = self.n.pimeys
        sopii = (lunta and self.lumipimeys == self.n.pimeys and self.paikat and self.v > LUMI_NOPEUS * (.8 if nakyy else 1)
                 and self.etaisyys < LUMI_SADE + (800 if nakyy else 0))
        if sopii and not nakyy:
            n = len(self.juna)
            vaunut = {round((k + .5) * n / min(n, LUMIVAUNUJA) - .5) for k in range(min(n, LUMIVAUNUJA))}
            lat, lon, _ = self.paikat[0]
            for i in [-1, *sorted(vaunut)]:
                nro = self.n.luo(lumimalli(i, self.lumipimeys), lat, lon, self.n.kayttaja[3] - PIILOSSA)
                self.lumiluonnit[nro] = i
        self.lumi_loppuu = not sopii
        if nakyy and not sopii and self.lumivoima <= 0:
            self.poista_lumi()

    def _lumivoima(self, dt):
        """Pöllyn voimakkuus 0..1 seuraa nopeutta viiveellä, joten pölly ei ilmesty eikä häviä kerralla."""
        alku = LUMI_NOPEUS * .8
        tavoite = 0.0 if self.lumi_loppuu or self.lumiluonnit or not self.lumi else (self.v - alku) / (LUMI_TAYSI - alku)
        tavoite = max(0.0, min(1.0, tavoite))
        self.lumivoima += max(-dt / LUMI_LASKU, min(dt / LUMI_NOUSU, tavoite - self.lumivoima))

    def poista_lumi(self):
        self.lumivoima = 0.0
        for obj in self.lumi.values():
            self.n.poista(obj, seurattu=False)
        self.n.myohassa.update(self.lumiluonnit)
        self.lumi, self.lumiluonnit = {}, {}

    def liiku(self, tila, aika, dt):
        """aika = näytettävä hetki palvelimen kellossa."""
        r = tila.reitti
        if self.S is not None and r.polvi != self.polvi and r.pisteet[0].t > aika:
            tila, r = self.tila, self.tila.reitti  # uusi reitti alkaa vasta näytettävän hetken jälkeen
        tavoite, vt = r.keula(aika)
        tavoite = max(tavoite, min(r.alku + self.pituus, r.loppu))  # juna ei ulotu raiteen pään yli
        if self.S is None or r.polvi != self.polvi or abs(tavoite - self.S) > HYPPY:
            self.S, self.v, self.polvi = tavoite, vt, r.polvi
            self.profiili, self.vanha, self.vaihto = None, None, -1e9
        else:
            ero = tavoite - self.S
            v = max(0.0, vt + max(-.5 * vt - 1, min(.3 * vt + 4, ero / 5)))  # virhe kurotaan vähitellen
            if vt < .3 and abs(ero) < 1:
                v = 0.0
            self.v += max(-2.0 * dt, min(1.5 * dt, v - self.v))  # kiihtyvyys pysyy junan rajoissa
            self.S += self.v * dt
        self._lumivoima(dt)
        if tila.profiili is not self.profiili and tila.profiili and aika - self.vaihto > SEKOITUS:
            self.vanha, self.profiili, self.vaihto = self.profiili, tila.profiili, aika
        self.tila = tila

    def piirra(self, aika):
        r, sek = self.tila.reitti, 0.0
        if self.vanha:
            sek = 1 - (aika - self.vaihto) / SEKOITUS
            if sek <= 0:
                self.vanha, sek = None, 0.0
        pr = Sekoitus(self.profiili, self.vanha, sek) if sek else self.profiili
        self.paikat, asennot = [], {}
        viimeinen = len(self.juna) - 1
        for i, (obj, v, k) in enumerate(zip(self.objektit, self.juna, self.keskikohdat)):
            lat, lon, h, pitch, hdg = asennot[i] = r.vaunu(self.S - k, v.teli, pr)
            if i == 0 and VALO_ETU in self.valot:
                self._valo(VALO_ETU, v, lat, lon, h, pitch, hdg, 1)
            if i == viimeinen and VALO_TAKA in self.valot:
                self._valo(VALO_TAKA, v, lat, lon, h, pitch, hdg, -1)
            if i in self.lumi:
                self.n.sim.aseta(self.lumi[i], lat, lon, h + self.n.nosto - lumen_asento(i, self.lumivoima)[0], pitch, 0.0, hdg)
            if i == viimeinen and -1 in self.lumi:
                ky, kx = metreina(lat)
                a, f = math.radians(hdg), -v.pituus / 2
                syvyys, kallistus = lumen_asento(-1, self.lumivoima)
                self.n.sim.aseta(self.lumi[-1], lat + f * math.cos(a) / ky, lon + f * math.sin(a) / kx,
                                 h + self.n.nosto - f * math.tan(math.radians(pitch)) - syvyys, pitch - kallistus, 0.0, hdg)
            if v.perä_edellä:
                pitch, hdg = -pitch, (hdg + 180) % 360
            self.n.sim.aseta(obj, lat, lon, h + self.n.nosto, pitch, 0.0, hdg)
            self.paikat.append((lat, lon, h))
        self._kipinoi(aika, asennot)

    def _valo(self, malli, v, lat, lon, h, pitch, hdg, suunta):
        """Asettaa valot vaunun siihen päätyyn, joka on junan keulassa (suunta 1) tai perässä (-1)."""
        etu, taka, z = self.n.valopaikat.get(v.malli[0], (v.pituus / 2, v.pituus / 2, 1.3))[:3]
        f = suunta * (etu if (suunta > 0) != v.perä_edellä else taka)
        ky, kx = metreina(lat)
        a = math.radians(hdg)
        self.n.sim.aseta(self.valot[malli], lat + f * math.cos(a) / ky, lon + f * math.sin(a) / kx,
                         h + self.n.nosto + z - f * math.tan(math.radians(pitch)),
                         suunta * pitch, 0.0, hdg if suunta > 0 else (hdg + 180) % 360)

    def kuuluvuus(self, q, suunta):
        """Lähimmän vaunun (etäisyys, suunta -1..1, nopeus, lähestymisnopeus, diesel) koneesta q katsoen."""
        ky, kx = metreina(q[0])
        ita, pohj, h = min((((lon - q[1]) * kx, (lat - q[0]) * ky, h - q[2]) for lat, lon, h in self.paikat),
                           key=lambda x: x[0] ** 2 + x[1] ** 2)
        vaaka = math.hypot(ita, pohj)
        d = max(1.0, math.hypot(vaaka, h))
        (a, b, _), (c, e, _) = self.paikat[0], self.paikat[-1]
        x, y = (b - e) * kx, (a - c) * ky  # kulkusuunta perästä keulaan
        kohti = -(x * ita + y * pohj) / (math.hypot(x, y) or 1) / d * self.v
        return d, math.sin(math.atan2(ita, pohj) - math.radians(suunta)) * vaaka / d, self.v, kohti, self.diesel

    def poista(self):
        for obj in self.objektit:
            if obj:
                self.n.poista(obj, seurattu=False)
        self.n.myohassa.update(self.luonnit)
        self.poista_valot()
        self.poista_kaari()
        self.poista_lumi()


def lumimalli(i, pimea):
    """Lumipöllyn malli: i = vaunun numero tai -1 junan perälle."""
    nimi, livery = LUMI_PERA if i < 0 else LUMI_SIVU
    return nimi + ("", " hämärä", " yö")[pimea], livery


def lumen_asento(i, voima):
    """Pöllymallin (syvyys m, perän kallistus alas asteina), kun voima on 0..1.

    Mallin kokoa ei voi muuttaa lennossa, joten pölly nousee lumen pinnan alta. Pilven perä on korkein ja kauimpana junasta,
    joten se kallistuu alas: pölly alkaa junan perästä ja venyy siitä taaksepäin.
    """
    puuttuu = 1 - voima * voima * (3 - 2 * voima)
    return (5.5 * puuttuu ** 2, 14.0 * puuttuu) if i < 0 else (5.0 * puuttuu, 0.0)


class Sekoitus:
    def __init__(self, uusi, vanha, osuus):
        self.uusi, self.vanha, self.osuus = uusi, vanha, osuus

    def korkeus(self, S):
        h = self.uusi.korkeus(S)
        return h + self.osuus * (self.vanha.korkeus(S) - h)


class Nayttamo:
    """Pitää simun objektit samassa tilassa kuin liikenne."""

    def __init__(self, sim, liikenne, korkeudet, malli, piilossa, arg, nro=0, loki=print):
        self.sim, self.liikenne, self.korkeudet, self.loki = sim, liikenne, korkeudet, loki
        self.nosto, self.viive, self.sade, self.enintaan = arg.nosto, arg.viive, arg.sade * 1000, arg.junia
        self.kayttaja = None
        self.nro, self.luodut, self.epaonnistuneet, self.myohassa = nro, {}, set(), set()
        self.data, self.junat, self.virheet = {}, {}, {}
        self.anturit = Anturit(self, malli, piilossa)
        self.letkat, self.sillat = {}, {}  # raide -> NakyvaLetka
        self.radat, self.palat = [], {}  # ratapihojen mallit ja niiden objektit
        self.valopaikat = {}  # mallin nimi -> (keulan ja perän etäisyys keskeltä, lamppujen korkeus)
        self.aanet, self.suunta = None, 0.0
        self.lumitila, self.lunta = None, False
        self.pimeys, self.valo_etu_yo = 0, VALO_ETU_YO
        self.ruutuja = 0
        self.tahti = Tahti()

    def lumi_puuttuu(self):
        if self.lumitila:
            self.loki("  Lumipöllyn mallia ei löydy simusta. Aja mallit\\asenna.bat simun ollessa kiinni ja käynnistä simu uudelleen.")
        self.lumitila = None

    def aika(self):
        return self.liikenne.nyt() - self.viive

    def luo(self, malli, lat, lon, alt):
        self.nro += 1
        self.sim.luo(self.nro, malli[0], malli[1], lat, lon, alt, False)
        return self.nro

    def poista(self, obj, seurattu=True):
        if seurattu:
            self.sim.seuraa(obj, False)
        self.data.pop(obj, None)
        self.sim.poista(obj)

    def lue(self):
        """Käsittelee simun viestit. Palauttaa True, jos simu piirsi ruudun."""
        ruutu = False
        for t in self.sim.tapahtumat():
            if t[0] == "data":
                if t[1] == 0:
                    self.kayttaja = t[2]
                else:
                    self.data.setdefault(t[1], []).append(t[2])
            elif t[0] == "kone":
                self.suunta = t[1][2]
            elif t[0] == "saa":
                self.pimeys = pimeys(aurinko(*self.kayttaja[:2], *t[1][4:6]), self.pimeys) if self.kayttaja else 0
                if self.lumitila:
                    self.lumitila.simu(t[1][:4])
            elif t[0] == "ruutu":
                ruutu = True
            elif t[0] == "luotu":
                if t[1] in self.myohassa:
                    self.myohassa.discard(t[1])
                    self.sim.poista(t[2])
                else:
                    self.luodut[t[1]] = t[2]
            elif t[0] == "virhe":
                if isinstance(t[2], tuple) and t[2][0] == "luo":
                    self.epaonnistuneet.add(t[2][1])
                else:
                    k = t[1], t[2]
                    self.virheet[k] = self.virheet.get(k, 0) + 1
                    if self.virheet[k] == 1:
                        self.loki(f"  SimConnect-virhe {t[1]} kutsussa {t[2]} (näytetään vain kerran)")
            elif t[0] == "sulkeutui":
                raise Keskeytys("Simulaattori suljettiin")
        for nro in self.myohassa & self.luodut.keys():  # ehti valmistua juuri ennen poistoa
            self.myohassa.discard(nro)
            self.sim.poista(self.luodut.pop(nro))
        for obj in list(self.data):
            self.data[obj] = self.data[obj][-LUKEMIA:]
        return ruutu

    def paivita_junat(self):
        """Lisää ja poistaa junia. Kutsutaan noin sekunnin välein."""
        tilat, q = self.liikenne.tilat, self.kayttaja[:2]
        halutut = []
        for avain, t in tilat.items():
            j = self.junat.get(avain)
            d = etaisyys(q, j.paikat[0][:2]) if j and j.paikat else t.etaisyys
            # näkyvää junaa ei piiloteta, vaikka se siirtyisi mittaamattomalle raiteelle
            if (t.valmis or j) and d < self.sade + (1500 if j else 0):
                halutut.append((d - (1000 if j else 0), avain))  # näkyvä juna pitää paikkansa helpommin
                if j:
                    j.etaisyys = d
        halutut = {a for _, a in sorted(halutut)[:self.enintaan]}
        for avain in list(self.junat):
            if avain not in halutut or tilat[avain].juna != self.junat[avain].juna:
                self.junat.pop(avain).poista()
        for avain in halutut - set(self.junat):
            self.junat[avain] = NakyvaJuna(self, tilat[avain])
        self.sim.lue_saa()
        self.lunta = bool(self.lumitila and self.lumitila.paivita(q))
        for j in self.junat.values():
            j.paivita_lumi(self.lunta)
            j.paivita_valot(*(j.paikat[0][:2] if j.paikat else q))
            j.paivita_kaari()
        self.paivita_radat(q)
        self.paivita_seisovat(q)
        self.paivita_sillat(q)

    def paivita_sillat(self, q):
        """Sillat kootaan paloista. Radan asennettu paketti sisältää palat."""
        s = self.liikenne.sillat
        if not s:
            return
        valmiit = {k.avain: k for k in s.valmiit}
        for avain in list(self.sillat):
            k = self.sillat[avain]
            if k.luonnit and any(nro in self.epaonnistuneet for nro in k.luonnit):
                self.loki("  Siltojen malleja ei löydy simusta. Aja ratapiha.bat simun ollessa kiinni ja käynnistä simu uudelleen.")
                for x in self.sillat.values():
                    x.poista()
                self.sillat = {}
                s.enintaan = 0
                s.valmiit, s.sillat = [], {}
                return
            if avain not in valmiit or etaisyys(q, k.letka.paikka) > SILTOJEN_SADE + 1500:
                self.sillat.pop(avain).poista()
        luotu = 0
        for avain, silta in valmiit.items():
            if avain not in self.sillat and etaisyys(q, silta.paikka) < SILTOJEN_SADE:
                self.sillat[avain] = NakyvaLetka(self, silta)
                luotu += len(silta.osat)
                if luotu >= 12 or len(self.sillat) == 1:  # ensimmäinen paljastaa, ovatko palat asennettu
                    break

    def paivita_radat(self, q):
        """Kiskot ja ajolangat näkyvät ratapihan lähellä."""
        for p in self.radat:
            nimi, d = p["malli"], etaisyys(q, (p["lat"], p["lon"]))
            nro = self.palat.get(nimi)
            if nro is None and d < RATOJEN_SADE:
                self.palat[nimi] = self.luo((nimi, ""), p["lat"], p["lon"], p["alt"])
            elif isinstance(nro, int) and nro in self.luodut:
                obj = self.luodut.pop(nro)
                self.sim.jaadyta(obj)
                self.sim.aseta(obj, p["lat"], p["lon"], p["alt"], 0.0, 0.0, 0.0)
                self.palat[nimi] = (obj,)
            elif isinstance(nro, int) and nro in self.epaonnistuneet:
                self.loki("  Kiskojen mallia ei löydy simusta. Käynnistä simu uudelleen asennuksen jälkeen.")
                self.radat, self.korkeudet.kiskot = [], {}
                break
            elif isinstance(nro, tuple) and d > RATOJEN_SADE + 2000:
                self.poista(nro[0], seurattu=False)
                del self.palat[nimi]

    def paivita_seisovat(self, q):
        """Seisovat vaunut luodaan vähitellen, ettei simu nykäise."""
        s = self.liikenne.seisojat
        if not s:
            return
        valmiit = {k.avain: k for k in s.valmiit}
        for avain in list(self.letkat):
            k = self.letkat[avain]
            if avain in s.kaytossa or avain not in valmiit or etaisyys(q, k.letka.paikka) > SEISOVIEN_SADE + 1500:
                self.letkat.pop(avain).poista()
        luotu = 0
        for avain, letka in valmiit.items():
            if avain not in self.letkat and avain not in s.kaytossa and etaisyys(q, letka.paikka) < SEISOVIEN_SADE:
                self.letkat[avain] = NakyvaLetka(self, letka)
                luotu += len(letka.vaunut)
                if luotu >= 12:
                    break

    def ruutu(self, nyt):
        dt, aika = self.tahti.askel(nyt), self.aika()
        self.ruutuja += 1
        for k in [*self.letkat.values(), *self.sillat.values()]:
            if k.luonnit:
                k.viimeistele()
        for k, (avain, j) in enumerate(self.junat.items()):
            if not j.viimeistele():
                continue
            j.liiku(self.liikenne.tilat.get(avain, j.tila), aika, dt)
            if j.profiili and (j.etaisyys < LAHELLA or (self.ruutuja + k) % 3 == 0):
                j.piirra(aika)
        if self.aanet and self.ruutuja % 3 == 0:
            if self.ruutuja % 9 == 0:
                self.sim.lue_kone()
            self.aanet.aseta({a: j.kuuluvuus(self.kayttaja, self.suunta) for a, j in self.junat.items()
                              if j.paikat and j.etaisyys < LAHELLA})

    def siivoa(self):
        for j in [*self.junat.values(), *self.letkat.values(), *self.sillat.values()]:
            try:
                j.poista()
            except SimVirhe:
                pass
        for t in self.anturit.tyot.values():
            if t["obj"]:
                try:
                    self.poista(t["obj"])
                except SimVirhe:
                    pass
        self.myohassa.update(nro for nro, t in self.anturit.tyot.items() if not t["obj"])
        for nro in self.palat.values():
            if isinstance(nro, tuple):
                self.poista(nro[0], seurattu=False)
            else:
                self.myohassa.add(nro)
        self.junat, self.letkat, self.sillat, self.anturit.tyot, self.palat = {}, {}, {}, {}, {}
        raja = time.monotonic() + 3
        while self.myohassa - self.epaonnistuneet and time.monotonic() < raja:
            self.lue()  # poistaa vielä kesken olleet luonnit
            time.sleep(.01)


class LentoLoppui(Keskeytys):
    """Lento vaihtui tai loppui, joten simu on voinut poistaa junat."""


def suomessa(q):
    return bool(q) and SUOMI[0] < q[0] < SUOMI[1] and SUOMI[2] < q[1] < SUOMI[3]


def tilanne(n, hz):
    lk = n.liikenne
    rivit = [f"{time.strftime('%H:%M:%S')}  Suomessa {lk.suomessa} junaa, lähellä {len(lk.tilat)}, simussa {len(n.junat)}. "
             f"Mittausjono {len(lk.mitattavat)}, mitattu {n.anturit.valmiita}. {hz:.0f} ruutua/s",
             f"    Seisovia vaunuja {sum(len(k.objektit) for k in n.letkat.values())}, {len(n.letkat)} raiteella. Siltoja {len(n.sillat)}"]
    for avain, t in sorted(lk.tilat.items(), key=lambda x: x[1].etaisyys)[:6]:
        j = n.junat.get(avain)
        if j and j.paikat:
            d, v, tila = etaisyys(n.kayttaja[:2], j.paikat[0][:2]), j.v, ""
        else:
            d, v = t.etaisyys, t.reitti.keula(n.aika())[1]
            tila = "" if j else " (odottaa korkeuksia)" if not t.valmis else " (liian kaukana)"
        rivit.append(f"    {t.nimi}: {d / 1000:.1f} km, {v * 3.6:.0f} km/h, {len(t.juna)} yks.{tila}")
    return "\n".join(rivit)


def aja(n, kesto=None, perf=time.perf_counter, nuku=time.sleep, tiivistys=10.0, valvo=False):
    """Pääsilmukka. Palauttaa ruutujen määrän. valvo: LentoLoppui, kun lento vaihtuu tai kone poistuu Suomesta."""
    n.sim.seuraa(0)
    n.sim.tilaa_ruudut()
    alku = viime = perf()
    paivitys = tuloste = paikalla = alku
    ruutuja = 0
    try:
        while kesto is None or perf() - alku < kesto:
            piirtyi, nyt = n.lue(), perf()
            q = n.kayttaja
            if suomessa(q):
                paikalla = nyt
            if valvo and nyt - min(paikalla, viime) > 10:  # valikko, latausruutu tai ulkomaat
                raise LentoLoppui("Lento vaihtui")
            if q and (abs(q[0]) > .5 or abs(q[1]) > .5):
                n.liikenne.kayttaja = q[:2]
                if piirtyi:
                    if nyt - viime > 10:
                        n.loki("  Simu jatkuu")
                    viime = nyt
                    ruutuja += 1
                    n.ruutu(nyt)
                    n.anturit.askel(nyt, n.liikenne.mitattavat, q)
                    if nyt - paivitys > 1:
                        paivitys = nyt
                        n.paivita_junat()
                if nyt - tuloste > tiivistys:
                    n.loki(tilanne(n, ruutuja / (nyt - tuloste)))
                    tuloste, ruutuja = nyt, 0
            nuku(.001)
        return n.ruutuja
    finally:
        n.siivoa()


def valmistele_anturi(sim):
    """Valitsee mittausajoneuvon ja kokeilee, voiko sen piilottaa maan alle.

    Palauttaa (malli, piilossa, käytettyjen luontinumeroiden määrä).
    """
    m = Mittaaja(sim)
    q = m.paikanna()
    malli = obj = None
    if ANTURI.exists():
        malli = tuple(json.loads(ANTURI.read_text(encoding="utf8")))
        obj = m.luo(malli, q[0], q[1] + .003, q[3] - PIILOSSA)
    if not obj:
        print("Etsin mittaukseen sopivan ajoneuvon (vain ensimmäisellä kerralla)...")
        malli, obj = m.valitse_malli(None, q[0], q[1] + .003, q[3] - PIILOSSA)
        ANTURI.parent.mkdir(exist_ok=True)
        ANTURI.write_text(json.dumps(malli), encoding="utf8")
    sim.poista(obj)
    pisteet = [{"lat": q[0] + a, "lon": q[1] + b} for a, b in ((.004, 0), (0, .008), (-.006, .004), (.002, -.01))]
    tulokset = []
    for korkeus in (YLHAALLA, -PIILOSSA):
        t = {}
        m.mittaa(malli, pisteet, t, rinnan=4, korkeus=korkeus)
        tulokset.append(t)
    yla, ala = tulokset
    if len(yla) < 3:
        raise Keskeytys("Maanpinnan korkeuden mittaus ei onnistunut")
    piilossa = len(ala) >= 3 and all(abs(yla[i][0] - ala[i][0]) < .1 for i in yla if i in ala)
    print("Mittaukset tehdään maan alla piilossa" if piilossa else
          "Mittaukset eivät onnistu maan alta, joten mittausajoneuvot voivat vilahtaa näkyvissä")
    return malli, piilossa, m.nro


def lataa_radat(korkeudet, tiedosto=KANSIO / "data" / "radat.json"):
    """Asennettujen ratapihojen kiskot. Junat ajavat niiden kohdalla mallin korkeudella."""
    if not tiedosto.exists():
        return []
    d = json.loads(tiedosto.read_text(encoding="utf8"))
    for raide, osa, i, h in d["kiskot"]:
        korkeudet.kiskot.setdefault((raide, osa), {})[i] = h
    if VALTARATA.exists():  # koko maan radat, jotka ovat osa simun maisemaa
        with gzip.open(VALTARATA, "rt", encoding="utf8") as t:
            for raide, osa, i0, hh in json.load(t):
                k = korkeudet.kiskot.setdefault((raide, osa), {})
                for i, h in enumerate(hh, i0):
                    k.setdefault(i, h)
    return [] if d.get("maisemassa") else d["palat"]  # maisemaan asennettuja pihoja ei luoda toiseen kertaan


def main():
    for virta in (sys.stdout, sys.stderr):
        virta.reconfigure(encoding="utf8", errors="replace")
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--sade", type=float, default=12, help="junat näkyvät näin monen km päästä (12)")
    a.add_argument("--junia", type=int, default=10, help="junia simussa enintään (10)")
    a.add_argument("--sailiosiirto", type=float, default=0, help="keksittyjen säiliöjunien aikataulua siirretään näin monta sekuntia myöhemmäksi (0)")
    a.add_argument("--viive", type=float, default=18, help="näytetään näin monta sekuntia myöhässä, jotta liike on sulavaa (18)")
    a.add_argument("--nosto", type=float, default=.15, help="kiskon pinnan korkeus maasta, m (0.15)")
    a.add_argument("--seisovia", type=int, default=200, help="ratapihoilla seisovia vaunuja enintään, 0 = ei yhtään (200)")
    a.add_argument("--sillat", type=int, default=250, help="radan siltojen paloja enintään, 0 = ei siltoja (250)")
    a.add_argument("--aanet", type=int, default=60, help="junien äänten voimakkuus 0-100 (60)")
    a.add_argument("--lumi", choices=("auto", "on", "ei"), default="auto",
                   help="nopeiden junien lumipölly: auto = kun maassa on lunta, on = aina, ei = ei koskaan (auto)")
    a.add_argument("--valo", choices=("a", "b", "c"), default="c", help="ajovalon valonlähde (c)")
    a.add_argument("--sailiojunat", choices=("on", "ei"), default="on",
                   help="keksityt säiliöjunat radalla Kerava-Sköldvik, jonka liikenne puuttuu avoimesta datasta (on)")
    a.add_argument("--odota", action="store_true", help="odottaa simun ja Suomeen ladatun lennon, myös lennon vaihtuessa (automaattikäynnistys)")
    arg = a.parse_args()
    if not 1 <= arg.sade <= 40 or not 1 <= arg.junia <= 40 or arg.viive < 0 or not 0 <= arg.seisovia <= 600 or not 0 <= arg.aanet <= 100 \
            or not 0 <= arg.sillat <= 1000:
        a.error("sallitut arvot: --sade 1-40, --junia 1-40, --viive vähintään 0, --seisovia 0-600, --aanet 0-100, --sillat 0-1000")
    sys.setswitchinterval(.001)  # taustasäie ei saa nykiä ruutuja
    if not ainoa():
        sys.exit("Kiskoilla on jo käynnissä. / Kiskoilla is already running.")
    if arg.odota:
        pienenna()
    while True:
        try:
            sim = odota_simua() if arg.odota else Sim()
        except (ConnectionError, SimVirhe) as e:
            sys.exit(str(e))
        try:
            if arg.odota:
                odota_lentoa(sim)
            istunto(sim, arg)
            return
        except LentoLoppui:
            print("Lento loppui tai vaihtui. Odotan seuraavaa lentoa Suomessa.")
        except KeyboardInterrupt:
            return
        except (Keskeytys, SimVirhe) as e:
            sys.exit(f"Virhe: {e}")
        finally:
            sim.sulje()


def ainoa():
    """Kaksi ohjelmaa yhtä aikaa toisi samat junat kahteen kertaan."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.argtypes, k.CreateMutexW.restype = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p), ctypes.c_void_p
    ainoa.lukko = k.CreateMutexW(None, 0, "Kiskoilla-junat")  # vapautuu ohjelman päättyessä
    return ctypes.get_last_error() != 183


def pienenna():
    """Simun mukana käynnistyvä ikkuna ei saa jäädä simun päälle."""
    k, u = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
    k.GetConsoleWindow.restype, u.ShowWindow.argtypes = ctypes.c_void_p, (ctypes.c_void_p, ctypes.c_int)
    if k.GetConsoleWindow():
        u.ShowWindow(k.GetConsoleWindow(), 7)  # pienennettynä, ei aktiiviseksi


def odota_simua(raja=900):
    print("Odotan simua. / Waiting for the simulator.")
    loppu = time.monotonic() + raja
    while True:
        try:
            return Sim()
        except ConnectionError:
            if time.monotonic() > loppu:
                raise
        time.sleep(5)


def odota_lentoa(sim):
    """Odottaa, että kone on Suomessa ja simu piirtää ruutuja."""
    print("Odotan lentoa Suomessa. / Waiting for a flight in Finland.")
    m, vakaa = Mittaaja(sim), 0
    while vakaa < 3:  # kolme kertaa peräkkäin, jotta latausruudun hetkellinen paikka ei riitä
        m.kayttaja = None
        sim.seuraa(0)
        m.odota(lambda: m.kayttaja, 3)
        vakaa = vakaa + 1 if suomessa(m.kayttaja) else 0
        m.odota(lambda: False, 2)


def istunto(sim, arg):
    korkeudet = Korkeudet(KANSIO / "data" / "korkeudet.sqlite")
    liikenne = Liikenne(korkeudet, arg.sade * 1000, arg.junia,
                        seisojat=Suunnittelija(korkeudet, SEISOVIEN_SADE, arg.seisovia),
                        sillat=Siltasuunnittelija(korkeudet, SILTOJEN_SADE, arg.sillat),
                        keksityt=Sailiojunat(siirto=arg.sailiosiirto) if arg.sailiojunat == "on" and REITTI.exists() else None)
    liikenne.viive = arg.viive
    aanet = None
    try:
        malli, piilossa, nro = valmistele_anturi(sim)
        n = Nayttamo(sim, liikenne, korkeudet, malli, piilossa, arg, nro)
        n.radat = lataa_radat(korkeudet)
        if VALOT.exists():
            n.valopaikat = json.loads(VALOT.read_text(encoding="utf8"))
        if arg.valo != "a":
            n.valo_etu_yo = (VALO_VAIHDOT["bc".index(arg.valo)], "")
        if arg.lumi != "ei":
            n.lumitila = Lumitila(arg.lumi)
        if arg.aanet:
            try:
                n.aanet = aanet = Aanet(arg.aanet / 100)
                aanet.aloita()
            except OSError as e:
                print(f"Junat kulkevat ilman ääniä: {e}")
        liikenne.aloita()
        print("Haen junia. Ensimmäiset ilmestyvät, kun rata niiden kohdalla on mitattu. Ctrl+C lopettaa.")
        aja(n, valvo=arg.odota)
    except KeyboardInterrupt:
        print("\nLopetetaan, junat poistetaan")
    finally:
        if aanet:
            aanet.lopeta()
        liikenne.lopeta()
        korkeudet.sulje()
        time.sleep(.3)


if __name__ == "__main__":
    main()
