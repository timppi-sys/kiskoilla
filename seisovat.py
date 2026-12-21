"""Ratapihoilla seisovat vaunut ja junat.

Tavarajunan vaunut seisovat sen omalla lähtöraiteella ennen lähtöä ja tuloraiteella saapumisen jälkeen. Raiteet tulevat
aikataulusta. Muille ratapihoille ja varikoille kalusto arvotaan raiteen ja päivän mukaan. Oikean junan käyttämältä
raiteelta seisova kalusto poistuu.
"""
import random
import re
import time

import liikenne as L
from rata import etaisyys
from seuranta import Reitti, korkeuspisteet, laske_profiili

RAITEITA = 5          # ratapihalla on vähintään näin monta raidetta 30 m säteellä
LEVEYS = 3.9          # m: naapuriraiteen pitää olla tätä kauempana
LAITURI = 6.0         # m: laiturin viereen ei jätetä vaunuja
TAYTTO = .55          # varikolla näin suurella osalla vapaista raiteista seisoo jotain
TAYTTO_ARVOTTU = .25  # sama ratapihalla, jonka junista ei ole raidetietoa
TIEDETTY = 1500.0     # m: näin lähelle aikataulusta tunnettuja raiteita ei arvota vaunuja
ASEMASTA = 4000.0     # m: aikataulun raidenumero etsitään näin läheltä asemaa
TIEDOT = 60.0         # s: tavarajunien vaunut tarkistetaan näin usein
PISIN = 320.0         # m
VARIKOT = [((60.2075, 24.920), 1800), ((60.1775, 24.937), 900)]  # Ilmala ja Helsinki: matkustajakalustoa


def vapaa_vali(verkko, avain):
    """Raiteen pisin osa, jossa vaunut eivät osu naapuriraiteeseen eivätkä laituriin, tai None."""
    linja = verkko.linjat[avain]
    n = int(linja.pituus // 10)
    paras, alku = (0, 0), None
    rakenteet = verkko.rakenteet(avain)
    for k in range(n + 2):
        ok = False
        if k <= n:
            s = k * 10.0
            q = linja.kohta(s)
            ok = (all(a == avain for _, a, _ in verkko.lahella(q, LEVEYS)) and not verkko.laiturilla(q, LAITURI)
                  and not any(x - 15 <= s <= y + 15 for _, x, y in rakenteet))
        if ok and alku is None:
            alku = s
        elif not ok and alku is not None:
            if k * 10 - 10 - alku > paras[1] - paras[0]:
                paras = (alku, k * 10.0 - 10)
            alku = None
    a, b = paras[0] + 8, paras[1] - 8
    return (a, b) if b - a >= 60 else None


def ratapihalla(verkko, avain):
    """Onko raide ratapihan sivuraide?"""
    linja = verkko.linjat[avain]
    if not 120 < linja.pituus < 2500 or verkko.tiedot.get(avain[0], {}).get("paaraide"):
        return False
    return len(verkko.lahella(linja.kohta(linja.pituus / 2), 30)) >= RAITEITA


def kalusto(siemen, tilaa, varikko, sahko):
    """Arvottu letka, joka mahtuu tilaan (m)."""
    r = random.Random(siemen)
    tilaa = min(PISIN, tilaa * r.uniform(.4, 1.0)) if tilaa > 120 else tilaa
    juna = []
    if varikko:
        yksikko = r.choices([L.YKSIKOT["Sm5"], L.YKSIKOT["Sm4"], L.YKSIKOT["Sm2"], L.YKSIKOT["Sm3"], L.YKSIKOT["Sm7"],
                             [L.KERROSVAUNU] * 4 + [L.perin(L.OHJAUSVAUNU)], [L.MATKUSTAJAVAUNU] * 3], (30, 14, 8, 14, 8, 18, 8))[0]
        while sum(v.pituus for v in juna + yksikko) <= tilaa:
            juna = juna + yksikko
        return juna or [r.choice((L.SR1, L.SR2, L.VETURI, L.DV12))]
    if r.random() < .25:  # letkan päässä on joskus veturi
        juna = [r.choice((L.VETURI, L.SR1, L.SR2) if sahko else (L.DR19, L.DV12))]
    seka = r.random() < .3
    vaunut = L.vaunut_arvo(r)
    laji = r.choices(list(vaunut), (30, 18, 12, 14, 12))[0]
    while len(juna) < 25:
        if seka and r.random() < .35:
            laji = r.choice(list(vaunut))
        v = vaunut[laji]()
        if sum(x.pituus for x in juna) + v.pituus > tilaa:
            break
        juna.append(v)
    return juna


def aikataulun_raide(verkko, tunnukset, asema, paikka, numero):
    """Raide, jonka numero on aikataulussa. Raiteen tunnus on esimerkiksi "IMT 605"; asema voi olla laajan ratapihan osa."""
    paras = None
    for avain, linja in verkko.linjat.items():
        m = re.fullmatch(r"(\w+) 0*(\d+[A-Z]?)", tunnukset.get(avain[0], ""))
        if not m or m[2] != numero or m[1][:2] != asema[:2] and not (asema == "VKA" and m[1] == "TPE"):
            continue
        if etaisyys(linja.kohta(linja.pituus / 2), paikka) < ASEMASTA:
            x = (m[1] == asema, linja.pituus)
            if paras is None or x > paras[0]:
                paras = x, avain
    return paras[1] if paras else None


class Letka:
    """Seisovat vaunut yhdellä raiteella."""

    def __init__(self, verkko, avain, vali, paiva, varikko, vaunut=None, juna=None):
        self.raide, self.juna = avain, juna  # juna = (paiva, nro, onko saapunut)
        self.avain = (avain, juna) if juna else avain
        tiedot = verkko.tiedot.get(avain[0], {})
        siemen = f"{paiva}/{avain}"
        self.vaunut = vaunut or kalusto(siemen, vali[1] - vali[0], varikko, tiedot.get("sahkoistetty"))
        pituus = sum(v.pituus for v in self.vaunut)
        vara = max(0.0, vali[1] - vali[0] - pituus)
        self.takana = vali[0] + vara * random.Random(siemen + "p").choice((0, .5, 1))
        self.edessa = self.takana + pituus
        linja = verkko.linjat[avain]
        s0, s1 = max(0.0, self.takana - 150), min(linja.pituus, self.edessa + 150)
        self.reitti = Reitti(verkko, s0, [(avain, s0, s1)], [])
        self.pisteet = [(a, i, self.reitti.kohta(S)) for S, a, i in korkeuspisteet(self.reitti, self.takana - 60, self.edessa + 60)]
        self.paikka = linja.kohta((self.takana + self.edessa) / 2)
        self.asennot = None

    def laske(self, korkeudet):
        """Laskee vaunujen asennot, kun raide on mitattu."""
        puuttuu = [p for p in self.pisteet if korkeudet.hae(p[0], p[1]) is None]
        if len(puuttuu) > .3 * len(self.pisteet):
            return puuttuu
        pr, _ = laske_profiili(self.reitti, self.reitti.alku, self.reitti.loppu, korkeudet.hae, korkeudet.valmis)
        if pr:
            ulos, S = [], self.edessa
            for v in self.vaunut:
                lat, lon, h, pitch, hdg = self.reitti.vaunu(S - v.pituus / 2, v.teli, pr)
                ulos.append((lat, lon, h, -pitch, (hdg + 180) % 360) if v.perä_edellä else (lat, lon, h, pitch, hdg))
                S -= v.pituus
            self.asennot = ulos
        return []


class Suunnittelija:
    """Valitsee taustasäikeessä, mitä koneen lähellä seisoo. Pääsäie lukee listaa valmiit."""

    def __init__(self, korkeudet, sade, enintaan):
        self.korkeudet, self.sade, self.enintaan = korkeudet, sade, enintaan
        self.letkat, self.valmiit, self.kaytossa = {}, [], set()
        self._verkko = self._paikka = None
        self._vapaat = {}
        self.aikataulut, self.tunnukset = None, {}  # taustasäie asettaa
        self._tarkistettu, self._raiteet, self.liikkeella = -1e18, {}, set()

    def _vapaa(self, verkko, avain):
        if avain not in self._vapaat:
            self._vapaat[avain] = vapaa_vali(verkko, avain)
        return self._vapaat[avain]

    def _tavarajunat(self, q, verkko):
        """Aikataulun mukaan seisovat vaunut. Palauttaa (letkat, tunnettujen raiteiden paikat)."""
        letkat, paikat, varatut = {}, [], set()
        try:
            asemat, seisonnat = self.aikataulut.asemat(), self.aikataulut.seisonnat(time.time())
        except (OSError, ValueError, KeyError, TypeError):
            return {k: v for k, v in self.letkat.items() if v.juna}, [v.paikka for v in self.letkat.values() if v.juna]
        for s in seisonnat:
            p = asemat.get(s.asema)
            if not p or etaisyys(q, p) > self.sade + ASEMASTA:
                continue
            k = s.asema, s.raide
            if k not in self._raiteet:
                self._raiteet[k] = aikataulun_raide(verkko, self.tunnukset, s.asema, p, s.raide)
            avain = self._raiteet[k]
            if avain is None:
                continue
            linja = verkko.linjat[avain]
            paikat.append(linja.kohta(linja.pituus / 2))
            juna = s.paiva, s.nro, s.saapunut
            if avain in varatut or (s.paiva, s.nro) in self.liikkeella or verkko.tiedot.get(avain[0], {}).get("paaraide"):
                continue  # raiteella seisoo jo toisen junan vaunut, tai juna on simussa itse
            vanha, vali = self.letkat.get((avain, juna)), self._vapaa(verkko, avain)
            if vanha:
                letkat[vanha.avain] = vanha
                varatut.add(avain)
            elif vali:
                vaunut, tilaa = [], vali[1] - vali[0]
                for v in L.tavarajuna(f"{s.paiva}/{s.nro}"):  # samat vaunut kuin junassa, kun se on liikkeellä
                    if v in L.VETURIT.values():
                        continue
                    tilaa -= v.pituus
                    if tilaa < 0:
                        break
                    vaunut.append(v)
                if vaunut:
                    letka = Letka(verkko, avain, vali, s.paiva, False, vaunut, juna)
                    letkat[letka.avain] = letka
                    varatut.add(avain)
        return letkat, paikat

    def paivita(self, q, verkko):
        """Valitsee letkat uudelleen, kun kone on siirtynyt tai tavarajunat ovat vaihtuneet."""
        siirtynyt = verkko is not self._verkko or etaisyys(q, self._paikka) >= 1000
        nyt = time.monotonic()
        if not self.enintaan or (not siirtynyt and (not self.aikataulut or nyt - self._tarkistettu < TIEDOT)):
            return
        if verkko is not self._verkko:
            self._vapaat, self._raiteet = {}, {}
        self._tarkistettu = nyt
        junien, tunnetut = self._tavarajunat(q, verkko) if self.aikataulut else ({}, [])
        varatut = {k.raide for k in junien.values()}
        if not siirtynyt:
            self.letkat = {**{a: k for a, k in self.letkat.items() if not k.juna and a not in varatut}, **junien}
            return
        self._verkko, self._paikka = verkko, q
        paiva, uudet = time.strftime("%Y-%m-%d"), junien
        for avain, linja in verkko.linjat.items():
            keski = linja.kohta(linja.pituus / 2)
            if etaisyys(q, keski) > self.sade + 1500:
                continue
            varikko = any(etaisyys(keski, p) < r for p, r in VARIKOT)
            if avain in varatut or not varikko and any(etaisyys(keski, p) < TIEDETTY for p in tunnetut):
                continue
            if avain in self.letkat:
                uudet[avain] = self.letkat[avain]
                continue
            if random.Random(f"{paiva}{avain}").random() > (TAYTTO if varikko else TAYTTO_ARVOTTU) or not ratapihalla(verkko, avain):
                continue
            if self._vapaa(verkko, avain):
                letka = Letka(verkko, avain, self._vapaat[avain], paiva, varikko)
                if letka.vaunut:
                    uudet[avain] = letka
        self.letkat = uudet

    def varaa(self, junat, liikkeella=()):
        """Merkitsee raiteet, joilla oikea juna kulkee nyt tai puolen minuutin sisällä. junat: [(reitti, alku, loppu)].

        liikkeella: simussa näkyvät junat (paiva, nro). Niiden vaunut eivät seiso samaan aikaan raiteella.
        """
        self.liikkeella = set(liikkeella)
        self.kaytossa.update(k.avain for k in self.letkat.values() if k.juna and k.juna[:2] in self.liikkeella)
        raiteella = {k.raide: k for k in self.letkat.values()}
        for r, x, y in junat:
            x, y = max(x, r.alku), min(y, r.loppu)
            while x <= y:
                a, s = r.raiteella(x)
                letka = raiteella.get(a)
                if letka and letka.takana - 25 < s < letka.edessa + 25:
                    self.kaytossa.add(letka.avain)
                x += 15

    def laske(self, q):
        """Palauttaa vielä mittaamattomat pisteet [(avain, i, paikka)] lähimmästä letkasta alkaen."""
        valmiit, puuttuu, vaunuja = [], [], 0
        for letka in sorted(self.letkat.values(), key=lambda k: etaisyys(q, k.paikka) - (1000 if k in self.valmiit else 0)):
            if letka.avain in self.kaytossa:
                continue
            vaunuja += len(letka.vaunut)
            if vaunuja > self.enintaan:
                break
            if letka.asennot is None:
                puuttuu += letka.laske(self.korkeudet)
            if letka.asennot:
                valmiit.append(letka)
        self.valmiit = valmiit
        return puuttuu


class NakyvaLetka:
    """Letkan objektit simussa. Ne asetetaan paikoilleen vain kerran."""

    def __init__(self, nayttamo, letka):
        self.n, self.letka, self.objektit, self.luonnit = nayttamo, letka, [], {}
        for v, a in zip(letka.vaunut, letka.asennot):
            self.luonnit[nayttamo.luo(v.malli, a[0], a[1], a[2] + nayttamo.nosto)] = a

    def viimeistele(self):
        for nro, a in list(self.luonnit.items()):
            obj = self.n.luodut.pop(nro, None)
            if obj:
                self.n.sim.jaadyta(obj)
                self.n.sim.aseta(obj, a[0], a[1], a[2] + self.n.nosto, a[3], 0.0, a[4])
                self.objektit.append(obj)
            if obj or nro in self.n.epaonnistuneet:
                del self.luonnit[nro]

    def poista(self):
        for obj in self.objektit:
            self.n.poista(obj, seurattu=False)
        self.n.myohassa.update(self.luonnit)
        self.objektit, self.luonnit = [], {}
