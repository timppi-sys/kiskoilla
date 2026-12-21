"""Taustasäie: hakee junat Digitrafficista, sovittaa ne raiteille ja laskee korkeusprofiilit.

Pääsäie lukee vain valmiita, muuttumattomia tiloja (Liikenne.tilat) ja kirjoittaa mitatut korkeudet.
"""
import random
import shutil
import sqlite3
import threading
import time
import traceback
from collections import namedtuple
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

from aikataulut import Aikataulut
from katkot import Katkot
from rata import etaisyys
from seuranta import TASOITUSVARA, Seuranta, korkeuspisteet, laske_profiili
from verkko import hae_tunnukset, lataa_verkko, pyyda, ruudut

API = "https://rata.digitraffic.fi/api/v1"
NAYTTOVARA = 12.0     # s: näkyvä juna voi olla vielä tämän verran näyttöviivettäkin jäljessä
HAKUVALI = 5.0        # s: palvelin päivittää vastauksen 5 s välein
VANHA = 300.0         # s: tätä vanhempaa sijaintia ei näytetä
VANHA_KATKO = 600.0   # s: matkalla olevan junan viimeisin sijainti tai kulkutieto; harvaan ajetulla radalla väli on pitkä
MITTAUSSADE = 15000.0  # m koneesta: kauempaa ei mitata
MITATTAVA = .5        # näin suuri osa junan kohdasta pitää olla mitattu ennen näyttämistä

# malli = (nimi, maalaus), pituus puskimista puskimiin, telien väli, kulkeeko perä edellä
Vaunu = namedtuple("Vaunu", "malli pituus teli perä_edellä", defaults=(False,))
VETURI = Vaunu(("Juna Sr3 veturi", ""), 19.0, 9.5)
KERROSVAUNU = Vaunu(("Juna Ed kaksikerrosvaunu", ""), 26.4, 20.0)
OHJAUSVAUNU = Vaunu(("Juna Edo ohjausvaunu", ""), 26.4, 20.0)
SM3_PAA, SM3_VALI = Vaunu(("Juna Sm3 päätyvaunu", ""), 28.14, 19.0), Vaunu(("Juna Sm3 välivaunu", ""), 25.9, 19.0)
SM5_PAA, SM5_VALI = Vaunu(("Juna Sm5 päätyvaunu", ""), 20.6, 16.4), Vaunu(("Juna Sm5 välivaunu", ""), 17.0, 17.0)
SM7_PAA, SM7_VALI = Vaunu(("Juna Sm7 päätyvaunu", ""), 26.6, 18.7), Vaunu(("Juna Sm7 välivaunu", ""), 26.6, 18.7)
SM4, SM2 = Vaunu(("Juna Sm4 vaunu", ""), 27.2, 19.0), Vaunu(("Juna Sm2 vaunu", ""), 26.5, 19.0)
DM12 = Vaunu(("Juna Dm12 kiskobussi", ""), 25.2, 17.2)
SR1, SR2 = Vaunu(("Juna Sr1 veturi", ""), 18.96, 9.0), Vaunu(("Juna Sr2 veturi", ""), 19.02, 11.0)
DR19, DV12 = Vaunu(("Juna Dr19 veturi", ""), 18.0, 10.0), Vaunu(("Juna Dv12 veturi", ""), 14.0, 7.2)
MATKUSTAJAVAUNU = Vaunu(("Juna Eil matkustajavaunu", ""), 26.4, 19.0)
AUTOVAUNU = Vaunu(("Juna Gd autovaunu", ""), 31.6, 22.0)
PUUVAUNU = Vaunu(("Juna puutavaravaunu", ""), 20.2, 14.2)
SAILIOVAUNU = Vaunu(("Juna säiliövaunu", ""), 14.4, 9.2)
KONTTIVAUNUT = [Vaunu((f"Juna konttivaunu {x}", ""), 19.74, 14.2) for x in "AB"]
KATEVAUNU = Vaunu(("Juna katettu tavaravaunu", ""), 23.0, 16.6)
AVOVAUNU = Vaunu(("Juna avovaunu", ""), 14.0, 9.0)
TAVARAVAUNUJA = (20, 30)  # tavarajunan pituus arvotaan tältä väliltä
PUUVAUNUJA = (25, 25, 25, 25, 25, 25, 25, 23, 24, 26)  # raakapuujunassa on tyypillisesti 25 vaunua

Tila = namedtuple("Tila", "nimi juna reitti profiili valmis etaisyys")


def perin(v):
    return v._replace(perä_edellä=True)


# moottorijunien yksiköt; tyypit, joista ei ole omaa mallia, käyttävät lähintä sukulaista
YKSIKOT = {"Sm3": [SM3_PAA] + [SM3_VALI] * 4 + [perin(SM3_PAA)],
           "Sm5": [SM5_PAA, SM5_VALI, SM5_VALI, perin(SM5_PAA)],
           "Sm7": [SM7_PAA, SM7_VALI, SM7_VALI, perin(SM7_PAA)],
           "Sm4": [SM4, perin(SM4)], "Sm2": [SM2, perin(SM2)], "Dm12": [DM12]}
YKSIKOT.update({"Sm1": YKSIKOT["Sm2"], "Dm7": YKSIKOT["Dm12"],
                "Sm6": [SM3_PAA] + [SM3_VALI] * 5 + [perin(SM3_PAA)]})
VETURIT = {"Sr1": SR1, "Sr2": SR2, "Sr3": VETURI, "Dv12": DV12, "Dr19": DR19, "Dr16": DR19, "Dr18": DR19}


def matkustajavaunu(tyyppi):
    """Vaunutyypin malli: kaksikerroksiset, autovaunut ja loput yksikerroksisina."""
    if tyyppi == "Edo":
        return OHJAUSVAUNU
    if tyyppi.startswith(("Ed", "CEd", "ERd")):
        return KERROSVAUNU
    return AUTOVAUNU if tyyppi.startswith("G") else MATKUSTAJAVAUNU


def vaunut_arvo(r):
    """Tavaravaunulajit: nimi -> funktio, joka palauttaa yhden vaunun."""
    return {"puu": lambda: PUUVAUNU, "kontti": lambda: r.choice(KONTTIVAUNUT), "säiliö": lambda: SAILIOVAUNU,
            "kate": lambda: KATEVAUNU, "avo": lambda: AVOVAUNU}


def tavarajuna(siemen, sahko=None):
    """Arvottu tavarajuna. Sama siemen antaa aina saman junan, joten juna ei muutu ohjelman käynnistyessä uudelleen.

    sahko: onko reitti sähköistetty (None = ei tiedossa).
    """
    r = random.Random(siemen)
    n = r.randint(*TAVARAVAUNUJA)
    laji = r.choices(("puu", "kontti", "säiliö", "kate", "avo", "seka"), (30, 18, 12, 12, 10, 18))[0]
    if laji == "puu":
        n = random.Random(f"{siemen}/puu").choice(PUUVAUNUJA)  # oma arvonta, jotta muu juna ei muutu
    arvo = vaunut_arvo(r)
    if laji == "seka":  # sekajunassa samanlaiset vaunut kulkevat muutaman ryhmissä
        vaunut = []
        while len(vaunut) < n:
            tee = arvo[r.choice(list(arvo))]
            vaunut += [tee() for _ in range(r.randint(2, 5))]
        vaunut = vaunut[:n]
    else:
        vaunut = [arvo[laji]() for _ in range(n)]
    veturit = r.choices(([VETURI], [SR1], [SR1, SR1], [DR19], [DV12, DV12]), {None: (35, 20, 10, 20, 15), True: (45, 25, 15, 10, 5), False: (0, 0, 0, 55, 45)}[sahko])[0]
    return veturit + vaunut


def juna_ilman_tietoa(laji, siemen, sahko=None):
    """Juna, jonka kokoonpanoa ei julkaista."""
    r = random.Random(siemen)
    if laji == "Cargo":
        return tavarajuna(siemen, sahko)
    if laji == "Commuter":
        return list(YKSIKOT["Sm5"])
    if laji == "Long-distance":
        return [SR2] + [KERROSVAUNU] * 4 + [perin(OHJAUSVAUNU)]
    if laji == "Locomotive":
        return [r.choice((DR19, DV12) if sahko is False else (VETURI, SR1, SR2, DR19, DV12))]
    return [r.choice((DR19, DV12))]  # vaihtotyöt ja ratatyöt


def kaannettyna(juna):
    """Sama juna lähdössä toiseen suuntaan: perästä tulee keula."""
    return [v._replace(perä_edellä=not v.perä_edellä) for v in reversed(juna)]


def siirtojuna(tyyppi, siemen):
    """Siirtoajo, jonka matkustajajunaa ei löydy: SAA on kaukojunan ja W lähijunan tyhjä kalusto."""
    r = random.Random(siemen)
    if tyyppi == "SAA":
        return r.choice((list(YKSIKOT["Sm3"]), kaannettyna([SR2] + [KERROSVAUNU] * 4 + [perin(OHJAUSVAUNU)])))
    return list(YKSIKOT[r.choice(("Sm5", "Sm5", "Sm4"))]) if tyyppi == "W" else None


def osuus_nyt(kokoonpano, nyt):
    """Kokoonpano voi vaihtua matkalla; palauttaa sen osuuden, jolla juna on nyt."""
    osat = kokoonpano.get("journeySections") or []
    for o in osat:
        loppu = (o.get("endTimeTableRow") or {}).get("scheduledTime")
        if loppu and aika(loppu) + 900 > nyt:
            return o
    return osat[-1] if osat else None


def juna_kokoonpanosta(osuus, laji=None, siemen="", sahko=None):
    """Simun mallit junan keulasta perään."""
    vet, vaunut = (osuus.get("locomotives") or [], osuus.get("wagons") or []) if osuus else ([], [])
    if not vet and not vaunut:
        return juna_ilman_tietoa(laji, siemen, sahko)
    moottori = any(v["locomotiveType"] in YKSIKOT for v in vet)
    osat = []
    for v in vet:
        tyyppi = v["locomotiveType"]
        oletus = YKSIKOT["Sm5"] if tyyppi.startswith("Sm") else YKSIKOT["Dm12"] if tyyppi.startswith("Dm") else \
            [DR19 if tyyppi.startswith("D") else VETURI]
        osat.append((v.get("location", 0), YKSIKOT.get(tyyppi) or ([VETURIT[tyyppi]] if tyyppi in VETURIT else oletus)))
    for w in vaunut:
        tyyppi = w.get("wagonType") or ""
        if tyyppi in YKSIKOT:  # moottorijunan vaunut ovat jo mukana yksikössä, paitsi hinattavana
            if moottori or (tyyppi in ("Sm3", "Sm6") and any(x[1] is YKSIKOT[tyyppi] for x in osat)):
                continue
            osat.append((w.get("location", 99), YKSIKOT[tyyppi]))
        else:
            osat.append((w.get("location", 99), [matkustajavaunu(tyyppi)]))
    juna = [v for _, yksikko in sorted(osat, key=lambda x: x[0]) for v in yksikko]
    # ohjausvaunun ohjaamo osoittaa aina junasta ulospäin
    return [perin(v) if v is OHJAUSVAUNU and i > 0 else v for i, v in enumerate(juna)]


def aika(x):
    return datetime.fromisoformat(x.replace("Z", "+00:00")).timestamp()


def harvenna(historia, matka=3000.0, enintaan=80):
    """Viimeiset sijainnit, joista selviää kulkusuunta ja junan alla oleva reitti."""
    ulos, kuljettu = [], 0.0
    for h in sorted(historia, key=lambda x: x["timestamp"], reverse=True):
        lo, la = h["location"]["coordinates"]
        p = (aika(h["timestamp"]), (la, lo), h["speed"] / 3.6)
        if ulos:
            d = etaisyys(ulos[-1][1], p[1])
            if d < 25:
                continue
            kuljettu += d
            if ulos[0][0] - p[0] > 3600:
                break
        ulos.append(p)
        if kuljettu > matka or len(ulos) >= enintaan:
            break
    return ulos[::-1]


class Korkeudet:
    """Mitatut maanpinnan korkeudet raiteiden kiinteissä pisteissä; säilyvät levyllä."""

    def __init__(self, tiedosto):
        Path(tiedosto).parent.mkdir(exist_ok=True)
        pohja = Path(tiedosto).with_name("korkeudet_pohja.sqlite")  # julkaisun mukana tulevat valmiit mittaukset
        if pohja.exists() and not Path(tiedosto).exists():
            shutil.copy(pohja, tiedosto)
        self.db = sqlite3.connect(tiedosto, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS maa (raide TEXT, osa INT, i INT, h REAL, matka REAL, "
                        "PRIMARY KEY (raide, osa, i))")
        # pisteet, jotka on mitattu aivan läheltä (ratapiha.py); kaukaa mitattu maasto on simussa karkeampi
        self.db.execute("CREATE TABLE IF NOT EXISTS tarkka (raide TEXT, osa INT, i INT, PRIMARY KEY (raide, osa, i))")
        self.tarkat = set(self.db.execute("SELECT raide, osa, i FROM tarkka"))
        self.lukko = threading.Lock()
        self.muisti, self.uudet, self.uudet_tarkat = {}, [], []
        self.kiskot = {}  # (raide, osa) -> {i: mallinnetun kiskon korkeus}

    def raide(self, avain):
        if avain not in self.muisti:
            with self.lukko:
                rivit = self.db.execute("SELECT i, h FROM maa WHERE raide=? AND osa=?", avain).fetchall()
            self.muisti.setdefault(avain, dict(rivit))
        return self.muisti[avain]

    def hae(self, avain, i):
        h = self.raide(avain).get(i)
        return h if h is not None else self.valmis(avain, i)  # asennetun radan korkeus tiedetään mittaamatta

    def valmis(self, avain, i):
        return self.kiskot.get(avain, {}).get(i)

    def aseta(self, avain, i, h, matka, tarkka=False):
        self.raide(avain)[i] = h
        self.uudet.append((*avain, i, h, matka))
        if tarkka:
            self.tarkat.add((*avain, i))
            self.uudet_tarkat.append((*avain, i))

    def tallenna(self):
        if self.uudet:
            rivit, self.uudet = self.uudet, []
            with self.lukko:
                self.db.executemany("INSERT OR REPLACE INTO maa VALUES (?,?,?,?,?)", rivit)
                self.db.executemany("INSERT OR REPLACE INTO tarkka VALUES (?,?,?)", self.uudet_tarkat)
                self.uudet_tarkat = []
                self.db.commit()

    def sulje(self):
        self.tallenna()
        self.db.close()


class Seurattu:
    def __init__(self, verkko):
        self.seuranta = Seuranta(verkko)
        self.juna, self.nimi = None, "?"
        self.viimeinen = None
        self.kulku_t = self.aikataulu_t = -1e18  # milloin katkon aikana on viimeksi haettu kulkutiedot ja aikataulu
        self.laskettu = None  # milloin ja mistä profiili on laskettu


class Liikenne:
    def __init__(self, korkeudet, sade, enintaan, loki=print, hae=pyyda, kello=time.time, seisojat=None, sillat=None, keksityt=None):
        self.seisojat, self.sillat, self.keksityt = seisojat, sillat, keksityt
        self.korkeudet, self.sade, self.enintaan, self.loki = korkeudet, sade, enintaan, loki
        self.hae, self.kello = hae, kello
        self.aikataulut = Aikataulut(hae)
        self.katkot = Katkot(hae, self.aikataulut)
        if seisojat:
            seisojat.aikataulut = self.aikataulut
        self.kayttaja = None        # (lat, lon), pääsäie päivittää
        self.viive = 0.0            # s: junat näytetään näin paljon myöhässä, joten niiden korkeuksia tarvitaan takaakin
        self.tilat = {}             # avain -> Tila
        self.mitattavat = []        # [(avain, i, lat, lon)] kiireisin ensin
        self.ero = 0.0              # palvelimen kello - oma kello
        self.suomessa = 0
        self._seuratut, self._verkko, self._ruudut = {}, None, None
        self._kokoonpanot, self._kokoonpanot_t = {}, {}
        self._virhe = None
        self._seis = threading.Event()
        self._saie = threading.Thread(target=self._aja, daemon=True)

    def aloita(self):
        self._saie.start()

    def lopeta(self):
        self._seis.set()
        self._saie.join(5)

    def nyt(self):
        return self.kello() + self.ero

    def _aja(self):
        while not self._seis.is_set():
            alku = time.monotonic()
            if self.kayttaja:
                try:
                    self.kierros()
                    if self._virhe:
                        self.loki("  Yhteys junadataan palautui")
                    self._virhe = None
                except OSError as e:
                    if str(e) != self._virhe:
                        self.loki(f"  Junadatan haku ei onnistu ({e}), yritän uudelleen")
                    self._virhe = str(e)
                except Exception:
                    self.loki("  Virhe taustasäikeessä:\n" + traceback.format_exc())
                    self._seis.wait(10)
            # profiilit lasketaan hakujen välissäkin, kun uusia korkeuksia valmistuu
            while not self._seis.is_set() and time.monotonic() - alku < (HAKUVALI if self.kayttaja else .5):
                self._seis.wait(1.5 if self.kayttaja else .2)
                if self._verkko:
                    try:
                        self.laske()
                    except Exception:
                        self.loki("  Virhe profiilissa:\n" + traceback.format_exc())
                        self._seis.wait(5)

    # -------------------------------------------------------------- yksi haku
    def kierros(self):
        q = self.kayttaja
        self._paivita_verkko(q)
        junat, paivays = self.hae(f"{API}/train-locations/latest/")
        if paivays:
            uusi = parsedate_to_datetime(paivays).timestamp() - self.kello()
            self.ero = uusi if abs(uusi - self.ero) > 3 else self.ero  # ohittaa vastausviiveen heiton
        nyt = self.nyt()
        self.suomessa = len(junat)
        if self.keksityt:
            junat = [*junat, *self.keksityt.sijainnit(nyt, junat)]
        lahella = []
        for x in junat:
            lo, la = x["location"]["coordinates"]
            d, t = etaisyys(q, (la, lo)), aika(x["timestamp"])
            if d < self.sade + 4000 and nyt - t < VANHA:
                lahella.append((d, (x["departureDate"], x["trainNumber"]), (t, (la, lo), x["speed"] / 3.6)))
        lahella.sort(key=lambda r: r[0])
        nahdyt = set()
        for sija, (d, avain, (t, p, v)) in enumerate(lahella):
            if sija >= self.enintaan + 4 and (avain not in self._seuratut or sija >= 2 * self.enintaan + 10):
                continue
            nahdyt.add(avain)
            s = self._seuratut.get(avain)
            if s is None:
                s = self._uusi(avain)
                if s is None:
                    continue
                self._seuratut[avain] = s
            s.seuranta.lisaa(t, p, v)
            if t >= s.viimeinen[0]:
                s.viimeinen = (t, p, d)
        self._katkot(nyt)
        for avain in list(self._seuratut):
            s = self._seuratut[avain]
            if avain not in nahdyt and (nyt - s.viimeinen[0] > (VANHA_KATKO if s.seuranta.ohje else VANHA) or etaisyys(q, s.viimeinen[1]) > self.sade + 5000
                                        or len(lahella) >= 2 * self.enintaan + 10):
                del self._seuratut[avain]
        self.laske()

    def _katkot(self, nyt):
        """Junat, joiden GPS ei kuulu, kulkevat radan omien laitteiden tiedoilla."""
        for avain, s in self._seuratut.items():
            if self.keksityt and self.keksityt.oma(avain[1]):
                continue
            try:
                ennen = s.seuranta.t
                self.katkot.paikkaa(s, avain, nyt)
                if s.seuranta.t > ennen:
                    s.viimeinen = (s.seuranta.t, s.seuranta.edellinen[1], s.viimeinen[2])
            except (OSError, ValueError, KeyError, IndexError, TypeError):
                pass  # tietoa ei saatu: juna jatkaa ennusteella

    def _paivita_verkko(self, q):
        tarvitaan = set(ruudut(*q, self.sade + 5000))
        if self._ruudut is not None and tarvitaan <= self._ruudut:
            return
        self.loki("  Haen alueen raiteet...")
        verkko = lataa_verkko(sorted(set(ruudut(*q, self.sade + 12000))))
        if self.seisojat:
            self.seisojat.tunnukset = {k: v for r in ruudut(*q, self.seisojat.sade + 3000) for k, v in hae_tunnukset(r).items()}
        self._ruudut = set(ruudut(*q, self.sade + 12000))
        self._verkko = verkko
        for s in self._seuratut.values():
            s.seuranta.vaihda_verkko(verkko)
        self.loki(f"  Raiteita alueella {len(verkko.linjat)}")

    def _uusi(self, avain):
        paiva, nro = avain
        s = Seurattu(self._verkko)
        if self.keksityt and self.keksityt.oma(nro):
            for p in harvenna(self.keksityt.historia(nro, self.nyt())):
                s.seuranta.lisaa(*p, historia=True)
            s.nimi, s.juna, s.viimeinen = f"keksitty säiliöjuna {nro}", self.keksityt.juna(nro, paiva), (0, (0, 0), 0)
            return s
        k = self._kokoonpano(paiva, nro)
        laji, tyyppi = (k.get("trainCategory"), k.get("trainType")) if k else self._laji(paiva, nro)
        s.nimi = f"{tyyppi or 'juna'} {nro}"
        try:
            historia, _ = self.hae(f"{API}/train-locations/{paiva}/{nro}")
            for p in harvenna(historia):
                s.seuranta.lisaa(*p, historia=True)
        except (OSError, ValueError):
            pass  # ilman historiaa suunta selviää, kun juna liikkuu
        s.juna = self._siirtoajo(paiva, nro, tyyppi) if not k and tyyppi in ("SAA", "W", "VEV") else None
        if not s.juna:
            s.juna = juna_kokoonpanosta(osuus_nyt(k, self.nyt()) if k else None, laji, f"{paiva}/{nro}", self._sahkoinen(s))
        s.viimeinen = (0, (0, 0), 0)
        return s

    def _siirtoajo(self, paiva, nro, tyyppi):
        """Helsingin ja Ilmalan välillä siirrettävä juna on sama, joka saapui samalle raiteelle tai lähtee siltä."""
        try:
            pari = self.aikataulut.pari(paiva, nro, self.nyt())
            k = self._kokoonpano(pari.paiva, pari.nro) if pari else None
            osat = (k or {}).get("journeySections")
            if osat:
                return kaannettyna(juna_kokoonpanosta(osat[-1 if pari.saapuva else 0]))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return siirtojuna(tyyppi, f"{paiva}/{nro}")

    def _sahkoinen(self, s):
        """Onko junan lähireitin jokainen pidempi raide sähköistetty?"""
        r = s.seuranta.reitti(300)
        tiedot = [self._verkko.tiedot.get(a[0], {}).get("sahkoistetty") for a, x, y in (r.palat if r else []) if abs(y - x) > 100]
        return None if not tiedot or None in tiedot else all(tiedot)

    def _kokoonpano(self, paiva, nro):
        if self.nyt() - self._kokoonpanot_t.get(paiva, 0) > 900:
            self._kokoonpanot_t[paiva] = self.nyt()
            d, _ = self.hae(f"{API}/compositions/{paiva}")
            for x in d if isinstance(d, list) else [d]:
                self._kokoonpanot[paiva, x["trainNumber"]] = x
        return self._kokoonpanot.get((paiva, nro))

    def _laji(self, paiva, nro):
        try:
            d, _ = self.hae(f"{API}/trains/{paiva}/{nro}")
            return (d[0].get("trainCategory"), d[0].get("trainType")) if d else (None, None)
        except (OSError, ValueError):
            return None, None

    # -------------------------------------------------------------- profiilit
    def laske(self):
        nyt, q = self.nyt(), self.kayttaja
        tilat, jono, liikkuvat = {}, [], []
        for avain, s in list(self._seuratut.items()):
            pituus = sum(v.pituus for v in s.juna)
            r = s.seuranta.reitti(pituus)
            if r is None or len(r.S) < 2:
                continue
            S, v = r.keula(nyt)
            d = etaisyys(q, r.kohta(S))
            taka = min(S, r.keula(nyt - self.viive - NAYTTOVARA)[0]) - pituus  # simussa näkyvän junan perä
            liikkuvat.append((r, taka - 40, S + v * 30 + 40))
            pr, osuus = laske_profiili(r, taka - TASOITUSVARA, S + v * 40 + TASOITUSVARA, self.korkeudet.hae,
                                        self.korkeudet.valmis)
            # juna näytetään vasta, kun rata sen kohdalla on mitattu
            lahi = [self.korkeudet.hae(a, i) is not None for P, a, i in korkeuspisteet(r, taka - 100, S + v * 15 + 100)]
            mitattu = sum(lahi) / len(lahi) if lahi else 1.0
            vanha = self.tilat.get(avain)
            valmis = pr is not None and (mitattu >= MITATTAVA or bool(vanha and vanha.valmis and mitattu > .3))
            tilat[avain] = Tila(s.nimi, s.juna, r, pr, valmis, d)
            if d < MITTAUSSADE:
                for P, a, i in korkeuspisteet(r, taka - TASOITUSVARA, S + v * 90 + TASOITUSVARA):
                    if self.korkeudet.hae(a, i) is None:
                        # ensin junan kohta ja joka toinen piste, lähimmät junat edellä
                        kaukana = max(0, taka - P, P - S) / 1000
                        jono.append((d / 4000 + 2 * kaukana + (3 if i % 2 else 0), a, i, r.kohta(P)))
        if self.seisojat:
            if self._verkko:
                self.seisojat.paivita(q, self._verkko)
            self.seisojat.varaa(liikkuvat, self._seuratut)
            jono += [(50 + k * 1e-3, a, i, p) for k, (a, i, p) in enumerate(self.seisojat.laske(q)[:600])]
        if self.sillat:
            if self._verkko:
                self.sillat.paivita(q, self._verkko)
            jono += [(40 + k * 1e-3, a, i, p) for k, (a, i, p) in enumerate(self.sillat.laske(q)[:600])]
        jono.sort(key=lambda x: x[0])
        nahty, mitattavat = set(), []
        for _, a, i, p in jono[:600]:
            if (a, i) not in nahty:
                nahty.add((a, i))
                mitattavat.append((a, i, p[0], p[1]))
        self.tilat, self.mitattavat = tilat, mitattavat
        self.korkeudet.tallenna()
