"""Junan paikka silloin, kun kuljettajan laite ei lähetä sijaintia.

Radan omat laitteet kertovat, milloin juna tulee kullekin raideosuudelle. Osuuden alku on kartalla, joten siitä saadaan
junan keulan paikka ilman GPS:ää. Osuuksien välissä juna etenee aikataulun mukaan.
"""
import math
import re
from collections import namedtuple

from aikataulut import API, aika
from rata import etaisyys
from verkko import hae_ruutu, ruudut, viivat

KATKO = 15.0         # s: liikkuvan junan sijainti tulee yleensä muutaman sekunnin välein
KATKO_SEISOVA = 45.0
HAKUVALI = 10.0      # s
AIKATAULUVALI = 45.0
ASEMASTA = 7000.0    # m: osuuden nimi toistuu eri asemilla, joten osuus etsitään aseman läheltä

Rivi = namedtuple("Rivi", "paikka t pysahtyy")  # aikataulun tuleva kohta


def normaali(nimi):
    """Sama osuus on kartassa "ErV0104/V0108" ja kulkutiedoissa "V104/V108"."""
    nimi = re.sub(r"^[A-ZÅÄÖ]{2,4}_(?=[VRT]?\d)", "", nimi.strip())  # uusilla asetinlaitteilla edessä on asema: "LLH_711"
    osat = re.sub(r"^(Ak|Erp|Er|Ks)(?=[VRT\d])", "", nimi.replace("_", "/")).upper().split("/")
    return "/".join(re.sub(r"^(V\d+)(AB|CD)$", r"\1", re.sub(r"^([VRT]?)0+(?=\d)", r"\1", x)) for x in osat)


class Katkot:
    def __init__(self, hae, aikataulut):
        self.hae, self.aikataulut = hae, aikataulut
        self._osuudet, self._epaonnistui = {}, {}  # ruutu -> {nimi: [[viivan pisteet]]}

    def _ruutu(self, ruutu, nyt):
        if ruutu not in self._osuudet:
            if nyt - self._epaonnistui.get(ruutu, -1e18) < 120:
                return {}
            try:
                nimet = {}
                for k in hae_ruutu("raideosuudet", ruutu, ("tunniste", "turvalaiteNimi")):
                    nimi = k["properties"].get("turvalaiteNimi")
                    if nimi:
                        nimet.setdefault(normaali(nimi), []).append([[tuple(c[:2]) for c in v] for v in viivat(k)])
                self._osuudet[ruutu] = nimet
            except (OSError, ValueError):
                self._epaonnistui[ruutu] = nyt
                return {}
        return self._osuudet[ruutu]

    def osuudet(self, asema, nimi, q, nyt):
        """Samannimiset osuudet aseman lähellä: [[viivan pisteet]]."""
        keski = self.aikataulut.asemat().get(asema)
        if not keski or etaisyys(keski, q) > 40000:
            return []
        n, ulos = normaali(nimi), []
        for r in ruudut(*keski, 3000):
            for v in self._ruutu(r, nyt).get(n, ()):
                if min(etaisyys(keski, p) for l in v for p in l) < ASEMASTA:
                    ulos.append(v)
        return ulos

    def tulevat(self, paiva, nro):
        """Aikataulun kohdat, joista juna ei ole vielä kulkenut: [Rivi]."""
        d, _ = self.hae(f"{API}/trains/{paiva}/{nro}")
        rivit = d[0]["timeTableRows"] if d else []
        kuljettu = max((i for i, r in enumerate(rivit) if r.get("actualTime")), default=-1)
        if kuljettu < 0 or kuljettu == len(rivit) - 1:
            return []
        myohassa = aika(rivit[kuljettu]["actualTime"]) - aika(rivit[kuljettu]["scheduledTime"])
        ulos = []
        for r in rivit[kuljettu + 1:]:
            if r["type"] != "ARRIVAL" or r.get("cancelled"):
                continue
            p = self.aikataulut.asemat().get(r["stationShortCode"])
            if p:
                t = aika(r["liveEstimateTime"]) if r.get("liveEstimateTime") else aika(r["scheduledTime"]) + myohassa
                ulos.append(Rivi(p, t, bool(r.get("trainStopping"))))
        return ulos[:12]

    def paikkaa(self, s, avain, nyt):
        """Vie junaa eteenpäin kulkutiedoilla. s = liikenne.Seurattu. Palauttaa True, jos sijainti on katkolla."""
        q = s.seuranta
        if not q.arvaukset:
            return False
        ika = nyt - q.t
        liikkeessa = q.ankkuri or q.arvaukset[0].pisteet[-1].v > 2
        if not q.ohje and ika < (KATKO if liikkeessa else KATKO_SEISOVA):
            return False
        if nyt - s.kulku_t < (HAKUVALI if liikkeessa else 3 * HAKUVALI):
            return bool(q.ohje)
        s.kulku_t = nyt
        paiva, nro = avain
        if nyt - s.aikataulu_t > AIKATAULUVALI:
            s.aikataulu_t = nyt
            q.ohje = self.tulevat(paiva, nro) or None
        d, _ = self.hae(f"{API}/train-tracking/{paiva}/{nro}")
        for x in sorted(d, key=lambda x: x["timestamp"]):
            t = aika(x["timestamp"])
            if x["type"] == "OCCUPY" and q.t < t <= nyt + 5:
                paikka = q.edellinen[1]
                for viivat_ in self.osuudet(x["station"], x["trackSection"], paikka, nyt):
                    if q.lisaa_osuus(t, viivat_):
                        break
        return True
