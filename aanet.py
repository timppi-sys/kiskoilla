"""Junien äänet kuulijan (oman koneen) paikasta laskettuna.

Simu ei hyväksy omia ääniä malleihin ilman Wwise-työkaluja, joten äänet tehdään ja soitetaan täällä.
Ne kuuluvat Windowsin oletuslaitteesta simun äänten päälle.
"""
import ctypes as C
import math
import random
import threading
import time
import warnings
from array import array
from pathlib import Path

warnings.filterwarnings("ignore", category=DeprecationWarning)
try:
    import audioop
except ImportError:  # poistettu Python 3.13:sta
    audioop = None

HZ = 22050
PALA = 882            # näytettä = 40 ms
PALOJA = 5            # jonossa, eli viive on noin 0,2 s
KUULUU = 1800.0       # m
LAHIN = 22.0          # m: tätä lähempänä ääni ei enää voimistu
AANIA = 5             # lähimmät junat
KANSIO = Path(__file__).parent / "data" / "aanet"


# ------------------------------------------------------------------ äänten teko
def _suodin(x, alaraja, ylaraja):
    """Kaistanpäästö kahdella yksinkertaisella suotimella."""
    a, b = 1 - math.exp(-2 * math.pi * ylaraja / HZ), 1 - math.exp(-2 * math.pi * alaraja / HZ)
    l1 = l2 = h = 0.0
    ulos = []
    for v in x:
        l1 += a * (v - l1)
        l2 += a * (l1 - l2)
        h += b * (l2 - h)
        ulos.append(l2 - h)
    return ulos


def _taso(x, rms):
    k = rms / (math.sqrt(sum(v * v for v in x) / len(x)) or 1)
    return [v * k for v in x]


def _silmukka(x, n):
    """Tekee alusta ja lopusta saumattoman; x on näytteen verran pidempi kuin n."""
    m = len(x) - n
    return [x[i] * math.sqrt(i / m) + x[n + i] * math.sqrt(1 - i / m) if i < m else x[i] for i in range(n)]


def tee_aani(laji):
    """Saumattomasti toistuva ääni: vierinta, diesel tai sahko."""
    r = random.Random(laji)
    n, m = 4 * HZ, HZ // 4
    kohina = [r.uniform(-1, 1) for _ in range(n + m)]
    if laji == "vierinta":
        a, b = _taso(_suodin(kohina, 45, 260), 1.0), _taso(_suodin(kohina, 500, 2600), .38)
        x = _silmukka([p + q for p, q in zip(a, b)], n)
        for k in range(8):  # telien kolahdukset pareittain
            for d, voima in ((0, 1.0), (.085, .8)):
                i0 = int((k * .5 + d + r.uniform(0, .02)) * HZ)
                for i in range(int(.07 * HZ)):
                    x[(i0 + i) % n] += 1.5 * voima * math.exp(-i / (.014 * HZ)) * math.sin(2 * math.pi * 115 * i / HZ)
    elif laji == "diesel":
        # kaikki jaksot mahtuvat silmukkaan tasan
        savel = [sum(math.sin(2 * math.pi * f * i / HZ + p) * v for f, v, p in
                     ((36, 1, 0), (72, .9, 1), (108, .5, 2), (144, .45, .5), (216, .25, 3), (18, .5, 1)))
                 * (1 + .25 * math.sin(2 * math.pi * 9 * i / HZ)) for i in range(n)]
        x = [p + q for p, q in zip(_taso(savel, 1.0), _silmukka(_taso(_suodin(kohina, 120, 1500), .45), n))]
    else:
        savel = [sum(math.sin(2 * math.pi * f * i / HZ) * v for f, v in ((100, 1), (200, .5), (300, .25), (600, .12))) for i in range(n)]
        x = [p + q for p, q in zip(_taso(savel, .5), _silmukka(_taso(_suodin(kohina, 300, 2200), .8), n))]
    k = 9000 / math.sqrt(sum(v * v for v in x) / n)
    return array("h", [max(-32000, min(32000, int(v * k))) for v in x]).tobytes()


def lataa_aani(laji):
    tied = KANSIO / f"{laji}_1.raw"
    if not tied.exists():
        KANSIO.mkdir(parents=True, exist_ok=True)
        tied.write_bytes(tee_aani(laji))
    return tied.read_bytes()


# ------------------------------------------------------------------ voimakkuudet
def voimakkuudet(d, nopeus, diesel):
    """(vierintä, veturi) välillä 0..1, kun etäisyys on d metriä ja nopeus m/s."""
    if d > KUULUU:
        return 0.0, 0.0
    vaimennus = (LAHIN / max(d, LAHIN)) ** 1.05 * (1 - d / KUULUU)
    v = min(nopeus / 33.0, 1.3)
    return min(1.0, .95 * v ** 1.2) * vaimennus, (.55 + .25 * min(v, 1) if diesel else .16 + .2 * min(v, 1)) * vaimennus


class Lahde:
    """Yhden junan soiva ääni."""

    def __init__(self):
        self.kohdat, self.tilat, self.tasot = [random.randrange(2 * HZ), random.randrange(2 * HZ)], [None, None], [[0.0, 0.0], [0.0, 0.0]]
        self.tavoite = (0.0, 0.0, 0.0, 1.0, False)  # vierintä, veturi, suunta -1..1, sävelkorkeus, diesel

    def soita(self, aanet):
        vier, vet, pan, korkeus, diesel = self.tavoite
        ulos = b"\0" * (PALA * 4)
        for k, (laji, voima, nopeus) in enumerate((("vierinta", vier, korkeus), ("diesel" if diesel else "sahko", vet, 1 + (korkeus - 1) * .5))):
            kulma = (pan * .8 + 1) * math.pi / 4
            kohde = voima * math.cos(kulma), voima * math.sin(kulma)
            taso = self.tasot[k]
            if max(*taso, *kohde) < .0004:
                self.tasot[k] = [0.0, 0.0]
                continue
            data = aanet[laji]
            tarve = int(PALA * nopeus) + 8
            i = self.kohdat[k] * 2
            pala = data[i:i + tarve * 2]
            if len(pala) < tarve * 2:
                pala += data[:tarve * 2 - len(pala)]
            self.kohdat[k] = (self.kohdat[k] + int(PALA * nopeus)) % (len(data) // 2)
            lahto = max(2000, int(HZ * nopeus))
            pala, _ = audioop.ratecv(pala, 2, 1, lahto, HZ, None)
            pala = pala[:PALA * 2].ljust(PALA * 2, b"\0")
            osat, n = [], PALA // 6
            for j in range(6):  # taso muuttuu pienin askelin, ettei ääni napsu
                for s in (0, 1):
                    taso[s] += (kohde[s] - taso[s]) * .06
                osat.append(audioop.tostereo(pala[j * n * 2:(j + 1) * n * 2], 2, *taso))
            ulos = audioop.add(ulos, b"".join(osat), 2)
        return ulos

    def hiljaa(self):
        return max(*self.tasot[0], *self.tasot[1], *self.tavoite[:2]) < .0005


class Aanet:
    """Soittaa äänet omassa säikeessään. Pääsäie kutsuu aseta() muutaman kerran sekunnissa."""

    def __init__(self, voimakkuus=.6, laite=None):
        if audioop is None:
            raise OSError("tämä Python-versio ei sisällä audioop-moduulia (tarvitaan 3.12 tai vanhempi)")
        self.voimakkuus = voimakkuus
        self.aanet = {k: lataa_aani(k) for k in ("vierinta", "diesel", "sahko")}
        self.lahteet, self.kuuluu = {}, []
        self.laite = laite or Laite()
        self.virhe = None
        self._seis = threading.Event()
        self._saie = threading.Thread(target=self._aja, daemon=True)

    def aloita(self):
        self._saie.start()

    def aseta(self, junat):
        """junat: {avain: (etäisyys, suunta -1..1, nopeus, lähestymisnopeus, diesel)}"""
        lahimmat = dict(sorted(junat.items(), key=lambda x: x[1][0])[:AANIA])
        self.kuuluu = [(a, t) for a, t in lahimmat.items() if t[0] < KUULUU]

    def _sekoita(self):
        nyt = dict(self.kuuluu)
        for a, (d, pan, v, kohti, diesel) in nyt.items():
            if a not in self.lahteet:
                self.lahteet[a] = Lahde()
            vier, vet = voimakkuudet(d, v, diesel)
            doppler = 343 / (343 - max(-60.0, min(60.0, kohti)))
            self.lahteet[a].tavoite = (vier * self.voimakkuus, vet * self.voimakkuus, pan,
                                       (.75 + .3 * min(v / 33, 1.3)) * doppler, diesel)
        ulos = b"\0" * (PALA * 4)
        for a, lahde in list(self.lahteet.items()):
            if a not in nyt:
                lahde.tavoite = (0.0, 0.0, *lahde.tavoite[2:])
                if lahde.hiljaa():
                    del self.lahteet[a]
                    continue
            ulos = audioop.add(ulos, lahde.soita(self.aanet), 2)
        return ulos

    def _aja(self):
        try:
            while not self._seis.is_set():
                if self.laite.tilaa():
                    self.laite.soita(self._sekoita())
                else:
                    time.sleep(.008)
        except Exception as e:
            self.virhe = e

    def lopeta(self):
        self._seis.set()
        if self._saie.is_alive():
            self._saie.join(2)
        self.laite.sulje()


# ------------------------------------------------------------------ Windowsin äänilaite
class _Muoto(C.Structure):
    _pack_ = 1
    _fields_ = [("tag", C.c_uint16), ("kanavat", C.c_uint16), ("hz", C.c_uint32), ("tavua_s", C.c_uint32),
                ("lohko", C.c_uint16), ("bittia", C.c_uint16), ("lisa", C.c_uint16)]


class _Otsake(C.Structure):
    _fields_ = [("data", C.c_void_p), ("pituus", C.c_uint32), ("nauhoitettu", C.c_uint32), ("kayttaja", C.c_void_p),
                ("liput", C.c_uint32), ("toistot", C.c_uint32), ("seuraava", C.c_void_p), ("varattu", C.c_void_p)]


class Laite:
    VALMIS, JONOSSA = 1, 16

    def __init__(self):
        self.mm = C.WinDLL("winmm")
        p = C.c_void_p
        self.mm.waveOutOpen.argtypes = [C.POINTER(p), C.c_uint32, C.POINTER(_Muoto), p, p, C.c_uint32]
        for f in ("waveOutPrepareHeader", "waveOutWrite", "waveOutUnprepareHeader"):
            getattr(self.mm, f).argtypes = [p, C.POINTER(_Otsake), C.c_uint32]
        self.mm.waveOutReset.argtypes = self.mm.waveOutClose.argtypes = [p]
        self.h = p()
        muoto = _Muoto(1, 2, HZ, HZ * 4, 4, 16, 0)
        if self.mm.waveOutOpen(C.byref(self.h), 0xFFFFFFFF, C.byref(muoto), None, None, 0):
            raise OSError("äänilaitetta ei voitu avata")
        self.palat = []
        for _ in range(PALOJA):
            muisti = C.create_string_buffer(PALA * 4)
            o = _Otsake(C.cast(muisti, p), PALA * 4)
            self.mm.waveOutPrepareHeader(self.h, C.byref(o), C.sizeof(o))
            self.palat.append((o, muisti))

    def _vapaa(self):
        return next((x for x in self.palat if not x[0].liput & self.JONOSSA), None)

    def tilaa(self):
        return self._vapaa() is not None

    def soita(self, data):
        o, muisti = self._vapaa()
        C.memmove(muisti, data, len(data))
        if self.mm.waveOutWrite(self.h, C.byref(o), C.sizeof(o)):
            raise OSError("äänilaite katosi")

    def sulje(self):
        if self.h:
            self.mm.waveOutReset(self.h)
            for o, _ in self.palat:
                self.mm.waveOutUnprepareHeader(self.h, C.byref(o), C.sizeof(o))
            self.mm.waveOutClose(self.h)
            self.h = None
