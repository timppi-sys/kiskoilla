"""Onko maassa lunta? Simun oma tieto ensin, muuten Ilmatieteen laitoksen lumensyvyyshavainnot."""
import datetime
import math
import re
import subprocess
import threading
import time

from rata import etaisyys

LUMISADE = 8           # AMBIENT PRECIP STATE
LUMIPINTA = (3, 8)     # SURFACE CONDITION
VAHINTAAN = 2.0        # cm
KAUKANA = 80000.0      # m: tätä kauempaa havaintoa ei käytetä


def hae_havainnot(lat, lon):
    """[(lat, lon, cm)]: asemien viimeisin lumensyvyys. Windowsin curl, koska Python ei tunne palvelimen varmennetta."""
    la, lo = round(lat * 2) / 2, round(lon * 2) / 2
    alku = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=3)
    u = ("https://opendata.fmi.fi/wfs?service=WFS&version=2.0.0&request=getFeature"
         "&storedquery_id=fmi::observations::weather::simple&parameters=snow_aws&timestep=60&maxlocations=60"
         f"&bbox={lo - 2},{la - 1},{lo + 2},{la + 1}&starttime={alku:%Y-%m-%dT%H:00:00Z}")
    t = subprocess.run(["curl.exe", "-sS", "--max-time", "40", u], capture_output=True, creationflags=0x08000000)
    if t.returncode:
        raise OSError("Lumihavaintoja ei saatu")
    return pura(t.stdout.decode("utf8", "replace"))


def pura(x):
    viimeisin = {}
    for a, b, arvo in re.findall(r"<gml:pos>\s*([\d.]+) ([\d.]+)\s*</gml:pos>.*?<BsWfs:ParameterValue>(.*?)</", x, re.S):
        if arvo != "NaN":
            viimeisin[float(a), float(b)] = max(0.0, float(arvo))  # -1 = ei lunta
    return [(a, b, cm) for (a, b), cm in viimeisin.items()]


def syvyys(q, havainnot):
    """Lähimpien kolmen aseman etäisyydellä painotettu lumensyvyys tai None."""
    lahella = sorted((etaisyys(q, h[:2]), h[2]) for h in havainnot)[:3]
    lahella = [(d, cm) for d, cm in lahella if d < KAUKANA]
    if not lahella:
        return None
    w = [1 / (d + 2000) for d, _ in lahella]
    return sum(a * cm for a, (_, cm) in zip(w, lahella)) / sum(w)


class Lumitila:
    """valinta: "auto", "on" tai "ei"."""

    def __init__(self, valinta="auto", loki=print, hae=hae_havainnot, tanaan=datetime.date.today):
        self.valinta, self.loki, self.hae, self.tanaan = valinta, loki, hae, tanaan
        self.havainnot, self.paikka, self.haettu, self.tyossa = [], None, -math.inf, False
        self.simusta, self.tama_paiva = False, True
        self.lunta, self.syy = valinta == "on", ""

    def simu(self, arvot):
        """arvot: (sateen tila, pinnan kunto, kuukausi, päivä) simusta."""
        sade, pinta, kk, pv = (round(v) for v in arvot)
        self.simusta = bool(sade & LUMISADE) or pinta in LUMIPINTA
        try:
            t = self.tanaan()
            self.tama_paiva = min(abs((datetime.date(t.year + v, kk, pv) - t).days) for v in (-1, 0, 1)) <= 3
        except ValueError:
            self.tama_paiva = True

    def _nouda(self, q):
        try:
            self.havainnot = self.hae(*q)
        except (OSError, subprocess.SubprocessError):
            pass  # vanhat havainnot jäävät voimaan
        self.tyossa = False

    def paivita(self, q, nyt=None):
        """Kutsutaan noin sekunnin välein. Palauttaa, nostattavatko junat lunta."""
        if self.valinta != "auto":
            return self.lunta
        nyt = time.monotonic() if nyt is None else nyt
        if not self.tyossa and (nyt - self.haettu > 1800 or etaisyys(q, self.paikka) > 40000):
            self.tyossa, self.haettu, self.paikka = True, nyt, q
            threading.Thread(target=self._nouda, args=(q,), daemon=True).start()
        cm = syvyys(q, self.havainnot) if self.tama_paiva else None
        raja = VAHINTAAN * (.6 if self.lunta else 1)  # ei räpsy rajan tuntumassa
        lunta = self.simusta or (cm is not None and cm >= raja)
        syy = "simun mukaan" if self.simusta else f"Ilmatieteen laitoksen mukaan {cm:.0f} cm" if lunta else ""
        if lunta != self.lunta:
            self.loki(f"  Maassa on lunta ({syy}), joten nopeat junat nostattavat lumipöllyn" if lunta else "  Maassa ei ole lunta, ei lumipöllyä")
        self.lunta, self.syy = lunta, syy
        return lunta
