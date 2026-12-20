"""Maanmittauslaitoksen korkeusmalli 10 m (N2000, CC BY 4.0) Funetin avoimelta palvelimelta.

Tiedostoista luetaan vain tarvittavat 2,56 km:n lohkot. Lohkot säilyvät levyllä.
"""
import array
import math
import re
import struct
import threading
import time
import urllib.request
import zlib
from pathlib import Path

JUURI = "https://www.nic.funet.fi/index/geodata/mml/dem10m/"
KANSIO = Path(__file__).parent / "data" / "mml10"
VASEN, YLA, RUUTU, LOHKO = 44000.0, 7782000.0, 10.0, 256


def hae(polku, alku=None, n=0):
    q = urllib.request.Request(JUURI + polku, headers={"Range": f"bytes={alku}-{alku + n - 1}"} if n else {})
    for yritys in range(5):
        try:
            with urllib.request.urlopen(q, timeout=60) as v:
                b = v.read()
                return b[alku:alku + n] if n and v.status == 200 else b
        except OSError:
            if yritys == 4:
                raise
            time.sleep(2 + 4 * yritys)


def tm35(lat, lon):
    """ETRS-TM35FIN (itä, pohjoinen), Krügerin sarja."""
    f = 1 / 298.257222101
    n = f / (2 - f)
    A = 6378137 / (1 + n) * (1 + n * n / 4 + n ** 4 / 64)
    h = (n / 2 - 2 * n * n / 3 + 5 * n ** 3 / 16, 13 * n * n / 48 - 3 * n ** 3 / 5, 61 * n ** 3 / 240)
    e = math.sqrt(f * (2 - f))
    p, d = math.radians(lat), math.radians(lon - 27)
    t = math.sinh(math.atanh(math.sin(p)) - e * math.atanh(e * math.sin(p)))
    x, y = math.atan2(t, math.cos(d)), math.atanh(math.sin(d) / math.sqrt(1 + t * t))
    N = x + sum(a * math.sin(2 * k * x) * math.cosh(2 * k * y) for k, a in enumerate(h, 1))
    E = y + sum(a * math.cos(2 * k * x) * math.sinh(2 * k * y) for k, a in enumerate(h, 1))
    return 500000 + .9996 * A * E, .9996 * A * N


def lzw(b):
    ulos, taulu, k, leveys, bitit, n = [], [], 0, 9, 0, 0
    pohja, ed = [bytes([i]) for i in range(256)] + [b"", b""], None
    for c in b:
        bitit, n = (bitit << 8 | c) & 0xFFFFFFFF, n + 8
        if n < leveys:
            continue
        n -= leveys
        k = bitit >> n & (1 << leveys) - 1
        if k == 256:
            taulu, leveys, ed = pohja[:], 9, None
            continue
        if k == 257:
            break
        if ed is None:
            s = taulu[k]
        else:
            s = taulu[k] if k < len(taulu) else ed + ed[:1]
            taulu.append(ed + s[:1])
            if len(taulu) + 1 >= 1 << leveys and leveys < 12:
                leveys += 1
        ulos.append(s)
        ed = s
    return b"".join(ulos)


class Tiff:
    def __init__(self, polku):
        self.polku = polku
        b = hae(polku, 0, 16384)
        self.e = e = "<" if b[:2] == b"II" else ">"
        if struct.unpack_from(e + "H", b, 2)[0] != 42:
            raise ValueError("outo tiff")
        o = struct.unpack_from(e + "I", b, 4)[0]
        if o + 2 + 12 * 60 > len(b):
            b2 = hae(polku, o, 16384)
        else:
            b2 = b[o:]
        self.t = {}
        for i in range(struct.unpack_from(e + "H", b2)[0]):
            tagi, tyyppi, n, arvo = struct.unpack_from(e + "HHI4s", b2, 2 + 12 * i)
            m = {1: "B", 2: "s", 3: "H", 4: "I", 12: "d"}.get(tyyppi)
            if not m or m == "s":
                continue
            koko = struct.calcsize(m) * n
            if koko > 4:
                p = struct.unpack(e + "I", arvo)[0]
                arvo = b[p:p + koko] if p + koko <= len(b) else hae(polku, p, koko)
            self.t[tagi] = struct.unpack_from(e + str(n) + m, arvo)
        if self.t[258] != (32,) or self.t[339] != (3,) or self.t[322][0] != LOHKO:
            raise ValueError(f"outo tiff {polku}")
        self.lohkoja = math.ceil(self.t[256][0] / LOHKO)

    def lohko(self, i, j):
        k = j * self.lohkoja + i
        n = self.t[325][k]
        if not n:
            return array.array("f", [-9999.0]) * (LOHKO * LOHKO)
        b, pakkaus, ennuste = hae(self.polku, self.t[324][k], n), self.t[259][0], self.t.get(317, (1,))[0]
        b = lzw(b) if pakkaus == 5 else zlib.decompress(b) if pakkaus in (8, 32946) else b
        if pakkaus not in (1, 5, 8, 32946) or ennuste not in (1, 3):
            raise ValueError(f"outo pakkaus {pakkaus}/{ennuste}")
        if ennuste == 3:
            L, r = LOHKO * 4, bytearray(len(b))
            for y in range(LOHKO):
                s = 0
                rivi = bytearray(L)
                for x in range(L):
                    s = s + b[y * L + x] & 255
                    rivi[x] = s
                for v in range(4):  # merkitsevin tavu ensin
                    r[y * L + 3 - v:(y + 1) * L:4] = rivi[v * LOHKO:(v + 1) * LOHKO]
            b = bytes(r)
        a = array.array("f", b)
        if ennuste == 1 and self.e == ">":
            a.byteswap()
        return a


class MML:
    def __init__(self):
        KANSIO.mkdir(parents=True, exist_ok=True)
        tied = KANSIO / "hakemisto.vrt"
        if not tied.exists():
            tied.write_bytes(hae("dem10m_direct.vrt"))
        t = tied.read_text(encoding="utf8")
        self.lehdet = {(int(x) // 2400, int(y) // 1200): p.replace("//", "/") for p, x, y in
                       re.findall(r'<SourceFilename[^>]*>([^<]+)<.*?<DstRect xOff="(\d+)" yOff="(\d+)"', t, re.S)}
        self.tiffit, self.lohkot, self.lukko = {}, {}, threading.Lock()
        self.lukot = {}

    def lohko(self, a):
        """a = (lehden x, lehden y, lohkon i, lohkon j)"""
        if a not in self.lohkot:
            with self.lukko:
                l = self.lukot.setdefault(a[:2], threading.Lock())
            with l:
                if a not in self.lohkot:
                    tied = KANSIO / ("_".join(map(str, a)) + ".z")
                    if tied.exists():
                        x = array.array("f", zlib.decompress(tied.read_bytes()))
                    else:
                        if a[:2] not in self.tiffit:
                            self.tiffit[a[:2]] = Tiff(self.lehdet[a[:2]]) if a[:2] in self.lehdet else None
                        f = self.tiffit[a[:2]]
                        x = f.lohko(a[2], a[3]) if f else array.array("f", [-9999.0]) * (LOHKO * LOHKO)
                        tied.write_bytes(zlib.compress(x.tobytes(), 1))
                    self.lohkot[a] = x
        return self.lohkot[a]

    def osoite(self, c, r):
        X, x = divmod(c, 2400)
        Y, y = divmod(r, 1200)
        return (X, Y, x // LOHKO, y // LOHKO), y % LOHKO * LOHKO + x % LOHKO

    def tarvitaan(self, lat, lon):
        x, y = tm35(lat, lon)
        c, r = math.floor((x - VASEN) / RUUTU - .5), math.floor((YLA - y) / RUUTU - .5)
        return {self.osoite(c + i, r + j)[0] for i in (0, 1) for j in (0, 1)}

    def __call__(self, lat, lon):
        """Korkeus (m) tai None, jos mallissa ei ole tietoa."""
        x, y = tm35(lat, lon)
        x, y = (x - VASEN) / RUUTU - .5, (YLA - y) / RUUTU - .5
        c, r = math.floor(x), math.floor(y)
        h = p = 0.0
        for i in (0, 1):
            for j in (0, 1):
                a, k = self.osoite(c + i, r + j)
                v = self.lohko(a)[k]
                if v > -1000:
                    w = (x - c if i else c + 1 - x) * (y - r if j else r + 1 - y)
                    h, p = h + w * v, p + w
        return h / p if p > .01 else None