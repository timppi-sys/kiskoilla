r"""Testijuna: InterCity ajaa mitattua ratalinjaa edestakaisin.

Junamallit asennetaan ensin komennolla mallit\asenna.bat.

Käyttö: python testijuna.py [osuus]      (oletus: kupittaa)
"""
import argparse
import bisect
import json
import math
import sys
import time
from collections import namedtuple
from pathlib import Path

from mittaa import lataa, yhdista
from mittaus import Keskeytys, Mittaaja
from rata import OSUUDET, etaisyys, metreina, rakenna
from simconnect import SimVirhe
from tasoitus import tasoita

TUNNELISSA_ALAS = 15.0  # m: juna piiloon maan alle
KIIHTYVYYS = 0.5        # m/s2
SEISONTA = 10.0         # s päätepisteissä

# malli = (nimi, maalaus), pituus puskimista puskimiin, telien väli, kulkeeko perä edellä
Vaunu = namedtuple("Vaunu", "malli pituus teli perä_edellä", defaults=(False,))
VETURI = Vaunu(("Juna Sr3 veturi", ""), 19.0, 9.5)
KERROSVAUNU = Vaunu(("Juna Ed kaksikerrosvaunu", ""), 26.4, 20.0)
OHJAUSVAUNU = Vaunu(("Juna Edo ohjausvaunu", ""), 26.4, 20.0, True)


def intercity(vaunuja):
    """Veturi, kerrosvaunut ja perässä ohjausvaunu, jonka ohjaamo osoittaa taaksepäin."""
    return [VETURI] + [KERROSVAUNU] * vaunuja + [OHJAUSVAUNU]


def keskikohdat(juna):
    """Vaunujen keskikohtien etäisyydet junan keulasta."""
    tulos, s = [], 0.0
    for v in juna:
        tulos.append(s + v.pituus / 2)
        s += v.pituus
    return tulos


class Rata:
    """Ratalinja korkeuksineen: paikka ja asento etäisyyden mukaan."""

    def __init__(self, linja, s, kisko, rakenteet):
        self.linja, self.s, self.kisko = linja, s, kisko
        self.pituus = linja.pituus
        self.tunnelit = [(r["alku"], r["loppu"]) for r in rakenteet if r["tyyppi"] == "tunneli"]

    def korkeus(self, s):
        i = min(max(bisect.bisect_right(self.s, s) - 1, 0), len(self.s) - 2)
        u = (s - self.s[i]) / (self.s[i + 1] - self.s[i])
        return self.kisko[i] + u * (self.kisko[i + 1] - self.kisko[i])

    def vaunu(self, s, teli):
        """Vaunun keskikohta s, telit teli/2 sen molemmin puolin.

        Palauttaa (lat, lon, korkeus, pituuskallistus, suunta). SimConnectissa
        positiivinen pituuskallistus on nokka alaspäin.
        """
        a, b = s - teli / 2, s + teli / 2
        (la, lo), (lb, lob) = self.linja.kohta(a), self.linja.kohta(b)
        ha, hb = self.korkeus(a), self.korkeus(b)
        ky, kx = metreina((la + lb) / 2)
        pohj, ita = (lb - la) * ky, (lob - lo) * kx
        h = (ha + hb) / 2
        if any(x <= s <= y for x, y in self.tunnelit):
            h -= TUNNELISSA_ALAS
        return ((la + lb) / 2, (lo + lob) / 2, h,
                -math.degrees(math.atan2(hb - ha, math.hypot(pohj, ita))),
                math.degrees(math.atan2(ita, pohj)) % 360)


class Ajo:
    """Junan keulan paikka radalla: kiihdytys, jarrutus, seisonta, paluu."""

    def __init__(self, alku, loppu, nopeus):
        self.alku, self.loppu, self.vmax = alku, loppu, nopeus
        self.s, self.v, self.suunta, self.seiso = alku, 0.0, 1, 3.0

    def askel(self, dt):
        if self.seiso > 0:
            self.seiso -= dt
            return self.s
        matkaa = (self.loppu - self.s) if self.suunta > 0 else (self.s - self.alku)
        self.v = min(self.vmax, self.v + KIIHTYVYYS * dt, math.sqrt(2 * KIIHTYVYYS * max(matkaa, 0)) + 0.02)
        if matkaa <= self.v * dt or matkaa < 0.01:
            self.s = self.loppu if self.suunta > 0 else self.alku
            self.v, self.suunta, self.seiso = 0.0, -self.suunta, SEISONTA
        else:
            self.s += self.suunta * self.v * dt
        return self.s


class Tahti:
    """Tasaa ruutujen väliset ajat, ettei viestien heitto näy nykimisenä."""

    def __init__(self):
        self.edellinen = self.arvio = None
        self.vali = 1 / 30

    def askel(self, nyt):
        if self.edellinen is None or nyt - self.edellinen > 0.5:  # alku tai katko
            self.edellinen = self.arvio = nyt
            return 0.0
        self.vali += 0.1 * (nyt - self.edellinen - self.vali)
        self.edellinen = nyt
        ennen = self.arvio
        self.arvio += self.vali
        self.arvio += 0.1 * (nyt - self.arvio)
        self.arvio = max(ennen, self.arvio)
        return self.arvio - ennen


def mittaa_nosto(m, malli, p):
    """Objektin origon korkeus maanpinnasta, kun simu asettaa sen itse maahan."""
    obj = m.luo(malli, p["lat"], p["lon"], m.kayttaja[3], maassa=True)
    if not obj:
        raise Keskeytys("Ajoneuvon luonti radalle ei onnistunut")
    m.sim.seuraa(obj)
    erot, loppu = [], m.kello() + 3
    while m.kello() < loppu:
        m.kierros()
        erot += [d[2] - d[3] for d in m.data.get(obj, []) if d[3] != 0]
    m.poista(obj)
    if not erot:
        raise Keskeytys("Ajoneuvon korkeutta ei saatu luettua")
    return erot[-1]


def aja(m, rata, juna, nopeus, nosto, kesto=None, perf=time.perf_counter):
    """Luo vaunut ja liikuttaa niitä ruudunpäivitysten tahdissa."""
    pituus, kesket = sum(v.pituus for v in juna), keskikohdat(juna)
    if pituus + 50 > rata.pituus:
        raise Keskeytys("Juna on pidempi kuin rata")
    ajo = Ajo(pituus + 1, rata.pituus - 1, nopeus / 3.6)  # ajo.s on junan keula
    sim, vaunut = m.sim, []

    def asennot():
        tulos = []
        for v, k in zip(juna, kesket):
            lat, lon, h, pitch, hdg = rata.vaunu(ajo.s - k, v.teli)
            tulos.append((lat, lon, h, -pitch, (hdg + 180) % 360) if v.perä_edellä else (lat, lon, h, pitch, hdg))
        return tulos
    try:
        for v, a in zip(juna, asennot()):
            obj = m.luo(v.malli, a[0], a[1], a[2] + nosto)
            if not obj:
                raise Keskeytys(f"Mallia \"{v.malli[0]}\" ei voitu luoda. Onko malli asennettu "
                                "(mallit\\asenna.bat) ja simu käynnistetty sen jälkeen uudelleen?")
            vaunut.append(obj)
            sim.ota_haltuun(obj)
        sim.seuraa(vaunut[0])
        sim.tilaa_ruudut()
        print(f"Juna liikkeellä: {len(vaunut)} yksikköä, {pituus:.0f} m, {nopeus:g} km/h. Ctrl+C lopettaa ja poistaa junan.")
        tahti, ruutuja, kaikki = Tahti(), 0, 0
        poikkeamat, viimeisin, alku = [], None, perf()
        seuraava, viime_ruutu = alku + 10, alku
        while kesto is None or perf() - alku < kesto:
            ruutu = False
            for t in sim.tapahtumat():
                if t[0] == "ruutu":
                    ruutu = True
                elif t[0] == "data" and t[1] == vaunut[0] and viimeisin:
                    d = t[2]
                    poikkeamat.append((etaisyys(d[:2], viimeisin[:2]), abs(d[2] - viimeisin[2] - nosto)))
                elif t[0] == "data" and t[1] not in vaunut:
                    m.kayttaja = t[2]
                elif t[0] == "sulkeutui":
                    raise Keskeytys("Simulaattori suljettiin")
                elif t[0] == "virhe":
                    print(f"  SimConnect-virhe {t[1]} kutsussa {t[2]}")
            nyt = perf()
            if ruutu:
                viime_ruutu = nyt
                ruutuja += 1
                kaikki += 1
                ajo.askel(tahti.askel(nyt))
                paikat = asennot()
                for obj, (lat, lon, h, pitch, hdg) in zip(vaunut, paikat):
                    sim.aseta(obj, lat, lon, h + nosto, pitch, 0.0, hdg)
                viimeisin = paikat[0]
            elif nyt - viime_ruutu > 10:
                raise Keskeytys("Simulaattori ei lähetä ruutuja (onko se tauolla tai valikossa?)")
            if nyt >= seuraava:
                rivi = (f"  {ajo.s/1000:.2f} km, {ajo.v*3.6:3.0f} km/h, {ruutuja/(nyt-seuraava+10):.0f} ruutua/s, "
                        f"junaan {etaisyys(m.kayttaja[:2], viimeisin[:2])/1000 if viimeisin else 0:.1f} km")
                if poikkeamat:
                    rivi += (f", vetäjän poikkeama enintään {max(p[0] for p in poikkeamat):.2f} m sivu/pituus, "
                             f"{max(p[1] for p in poikkeamat):.2f} m korkeus")
                print(rivi)
                poikkeamat, ruutuja, seuraava = [], 0, nyt + 10
            m.nuku(0.001)
        return kaikki
    finally:
        m.siivoa(vaunut)


def main():
    for virta in (sys.stdout, sys.stderr):
        virta.reconfigure(encoding="utf8", errors="replace")
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("osuus", nargs="?", default="kupittaa", choices=list(OSUUDET))
    a.add_argument("--vaunuja", type=int, default=4, help="kerrosvaunuja veturin ja ohjausvaunun välissä (4)")
    a.add_argument("--nopeus", type=float, default=60, help="km/h (60)")
    a.add_argument("--nosto", type=float, default=0.15, help="kiskon pinnan korkeus maasta, m (0.15)")
    a.add_argument("--malli", help="korvaa junan 15 m välein ajavilla ajoneuvoilla, joiden mallin nimi on tämä")
    arg = a.parse_args()
    if arg.vaunuja < 0 or arg.nopeus <= 0:
        a.error("vaunuja ei voi olla alle nolla, ja nopeuden pitää olla positiivinen")
    juna = [Vaunu((arg.malli, ""), 15.0, 8.0)] * (arg.vaunuja + 2) if arg.malli else intercity(arg.vaunuja)
    osuus = rakenna(arg.osuus, 20)
    _, t = lataa(osuus, 20, False)
    if not t["luotettava"]:
        sys.exit(f"{osuus['nimi']}: luotettava korkeusmittaus puuttuu. Aja ensin: mittaa.bat {arg.osuus}")
    s = [p["s"] for p in osuus["pisteet"]]
    rata = Rata(osuus["linja"], s, tasoita(s, t["maa"], osuus["rakenteet"]), osuus["rakenteet"])
    print(f"{osuus['nimi']}: {rata.pituus/1000:.2f} km")
    for r in osuus["rakenteet"]:
        if r["tyyppi"] != "ylikulku":
            lat, lon = rata.linja.kohta((r["alku"] + r["loppu"]) / 2)
            print(f"  {r['nimi']}: {lat:.5f}, {lon:.5f}")
    sim = yhdista()
    m = Mittaaja(sim)
    try:
        m.paikanna()
        # omien mallien origo on kiskon pinnassa, muiden korkeus mitataan
        nosto = mittaa_nosto(m, juna[0].malli, osuus["pisteet"][5]) if arg.malli else 0.0
        aja(m, rata, juna, arg.nopeus, nosto + arg.nosto)
    except KeyboardInterrupt:
        print("\nLopetetaan, juna poistetaan")
    except (Keskeytys, SimVirhe) as e:
        sys.exit(f"Virhe: {e}")
    finally:
        time.sleep(0.3)
        sim.sulje()


if __name__ == "__main__":
    main()
