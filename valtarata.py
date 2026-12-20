r"""Kiskot, sillat, pylväät ja ajolangat koko Suomeen simun maisemaan valmiista paloista.

Käyttö (simu kiinni):  python valtarata.py [--alue LAT LON KM] [--laske]   --laske tekee vain laskennan ja lähteet.
Ratapihojen mallit (ratapiha.py) jäävät ennalleen: rata jatkuu niiden reunasta samassa korkeudessa.
"""
import argparse
import bisect
import gzip
import json
import math
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import maasto
import suomi
from liikenne import Korkeudet
from linjaus import BLENDER, Linjaus
from mml import MML
from rata import etaisyys, metreina
from ratapiha import KISKO, SUUNNITELTU, VALI, Piha, karsi, simu_auki
from sillat import pilarit
from verkko import RUUTU, lataa_verkko

KANSIO = Path(__file__).parent
PAKETTI = "harraste-suomi-valtarata"
JUURI = KANSIO / "mallit" / "valtarata"
TULOS = KANSIO / "data" / "valtarata.json.gz"
NS = uuid.UUID("5d0c8f34-3f0e-4a55-9a53-1b8f1f0f7c11")
# kiskopalan pituus -> (kaarevuuden askel 1/m, askelia puolelleen)
PALAT = {100: (1e-4, 8), 50: (3e-4, 12), 25: (1.2e-3, 6), 12.5: (4e-3, 2)}
PERUSPAINO = 1 / 3500 ** 2      # kaukana mittauksista luotetaan korkeusmalliin sellaisenaan
OUTO = 8.0                       # m: simu tasoittaa lentokentän ympäristön; sitä ei seurata eikä käytetä kohdistukseen
TASOJA = 3                       # limittyvät penkereet eri korkeuksille
LANGAT = range(4, 96)            # ajolangan jänne, m
PYLVAAT = (2.9, 3.4, 4.0, 4.7, 5.5, 6.5)
PORTAALIT = range(12, 90)        # portaalin leveys puolen metrin askelin


def guid(nimi):
    return "{" + str(uuid.uuid5(NS, nimi)) + "}"


# ------------------------------------------------------------------ maan korkeus
class Maa:
    """Simun maan korkeus: mitattu arvo, muuten korkeusmalli kohdistettuna lähimpiin mittauksiin."""

    def __init__(self, verkko, korkeudet, malli=None):
        self.verkko, self.korkeudet, self.malli = verkko, korkeudet, malli or MML()
        self.muisti, self.ryhmat, self.alueet = {}, {}, {}

    def kohdista(self, vain=None):
        """Mallin ja simun ero noin 2 km:n ryhmien mediaaneina."""
        ryhmat = {}
        for n, (a, o, i) in enumerate(sorted(self.korkeudet.tarkat)):
            if n % 3 or (a, o) not in self.verkko.linjat:
                continue
            q = self.verkko.linjat[a, o].kohta(i * VALI)
            if vain is None or vain(q):
                c = math.floor(q[0] / .02), math.floor(q[1] / .04)
                h = self.malli(*q)
                if h is not None and abs(h - self.korkeudet.hae((a, o), i)) < OUTO:
                    ryhmat.setdefault(c, []).append((q, h - self.korkeudet.hae((a, o), i)))
        for c, l in ryhmat.items():
            e = sorted(x[1] for x in l)
            if len(e) >= 3:
                self.ryhmat.setdefault((math.floor(c[0] / 25), math.floor(c[1] / 25)), []).append(
                    (sum(x[0][0] for x in l) / len(l), sum(x[0][1] for x in l) / len(l), e[len(e) // 2]))
        self.kaikki = [x for l in self.ryhmat.values() for x in l]

    def ero(self, q):
        c = round(q[0], 2), round(q[1] / 2, 2)
        if c not in self.muisti:
            l = sorted((etaisyys(q, x[:2]), x[2]) for x in self.kaikki)[:5]
            # malli on jo samassa tasossa simun kanssa; lähellä oleva mittaus tarkentaa, kaukainen ei
            w = [1 / (d + 500) ** 2 for d, _ in l]
            self.muisti[c] = sum(v * e for v, (_, e) in zip(w, l)) / (sum(w) + PERUSPAINO)
        return self.muisti[c]

    def hae(self, avain, i):
        a, b = self.alue(avain)  # rajan takana jatketaan viimeisellä tunnetulla korkeudella
        i = min(max(i, math.ceil(a / VALI)), int(b // VALI))
        linja = self.verkko.linjat[avain]
        q = linja.kohta(min(i * VALI, linja.pituus))
        h, mitattu = self.malli(*q), self.korkeudet.hae(avain, i) if (*avain, i) in self.korkeudet.tarkat else None
        if h is None:
            return mitattu if mitattu is not None else 0.0
        return mitattu if mitattu is not None and abs(mitattu - h) < OUTO else h - self.ero(q)

    def alue(self, avain):
        """Raiteen pisin osuus, jolla on korkeustieto: (alku, loppu). Muu on rajan takana."""
        if avain not in self.alueet:
            linja, paras, alku = self.verkko.linjat[avain], (0.0, 0.0), None
            n = int(linja.pituus // VALI) + 1
            for i in range(n + 1):
                on = i < n and self.malli(*linja.kohta(i * VALI)) is not None
                if on and alku is None:
                    alku = i * VALI
                elif not on and alku is not None:
                    loppu = linja.pituus if i == n else (i - 1) * VALI
                    paras, alku = max(paras, (alku, loppu), key=lambda x: x[1] - x[0]), None
            self.alueet[avain] = paras
        return self.alueet[avain]


# ------------------------------------------------------------------ yksi alue
class Alue(Piha):
    """Piha-luokan geometria ilman ympyrärajausta. osat: {avain: (s0, s1)}."""
    harva = True

    def __init__(self, verkko, korkeudet, linjaus, q, osat):
        self.verkko, self.korkeudet, self.linjaus, self.q = verkko, korkeudet, linjaus, q
        self.ky, self.kx = metreina(q[0])
        self.maa, self.nostot, self.raiteet = True, {}, {}
        for avain, (a, b) in sorted(osat.items()):
            r = self._raide(avain, a, b)
            if r:
                self.raiteet[avain] = r
        self.tuet = self._tue()

    def _raide(self, avain, alku, loppu):
        linja = self.verkko.linjat[avain]
        ss = sorted({s for s in (*linja.s, *(i * VALI for i in range(int(linja.pituus // VALI) + 1))) if alku < s < loppu} | {alku, loppu})
        p = [(s, *self.xy(linja.kohta(s))) for s in ss]
        if len(p) < 2 or loppu - alku < 3:
            return None
        valit, ulos = karsi(p), []
        for a, b in zip(valit, valit[1:]):
            n = max(1, math.ceil((p[b][0] - p[a][0]) / VALI))
            ulos += [tuple(p[a][k] + (p[b][k] - p[a][k]) * j / n for k in range(3)) for j in range(n)]
        ulos.append(p[-1])
        valmis = []
        for i, (s, x, y) in enumerate(ulos):
            h = self.linjaus(avain, s)
            if h is None:
                return None
            a, b = ulos[max(i - 1, 0)], ulos[min(i + 1, len(ulos) - 1)]
            valmis.append((s, x, y, h, math.atan2(b[1] - a[1], b[2] - a[2])))
        return valmis

    def vieressa(self, avain, a, b):
        linja = self.verkko.linjat[avain]
        return any(len(self.verkko.lahella(linja.kohta(a + (b - a) * k / 4), 20)) > 1 for k in range(5))

    def piilossa(self, avain, s):
        return any(t == "tunneli" and a < s < b for t, a, b in self.verkko.rakenteet(avain))

    # -------------------------------------------------------------- palat
    def esine(self, nimi, x, y, h, suunta, nousu=0.0):
        """suunta radiaaneina pohjoisesta itään, nousu = korkeusero / matka."""
        return (nimi, self.q[0] + y / self.ky, self.q[1] + x / self.kx, h, math.degrees(suunta) % 360, -math.degrees(math.atan(nousu)))

    def _janne(self, avain, s0, s1):
        """Jänteen (keskikohta, korkeus, suunta, nousu, pituus) kahden kohdan välillä."""
        a, b = self.kohta(avain, s0), self.kohta(avain, s1)
        L = math.hypot(b[0] - a[0], b[1] - a[1]) or .01
        return (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2, math.atan2(b[0] - a[0], b[1] - a[1]), (b[2] - a[2]) / L, L

    def _pala(self, avain, s, loppu):
        """Pisin pala, joka seuraa rataa kohdasta s alkaen: (pituus, kaarevuusaste, jänne)."""
        for L, (askel, n) in PALAT.items():
            if s + L > loppu + .01 and L != 12.5:
                continue
            e = min(s + L, loppu)
            x, y, h, k, nousu, D = self._janne(avain, s, e)
            c, si = math.cos(k), math.sin(k)
            poikk = []
            for u in (.25, .5, .75):
                q = self.kohta(avain, s + (e - s) * u)
                f = (u - .5) * D
                poikk.append((f, (q[0] - x) * c - (q[1] - y) * si, q[2] - h - f * nousu))
            kaar = -poikk[1][1] * 8 / D ** 2  # kaari taittuu oikealle, kun keskikohta on jänteen vasemmalla puolella
            aste = max(-n, min(n, round(kaar / askel)))
            if L == 12.5:
                return L, aste, (x, y, h, k, nousu)
            raja = .10 if L > 25 else .16
            if all(abs(r + aste * askel * ((D / 2) ** 2 - f * f) / 2) < raja and abs(z) < (.06 if L > 25 else .12) for f, r, z in poikk):
                return L, aste, (x, y, h, k, nousu)

    def kiskopalat(self, avain, taso):
        r, ulos = self.raiteet[avain], []
        s0, s1 = r[0][0], r[-1][0]
        rajat = sorted({s0, s1, *(min(max(s, s0), s1) for v in self.sillat(avain) for s in v),
                        *(min(max(s, s0), s1) for t, a, b in self.verkko.rakenteet(avain) if t == "tunneli" for s in (a, b))})
        for a, b in zip(rajat, rajat[1:]):
            m = (a + b) / 2
            if b - a < .5 or self.piilossa(avain, m):
                continue
            silta = self.sillalla(avain, m)
            if silta:
                p = [(0, *self.kohta(avain, a + (b - a) * i / 4)) for i in range(5)]
                alku = "silta" + "ve"[0] * self.kaide(p, -1) + "o" * self.kaide(p, 1)
                for s in pilarit(a, b):
                    x, y, h, k = self.kohta(avain, s)
                    ulos.append(self.esine("pilari", x, y, h, k))
            else:
                alku = f"penger{taso}"
            s = a
            while s < b - .3:
                jaljella = b - s
                if jaljella < 12.5:  # viimeinen pala limittyy edelliseen
                    s = max(a, b - 12.5)
                L, aste, (x, y, h, k, nousu) = self._pala(avain, s, b)
                ulos.append(self.esine(f"{alku}_{L:g}_{aste}", x, y, h, k, nousu))
                s += L
        return ulos

    def sahkot(self):
        ulos = []
        for p in self.portaalit:
            x, y, h, k = p["x"], p["y"], p["h"], p["kulma"]
            if p["r1"] is None:
                r = min(PYLVAAT, key=lambda v: abs(v - abs(p["r0"])))
                ulos.append(self.esine(f"pylvas{'s' if p['silta'] else ''}_{'o' if p['r0'] > 0 else 'v'}{r}", x, y, h, k))
                continue
            def kohta(r):
                return x + math.cos(k) * r, y - math.sin(k) * r
            n = min(max(math.ceil((p["r1"] - p["r0"]) * 2), PORTAALIT[0]), PORTAALIT[-1])
            ulos.append(self.esine(f"portaali{'s' if p['silta'] else ''}_{n}", *kohta((p["r0"] + p["r1"]) / 2), h, k))
            ulos += [self.esine("riippu", *kohta(r), h, k) for r in p["raiteet"]]
        for avain, t in self.tuet.items():
            if not t:
                continue
            kohdat = [self.raiteet[avain][0][0], *t, self.raiteet[avain][-1][0]]
            for i, (a, b) in enumerate(zip(kohdat, kohdat[1:])):
                if b - a < 2 or self.piilossa(avain, (a + b) / 2):
                    continue
                osia = max(1, math.ceil((b - a) / 90))
                for j in range(osia):
                    x, y, h, k, nousu, D = self._janne(avain, a + (b - a) * j / osia, a + (b - a) * (j + 1) / osia)
                    paa = i in (0, len(kohdat) - 2)
                    ulos.append(self.esine(f"lanka{'p' if paa else ''}_{min(max(math.ceil(D), LANGAT[0]), LANGAT[-1])}", x, y, h, k, nousu))
        return ulos


# ------------------------------------------------------------------ koko maa
def solut(linja):
    ulos = set()
    for s in range(0, int(linja.pituus) + 200, 200):
        q = linja.kohta(min(s, linja.pituus))
        ulos.add((math.floor(q[0] / .01), math.floor(q[1] / .02)))
    return ulos


def osat(linja, pihan, alue):
    """Raiteen osat ratapihan mallin ulkopuolella ja rajan tällä puolella."""
    a, b = pihan or (linja.pituus, linja.pituus)
    ulos = [(max(x, alue[0]), min(y, alue[1])) for x, y in ((0.0, a), (b, linja.pituus))]
    return [(x, y) for x, y in ulos if y - x > 3]


class PihanPuut:
    """Ratapihan raiteet puiden poistoa varten: vain paikat, ei korkeuksia."""

    def __init__(self, verkko, q, osat):
        self.verkko, self.q, self.raiteet = verkko, q, {}
        self.ky, self.kx = metreina(q[0])
        for avain, (a, b) in osat.items():
            n = max(1, math.ceil((b - a) / 20))
            l = [verkko.linjat[avain].kohta(a + (b - a) * i / n) for i in range(n + 1)]
            p = [((lo - q[1]) * self.kx, (la - q[0]) * self.ky) for la, lo in l]
            r = []
            for i, (x, y) in enumerate(p):
                u, v = p[max(0, i - 1)], p[min(n, i + 1)]
                r.append((a + (b - a) * i / n, x, y, 0.0, math.atan2(v[0] - u[0], v[1] - u[1])))
            self.raiteet[avain] = r

    def peitetyt(self, avain):
        return [(a, b) for t, a, b in self.verkko.rakenteet(avain) if t == "tunneli"]


def pihojen_puut(verkko):
    """{("piha", n): polygonit}: ratapihojen omien mallien raiteet, joita laske() ei käy läpi."""
    ryhmat = {}
    for r, o, a, b in json.loads(SUUNNITELTU.read_text(encoding="utf8"))["rajat"]:
        if (r, o) in verkko.linjat and b - a > 3:
            q = verkko.linjat[r, o].kohta((a + b) / 2)
            ryhmat.setdefault((math.floor(q[0] / RUUTU[0]), math.floor(q[1] / RUUTU[1])), {})[r, o] = (a, b)
    return {("piha", n): maasto.puuttomat(PihanPuut(verkko, ((c[0] + .5) * RUUTU[0], (c[1] + .5) * RUUTU[1]), osat_))
            for n, (c, osat_) in enumerate(sorted(ryhmat.items()))}


def laske(verkko, korkeudet, alue=None, loki=print):
    """Palauttaa ({ruutu: esineet}, {ruutu: maarivit}, kiskot, tarkistuspisteet)."""
    radat = json.loads(SUUNNITELTU.read_text(encoding="utf8"))
    kiinni = {((r, o), i): h - KISKO for r, o, i, h in radat["kiskot"]}
    pihalla = {(r, o): (a, b) for r, o, a, b in radat["rajat"]}
    maa = Maa(verkko, korkeudet)
    maa.kohdista((lambda q: etaisyys(q, alue[:2]) < alue[2] * 1000 + 20000) if alue else None)
    loki(f"Korkeusmalli kohdistettu {len(maa.kaikki)} paikassa")
    ruudut, solussa, solu = {}, {}, {}
    for avain, linja in verkko.linjat.items():
        q = linja.kohta(linja.pituus / 2)
        ruudut.setdefault((math.floor(q[0] / RUUTU[0]), math.floor(q[1] / RUUTU[1])), []).append(avain)
        solu[avain] = solut(linja)
        for c in solu[avain]:
            solussa.setdefault(c, set()).add(avain)
    esineet, rivit, kiskot, tarkistus, n, alku = {}, {}, [], [], 0, time.time()
    lista = [r for r in sorted(ruudut) if alue is None or
             etaisyys(((r[0] + .5) * RUUTU[0], (r[1] + .5) * RUUTU[1]), alue[:2]) < alue[2] * 1000]
    for nro, r in enumerate(lista):
        omat = ruudut[r]
        valitut = {b for a in omat for c in solu[a] for b in solussa[c]}
        q = ((r[0] + .5) * RUUTU[0], (r[1] + .5) * RUUTU[1])
        try:
            linjaus = Linjaus(verkko, maa, q, 0, valitut=valitut, kiinni=kiinni)
        except OSError as e:
            loki(f"  Ruutu {r}: {str(e)[-300:]}")
            continue
        es, rv = [], []
        for kierros in (0, 1):  # ratapiha voi jakaa raiteen kahteen osaan
            os_ = {a: o[kierros] for a in omat if len(o := osat(verkko.linjat[a], pihalla.get(a), maa.alue(a))) > kierros}
            if not os_:
                continue
            alue_ = Alue(verkko, maa, linjaus, q, os_)
            for k, a in enumerate(alue_.raiteet):
                es += alue_.kiskopalat(a, k % TASOJA)
            es += alue_.sahkot()
            a, b = maasto.kaistaleet(alue_)
            rv += a + maasto.puuttomat(alue_)
            tarkistus += b
            for a, v in alue_.raiteet.items():
                i0 = math.ceil(v[0][0] / VALI)
                hh = [round(alue_.kohta(a, i * VALI)[2] + KISKO, 3) for i in range(i0, int(v[-1][0] // VALI) + 1)]
                if hh:
                    kiskot.append([*a, i0, hh])
                for i, h in enumerate(hh, i0):
                    kiinni[a, i] = h - KISKO
        esineet[r], rivit[r] = es, rv
        n += len(es)
        if nro % 10 == 9 or nro == len(lista) - 1:
            loki(f"  {nro + 1}/{len(lista)} ruutua, {n} esinettä, {sum(map(len, rivit.values()))} maakaistaletta, {time.time() - alku:.0f} s")
    return esineet, rivit, kiskot, tarkistus


# ------------------------------------------------------------------ lähteet ja asennus
KOE = []  # lisäesineitä kokeisiin


def kirjoita_lahteet(esineet, rivit):
    maasto.tee_lahteet({f"{i}_{j}": v for (i, j), v in rivit.items() if v}, JUURI, PAKETTI)
    nimet = set()
    for (i, j), l in esineet.items():
        ulos = ['<?xml version="1.0" encoding="utf-8"?>\n<FSData version="9.0">']
        for nimi, lat, lon, h, suunta, pitch in l:
            nimet.add(nimi)
            ulos.append(f'  <SceneryObject lat="{lat:.8f}" lon="{lon:.8f}" alt="{h:.3f}" pitch="{pitch:.4f}" bank="0.0" heading="{suunta:.3f}" '
                        f'imageComplexity="VERY_SPARSE" altitudeIsAgl="FALSE" snapToGround="FALSE" snapToNormal="FALSE">'
                        f'<LibraryObject name="{guid(nimi)}" scale="1.0"/></SceneryObject>')
        maasto.kirjoita(JUURI / "PackageSources" / "scene" / f"rata_{i}_{j}.xml", "\n".join(ulos) + "\n</FSData>\n")
    maar = JUURI / "PackageDefinitions" / f"{PAKETTI}.xml"
    t = maar.read_text(encoding="utf8").replace("Suomen radat: maanmuokkaus", "Suomen radat")
    kirjasto = ("        <AssetGroup Name=\"rata-kirjasto\">\n            <Type>ModelLib</Type>\n            <Flags>\n"
                "                <FSXCompatibility>false</FSXCompatibility>\n            </Flags>\n"
                "            <AssetDir>PackageSources\\modelLib\\</AssetDir>\n            <OutputDir>scenery\\rata\\</OutputDir>\n        </AssetGroup>\n")
    maar.write_text(t.replace("    </AssetGroups>", kirjasto + "    </AssetGroups>"), encoding="utf8")
    tied = KANSIO / "data" / "valtapalat.json"
    tied.write_text(json.dumps({n: guid(n) for n in sorted(nimet)}), encoding="utf8")
    return nimet


def main():
    sys.stdout.reconfigure(encoding="utf8", errors="replace", line_buffering=True)
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--alue", type=float, nargs=3, metavar=("LAT", "LON", "KM"))
    a.add_argument("--laske", action="store_true")
    arg = a.parse_args()
    if not arg.laske and simu_auki():
        sys.exit("Sulje ensin simu.")
    verkko = lataa_verkko(suomi.lataa_kaikki())
    korkeudet = Korkeudet(KANSIO / "data" / "korkeudet.sqlite")
    esineet, rivit, kiskot, tarkistus = laske(verkko, korkeudet, arg.alue)
    korkeudet.sulje()
    if not arg.alue:
        rivit.update(pihojen_puut(verkko))
    if KOE:
        esineet["koe", 0] = KOE
    nimet = kirjoita_lahteet(esineet, rivit)
    print(f"Rakennan {len(nimet)} palaa Blenderillä...")
    t = subprocess.run([BLENDER, "-b", "--factory-startup", "--python", str(KANSIO / "mallit" / "rakenna_palat.py")],
                       capture_output=True, text=True, encoding="utf8", errors="replace")
    if "VALMIS" not in t.stdout:
        sys.exit("Palojen rakentaminen epäonnistui:\n" + t.stdout[-1500:] + t.stderr[-1500:])
    uusi = TULOS.with_suffix(".uusi")
    with gzip.open(uusi, "wt", encoding="utf8") as f:
        json.dump(kiskot, f)
    (KANSIO / "data" / "valta_tarkistus.json").write_text(json.dumps({"pisteet": tarkistus}), encoding="utf8")
    if arg.laske:
        print("Lähteet ovat valmiina.")
        return
    if not maasto.asenna(JUURI, PAKETTI):
        sys.exit("Asennus ei onnistunut.")
    shutil.move(uusi, TULOS)
    print("Valmis.")


if __name__ == "__main__":
    main()
