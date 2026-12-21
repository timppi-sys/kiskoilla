"""Raideverkko: raiteiden haku ruutuina, vaihteiden yhdistäminen ja reitinhaku.

Paikka verkossa on (avain, s, suunta): raide, etäisyys sen alusta ja kulkusuunta +1/-1.
Reitti on lista paloja (avain, s0, s1); s1 < s0, kun raidetta kuljetaan takaperin.
"""
import bisect
import gzip
import heapq
import itertools
import json
import math
import time
import urllib.request
from pathlib import Path

from rata import API, MAX_IKA, Linja, metreina, viivat

RUUDUT = Path(__file__).parent / "data" / "ruudut"
RUUTU = (0.2, 0.4)         # astetta: noin 22 km x 22 km
KOSKETUS = 0.8             # m: näin lähellä olevat raiteet ovat kiinni toisissaan
KAANNOS = math.cos(math.radians(30))  # vaihteessa ei voi kääntyä jyrkemmin
SOLU = (0.001, 0.002)      # hakuruudukon solu, noin 110 m


def pyyda(url, aika=60, lahetys=None):
    """Palauttaa (json, palvelimen kellonaika tai None). lahetys: pyynnön sisältö (POST)."""
    otsikot = {"Accept-Encoding": "gzip", "Digitraffic-User": "kiskoilla"}
    if lahetys is not None:
        otsikot["Content-Type"] = "application/json"
    p = urllib.request.Request(url, None if lahetys is None else json.dumps(lahetys).encode(), otsikot)
    with urllib.request.urlopen(p, timeout=aika) as v:
        b = v.read()
        if v.headers.get("Content-Encoding") == "gzip":
            b = gzip.decompress(b)
        return json.loads(b), v.headers.get("Date")


def ruudut(lat, lon, sade_m):
    """Ruudut, jotka osuvat säteen sisään."""
    ky, kx = metreina(lat)
    a, b = sade_m / ky, sade_m / kx
    return [(i, j) for i in range(math.floor((lat - a) / RUUTU[0]), math.floor((lat + a) / RUUTU[0]) + 1)
            for j in range(math.floor((lon - b) / RUUTU[1]), math.floor((lon + b) / RUUTU[1]) + 1)]


KENTAT = ("tunniste", "nimi", "ylittavatRaiteet", "alittavatRaiteet", "paaraide", "sahkoistetty", "korkeus", "puoli")


def hae_ruutu(nimi, ruutu, kentat=KENTAT):
    """Infra-rajapinnan kohteet yhdestä ruudusta; tulos säilyy levyllä."""
    RUUDUT.mkdir(parents=True, exist_ok=True)
    tied = RUUDUT / f"{nimi}_v2_{ruutu[0]}_{ruutu[1]}.json"
    if tied.exists() and time.time() - tied.stat().st_mtime < MAX_IKA:
        return json.loads(tied.read_text(encoding="utf8"))
    la, lo = ruutu[0] * RUUTU[0], ruutu[1] * RUUTU[1]
    try:
        d, _ = pyyda(f"{API}/{nimi}.geojson?srsName=epsg:4326&bbox="
                     f"{la:.4f},{lo:.4f},{la + RUUTU[0]:.4f},{lo + RUUTU[1]:.4f}", 120)
    except OSError:
        if tied.exists():  # vanha tieto on parempi kuin ei mitään
            return json.loads(tied.read_text(encoding="utf8"))
        raise
    kohteet = [{"geometry": {"type": "MultiLineString", "coordinates": viivat(k)},
                "properties": {n: k["properties"].get(n) for n in kentat}} for k in d["features"]]
    tied.write_text(json.dumps(kohteet), encoding="utf8")
    return kohteet


KATE = 250.0  # m: tätä lyhyempi tunneli


def laajuus(kohde):
    """Kohteen päiden etäisyys metreinä."""
    p = [c for v in viivat(kohde) for c in v]
    lat, lon = [c[0] for c in p], [c[1] for c in p]  # (lat, lon)
    ky, kx = metreina(lat[0])
    return math.hypot((max(lat) - min(lat)) * ky, (max(lon) - min(lon)) * kx)


def hae_tunnukset(ruutu):
    """Raiteiden nimet ("IMT 605") yhdestä ruudusta: {tunniste: tunnus}. Tulos säilyy levyllä."""
    tied = RUUDUT / f"raidetunnukset_{ruutu[0]}_{ruutu[1]}.json"
    if tied.exists() and time.time() - tied.stat().st_mtime < MAX_IKA:
        return json.loads(tied.read_text(encoding="utf8"))
    la, lo = ruutu[0] * RUUTU[0], ruutu[1] * RUUTU[1]
    try:
        d, _ = pyyda(f"{API}/raiteet.geojson?srsName=epsg:4326&propertyName=tunniste,tunnus&bbox="
                     f"{la:.4f},{lo:.4f},{la + RUUTU[0]:.4f},{lo + RUUTU[1]:.4f}", 60)
    except OSError:  # ilman nimiä vaunut vain arvotaan
        return json.loads(tied.read_text(encoding="utf8")) if tied.exists() else {}
    t = {k["properties"]["tunniste"]: k["properties"].get("tunnus") or "" for k in d["features"]}
    RUUDUT.mkdir(parents=True, exist_ok=True)
    tied.write_text(json.dumps(t), encoding="utf8")
    return t


def lataa_verkko(lista):
    """Verkko annetuista ruuduista. Ruudun rajan ylittävä kohde tulee mukaan vain kerran."""
    kaikki = []
    for nimi in ("raiteet", "sillat", "tunnelit", "laiturit"):
        eri = {}
        for r in lista:
            for k in hae_ruutu(nimi, r):
                eri[k["properties"]["tunniste"]] = k
        kaikki.append(list(eri.values()))
    return Verkko(*kaikki)


class Verkko:
    def __init__(self, raiteet, sillat=(), tunnelit=(), laiturit=()):
        self.linjat, self.solut, self._rak = {}, {}, {}
        self.tiedot, self._laiturit = {}, {}  # raiteen tunniste -> ominaisuudet; solu -> laiturin pisteitä
        for k in laiturit:
            for v in viivat(k):
                linja = Linja([tuple(c[:2]) for c in v])
                for s in range(0, int(linja.pituus) + 5, 5):
                    q = linja.kohta(s)
                    self._laiturit.setdefault((math.floor(q[0] / SOLU[0]), math.floor(q[1] / SOLU[1])), []).append(q)
        for r in raiteet:
            self.tiedot[r["properties"]["tunniste"]] = r["properties"]
            for k, v in enumerate(viivat(r)):
                p = [tuple(c[:2]) for c in v]
                if len(p) > 1:
                    linja = Linja(p)
                    if linja.pituus > .5:
                        self.linjat[r["properties"]["tunniste"], k] = linja
        for avain, linja in self.linjat.items():
            self._indeksoi(avain, linja)
        self._rakenna_solmut()
        self.kohteet = {}
        for lista, tyyppi in ((sillat, "silta"), (tunnelit, "tunneli")):
            for k in lista:
                p = k["properties"]
                yli, ali = p.get("ylittavatRaiteet") or [], p.get("alittavatRaiteet") or []
                if tyyppi == "silta":
                    parit = [(o, "silta") for o in yli] + [(o, "ylikulku") for o in ali]
                else:
                    parit = [(o, "tunneli") for o in {*yli, *ali}]
                    if not parit:
                        osuu = {a[0] for v in viivat(k) for c in v for _, a, _ in self.lahella(c[:2], 8)}
                        parit = [(o, "tunneli") for o in osuu]
                for o, t in parit:
                    self.kohteet.setdefault(o, []).append((t, k))

    # -------------------------------------------------------------- haku
    def _indeksoi(self, avain, linja):
        for i in range(len(linja.p) - 1):
            a, b = linja.p[i], linja.p[i + 1]
            n = max(1, math.ceil((linja.s[i + 1] - linja.s[i]) / 50))
            for c in {(math.floor((a[0] + (b[0] - a[0]) * j / n) / SOLU[0]),
                       math.floor((a[1] + (b[1] - a[1]) * j / n) / SOLU[1])) for j in range(n + 1)}:
                self.solut.setdefault(c, []).append((avain, i))

    def lahella(self, q, sade):
        """Raiteet enintään säteen (alle 50 m) päässä: [(etäisyys, avain, s)] lähin ensin."""
        ky, kx = metreina(q[0])
        ci, cj = math.floor(q[0] / SOLU[0]), math.floor(q[1] / SOLU[1])
        paras, kaydyt = {}, set()
        for c in itertools.product((ci - 1, ci, ci + 1), (cj - 1, cj, cj + 1)):
            for pala in self.solut.get(c, ()):
                if pala in kaydyt:
                    continue
                kaydyt.add(pala)
                avain, i = pala
                linja = self.linjat[avain]
                a, b = linja.p[i], linja.p[i + 1]
                ax, ay = (a[1] - q[1]) * kx, (a[0] - q[0]) * ky
                dx, dy = (b[1] - a[1]) * kx, (b[0] - a[0]) * ky
                u = max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
                d = math.hypot(ax + u * dx, ay + u * dy)
                if d <= sade and d < paras.get(avain, (1e9,))[0]:
                    paras[avain] = (d, linja.s[i] + u * (linja.s[i + 1] - linja.s[i]))
        return sorted((d, a, s) for a, (d, s) in paras.items())

    def laiturilla(self, q, sade):
        ky, kx = metreina(q[0])
        ci, cj = math.floor(q[0] / SOLU[0]), math.floor(q[1] / SOLU[1])
        return any(math.hypot((p[0] - q[0]) * ky, (p[1] - q[1]) * kx) < sade
                   for c in itertools.product((ci - 1, ci, ci + 1), (cj - 1, cj, cj + 1)) for p in self._laiturit.get(c, ()))

    # -------------------------------------------------------------- solmut
    def _rakenna_solmut(self):
        paikat, leikkaukset = {}, {a: {} for a in self.linjat}  # avain -> {s: solmu}

        def solmu(q):
            ci, cj = round(q[0] * 1e5), round(q[1] * 5e4)
            for c in itertools.product((ci - 1, ci, ci + 1), (cj - 1, cj, cj + 1)):
                if c in paikat:
                    return paikat[c]
            paikat[ci, cj] = len(paikat)
            return paikat[ci, cj]
        for avain, linja in self.linjat.items():
            for s, q in ((0.0, linja.p[0]), (linja.pituus, linja.p[-1])):
                n = solmu(q)
                leikkaukset[avain][s] = n
                for _, toinen, st in self.lahella(q, KOSKETUS):
                    if toinen != avain and 1 < st < self.linjat[toinen].pituus - 1:
                        if n not in leikkaukset[toinen].values():
                            leikkaukset[toinen][st] = n
        self.jaot, self.jakosolmut, self.solmut = {}, {}, {}
        for avain, l in leikkaukset.items():
            ss = sorted(l)
            self.jaot[avain], self.jakosolmut[avain] = ss, [l[s] for s in ss]
            for i, s in enumerate(ss):
                for d in (1, -1):  # kaari lähtee solmusta suuntaan d
                    if 0 <= i + d < len(ss):
                        self.solmut.setdefault(l[s], []).append((avain, i, d, self.suunta(avain, s, d)))

    def suunta(self, avain, s, d):
        """Yksikkövektori (itä, pohjoinen) raiteella kohdassa s suuntaan d."""
        linja = self.linjat[avain]
        a, b = linja.kohta(s), linja.kohta(s + 8 * d)
        if a == b:
            a = linja.kohta(s - 8 * d)
        ky, kx = metreina(a[0])
        x, y = (b[1] - a[1]) * kx, (b[0] - a[0]) * ky
        h = math.hypot(x, y) or 1
        return x / h, y / h

    def _seuraava(self, avain, s, d):
        """Seuraavan solmun indeksi raiteen jaossa, tai None raiteen päässä."""
        ss = self.jaot[avain]
        i = bisect.bisect_right(ss, s + 1e-6) if d > 0 else bisect.bisect_left(ss, s - 1e-6) - 1
        return i if 0 <= i < len(ss) else None

    def _jatkot(self, avain, i, d):
        """Kaaret, joille solmusta voi jatkaa kääntymättä jyrkästi: (pistetulo, avain, i, d)."""
        tulo = self.suunta(avain, self.jaot[avain][i], -d)
        ulos = []
        for a, j, dd, v in self.solmut.get(self.jakosolmut[avain][i], ()):
            p = -(tulo[0] * v[0] + tulo[1] * v[1])
            if p > KAANNOS:
                ulos.append((p + (1e-4 if a == avain else 0), a, j, dd))
        return sorted(ulos, reverse=True)

    # -------------------------------------------------------------- reitit
    def reitti(self, alku, avain, s, raja):
        """Lyhin kuljettava reitti paikasta alku raiteen kohtaan s.

        Palauttaa (pituus, palat, saapumissuunta) tai None, jos reitti on yli rajan.
        """
        a0, s0, d0 = alku
        jono, nro, kaydyt = [(0.0, 0, a0, s0, d0, None)], itertools.count(1), set()
        while jono:
            m, _, a, sa, d, polku = heapq.heappop(jono)
            if a == "perillä":
                palat = []
                while polku:
                    pala, polku = polku
                    palat.append(pala)
                return m, palat[::-1], d
            if (a, round(sa, 1), d) in kaydyt:
                continue
            kaydyt.add((a, round(sa, 1), d))
            i = self._seuraava(a, sa, d)
            sb = self.jaot[a][i] if i is not None else sa
            if a == avain and (s - sa) * d >= 0 and (sb - s) * d >= -1e-6:
                mm = m + abs(s - sa)
                if mm <= raja:
                    heapq.heappush(jono, (mm, next(nro), "perillä", s, d, ((a, sa, s), polku)))
            if i is None or m + abs(sb - sa) > raja:
                continue
            for _, b, j, dd in self._jatkot(a, i, d):
                heapq.heappush(jono, (m + abs(sb - sa), next(nro), b, self.jaot[b][j], dd, ((a, sa, sb), polku)))
        return None

    def jatka(self, avain, s, d, matka):
        """Palat suorinta tietä eteenpäin; lyhyempi kuin matka, jos raide loppuu."""
        palat = []
        while matka > 0:
            i = self._seuraava(avain, s, d)
            if i is None:
                break
            sb = self.jaot[avain][i]
            if abs(sb - s) >= matka:
                palat.append((avain, s, s + d * matka))
                break
            palat.append((avain, s, sb))
            matka -= abs(sb - s)
            jatkot = self._jatkot(avain, i, d)
            if not jatkot:
                break
            _, avain, j, d = jatkot[0]
            s = self.jaot[avain][j]
        return palat

    def rakenteet(self, avain):
        """Raiteen sillat, ylikulut, tunnelit ja katteet: [(tyyppi, alku, loppu)].

        Kate on lyhyt tunneli: katettu asema tai kallio, joka peittää junan itsestään. Junaa ei siksi piiloteta siinä.
        """
        if avain not in self._rak:
            linja, ulos = self.linjat[avain], []
            for tyyppi, k in self.kohteet.get(avain[0], ()):
                ss = [s for v in viivat(k) for c in v for s, d in [linja.projisoi(c[:2])] if d < 6]
                if tyyppi == "tunneli" and laajuus(k) < KATE:
                    tyyppi = "kate"
                if len(ss) > 1 and max(ss) - min(ss) > .5:
                    ulos.append((tyyppi, min(ss), max(ss)))
            self._rak[avain] = ulos
        return self._rak[avain]


def yhdista(palat):
    """Liittää peräkkäiset saman raiteen palat ja pudottaa tyhjät."""
    ulos = []
    for a, s0, s1 in palat:
        if abs(s1 - s0) < 1e-6:
            continue
        if ulos and ulos[-1][0] == a and abs(ulos[-1][2] - s0) < .01 and (ulos[-1][2] - ulos[-1][1]) * (s1 - s0) > 0:
            ulos[-1] = (a, ulos[-1][1], s1)
        else:
            ulos.append((a, s0, s1))
    return ulos


def kaanna(palat):
    return [(a, s1, s0) for a, s0, s1 in reversed(palat)]
