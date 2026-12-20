"""Avoin korkeusmalli (AWS Terrain Tiles, terrarium) mittaamattomille radoille."""
import math
import struct
import threading
import urllib.request
import zlib
from pathlib import Path

RUUDUT = Path(__file__).parent / "data" / "korkeusmalli"
URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{}/{}/{}.png"
ZOOM = 14


def pura_png(b):
    """8-bittinen RGB-kuva riveinä."""
    p, idat = 8, b""
    while p < len(b):
        n, t = struct.unpack_from(">I4s", b, p)
        if t == b"IHDR":
            w, h, bitit, vari = struct.unpack_from(">IIBB", b, p + 8)
        elif t == b"IDAT":
            idat += b[p + 8:p + 8 + n]
        p += 12 + n
    if bitit != 8 or vari not in (2, 6):
        raise ValueError("outo kuva")
    k = 3 if vari == 2 else 4
    d, L, ulos, ed = zlib.decompress(idat), w * k, [], bytearray(w * k)
    for y in range(h):
        f, r = d[y * (L + 1)], bytearray(d[y * (L + 1) + 1:(y + 1) * (L + 1)])
        if f == 1:
            for i in range(k, L):
                r[i] = (r[i] + r[i - k]) & 255
        elif f == 2:
            for i in range(L):
                r[i] = (r[i] + ed[i]) & 255
        elif f == 3:
            for i in range(L):
                r[i] = (r[i] + (((r[i - k] if i >= k else 0) + ed[i]) >> 1)) & 255
        elif f == 4:
            for i in range(L):
                a, c = (r[i - k], ed[i - k]) if i >= k else (0, 0)
                q = a + ed[i] - c
                pa, pb, pc = abs(q - a), abs(q - ed[i]), abs(q - c)
                r[i] = (r[i] + (a if pa <= pb and pa <= pc else ed[i] if pb <= pc else c)) & 255
        ulos.append(r)
        ed = r
    return [[r[i] * 256 + r[i + 1] + r[i + 2] / 256 - 32768 for i in range(0, L, k)] for r in ulos]


class Korkeusmalli:
    def __init__(self, zoom=ZOOM):
        self.z, self.ruudut, self.lukko = zoom, {}, threading.Lock()

    def _ruutu(self, x, y):
        with self.lukko:
            if (x, y) not in self.ruudut:
                tied = RUUDUT / f"{self.z}_{x}_{y}.png"
                if not tied.exists():
                    RUUDUT.mkdir(parents=True, exist_ok=True)
                    with urllib.request.urlopen(URL.format(self.z, x, y), timeout=30) as v:
                        tied.write_bytes(v.read())
                self.ruudut[x, y] = pura_png(tied.read_bytes())
            return self.ruudut[x, y]

    def __call__(self, lat, lon):
        n = 256 * 2 ** self.z
        x = (lon + 180) / 360 * n - .5
        y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n - .5
        i, j, h = math.floor(x), math.floor(y), 0.0
        for a, b, w in ((i, j, (i + 1 - x) * (j + 1 - y)), (i + 1, j, (x - i) * (j + 1 - y)),
                        (i, j + 1, (i + 1 - x) * (y - j)), (i + 1, j + 1, (x - i) * (y - j))):
            h += w * self._ruutu(a // 256, b // 256)[b % 256][a % 256]
        return h


class Arvio:
    """Maan korkeus ilman mittausta: tarkasti mitattu arvo, jos sellainen on, muuten korkeusmalli. Sama hae() kuin Korkeudet-luokassa."""

    def __init__(self, verkko, korkeudet, geoidi, malli=None, mitatut=True):
        self.verkko, self.korkeudet, self.geoidi, self.mitatut = verkko, korkeudet, geoidi, mitatut
        self.malli, self.muisti = malli or Korkeusmalli(), {}

    def hae(self, avain, i):
        h = self.korkeudet.hae(avain, i) if self.mitatut and (*avain, i) in self.korkeudet.tarkat else None
        if h is None:
            if (avain, i) not in self.muisti:
                linja = self.verkko.linjat[avain]
                self.muisti[avain, i] = self.malli(*linja.kohta(min(i * 20.0, linja.pituus))) - self.geoidi
            h = self.muisti[avain, i]
        return h
