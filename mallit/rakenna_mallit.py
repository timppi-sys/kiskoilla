"""Junamallit: Sr3-veturi, kaksikerroksinen IC-vaunu (Ed) ja ohjausvaunu (Edo).

Ajo: blender -b --factory-startup --python rakenna_mallit.py -- [kuvat]
Mitat ja maalaus on arvioitu valokuvista, logoja ei ole. Yksiköt metrejä.

Koordinaatit: f = eteenpäin, r = oikealle, z = ylös, z = 0 on kiskon pinta.
Blenderissä nokka osoittaa -Y:hyn, jolloin se on glTF:ssä +Z eli simussa eteenpäin.
"""
import json
import math
import os
import shutil
import sys
import uuid

import bpy
import numpy as np

JUURI = os.path.dirname(os.path.abspath(__file__))
PAKETTI = "harraste-suomi-junat"
OBJEKTIT = os.path.join(JUURI, "PackageSources", "SimObjects", "GroundVehicles")
NS = uuid.UUID("6f0f6a0e-3f0c-4a58-9a35-5d1f7c0b7a11")

# ------------------------------------------------------------------ tekstuuri
TW, TH = 4096, 2048
Z0, Z1 = 0.2, 5.4           # tekstuurissa näkyvä korkeusväli
PAATY_W = 3.6               # päätykuvan leveys
VARIT = {"musta": (22, 23, 25), "alusta": (52, 54, 57), "harmaa": (98, 105, 111), "katto": (126, 124, 118),
         "teras": (128, 128, 126), "puna": (168, 30, 42), "kumi": (30, 30, 32), "pyora": (74, 66, 60),
         "kattolaite": (126, 127, 126), "vihrea": (26, 150, 66), "punainen": (172, 32, 38),
         "kerma": (214, 200, 168), "sininen": (44, 92, 148), "oranssi": (196, 92, 40), "puu": (148, 110, 74),
         "ruoste": (94, 60, 48), "tumma": (48, 47, 48), "keltainen": (214, 176, 40)}
VARI_NIMET = list(VARIT)
# katot omille riveilleen, jotta niihinkin saa likaa (ilmasta näkyy ennen kaikkea katto)
KATTOVARIT = {"katto": (126, 124, 118), "sininen": (62, 82, 102), "oranssi": (136, 84, 58), "harmaa": (104, 106, 104),
              "punainen": (116, 54, 50), "tumma": (54, 51, 49)}
KATTO_X, KATTO_Y, KATTO_H = 1600, 1440, 100


class Kuva:
    """Maalauspinta metreinä: monikulmiot ja pyöristetyt suorakulmiot reunanpehmennyksellä."""

    def __init__(self, w_m, h_px, px_m, x0):
        self.w, self.h, self.px, self.x0 = int(round(w_m * px_m)), h_px, px_m, x0
        x = (np.arange(self.w) + .5) / px_m + x0
        z = Z1 - (np.arange(self.h) + .5) * (Z1 - Z0) / self.h
        self.x, self.z = np.meshgrid(x, z)
        self.rgb = np.zeros((self.h, self.w, 3), np.float32)
        self.karheus = np.full((self.h, self.w), .42, np.float32)
        self.valo = np.zeros((self.h, self.w, 3), np.float32)

    def peita(self, d, vari, karheus=None, valo=None, vahvuus=1.0, alue=(slice(None), slice(None))):
        a = np.clip(.5 - d * self.px, 0, 1) * vahvuus
        self.rgb[alue] += (np.array(vari, np.float32) - self.rgb[alue]) * a[..., None]
        if karheus is not None:
            self.karheus[alue] += (karheus - self.karheus[alue]) * a
        if valo is not None:
            self.valo[alue] += (np.array(valo, np.float32) - self.valo[alue]) * a[..., None]

    def rajaa(self, x0, x1, z0, z1):
        """Kuvan osa, jossa suorakulmio reunoineen on; muu jätetään laskematta."""
        def vali(a, b, n):
            return slice(min(max(int(a) - 3, 0), n), min(max(int(b) + 4, 0), n))
        pz = self.h / (Z1 - Z0)
        return (vali((Z1 - z1) * pz, (Z1 - z0) * pz, self.h),
                vali((x0 - self.x0) * self.px, (x1 - self.x0) * self.px, self.w))

    def laatikko(self, x0, x1, z0, z1, vari, sade=0.0, **k):
        alue = self.rajaa(x0, x1, z0, z1)
        dx = np.abs(self.x[alue] - (x0 + x1) / 2) - (x1 - x0) / 2 + sade
        dz = np.abs(self.z[alue] - (z0 + z1) / 2) - (z1 - z0) / 2 + sade
        d = np.hypot(np.maximum(dx, 0), np.maximum(dz, 0)) + np.minimum(np.maximum(dx, dz), 0) - sade
        self.peita(d, vari, alue=alue, **k)

    def monikulmio(self, p, vari, **k):
        """Kupera monikulmio."""
        ala = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1]))
        p = p if ala > 0 else p[::-1]
        alue = self.rajaa(min(a[0] for a in p), max(a[0] for a in p), min(a[1] for a in p), max(a[1] for a in p))
        x, z = self.x[alue], self.z[alue]
        d = np.full(x.shape, -1e9)
        for (ax, az), (bx, bz) in zip(p, p[1:] + p[:1]):
            L = math.hypot(bx - ax, bz - az)
            d = np.maximum(d, ((x - ax) * (bz - az) - (z - az) * (bx - ax)) / L)
        self.peita(d, vari, alue=alue, **k)

    def ikkuna(self, x0, x1, z0, z1, valaistu=True, sade=.1):
        self.laatikko(x0 - .05, x1 + .05, z0 - .05, z1 + .05, (30, 32, 34), sade + .04, karheus=.6)
        self.laatikko(x0, x1, z0, z1, (46, 58, 68), sade, karheus=.06,
                      valo=(255, 222, 170) if valaistu else None)

    def saleikko(self, x0, x1, z0, z1, pysty=False):
        self.laatikko(x0, x1, z0, z1, (104, 104, 101), .02, karheus=.7)
        n = int(((x1 - x0) if pysty else (z1 - z0)) / .09)
        for i in range(n):
            if pysty:
                c = x0 + (i + .5) * (x1 - x0) / n
                self.laatikko(c - .018, c + .018, z0 + .04, z1 - .04, (58, 58, 57), karheus=.8)
            else:
                c = z0 + (i + .5) * (z1 - z0) / n
                self.laatikko(x0 + .04, x1 - .04, c - .018, c + .018, (58, 58, 57), karheus=.8)

    def viiva(self, x, z0, z1, vari=(60, 62, 62), w=.02, vahvuus=.7):
        self.laatikko(x - w / 2, x + w / 2, z0, z1, vari, vahvuus=vahvuus)

    def vaaka(self, x0, x1, z, vari=(60, 62, 62), w=.02, vahvuus=.7):
        self.laatikko(x0, x1, z - w / 2, z + w / 2, vari, vahvuus=vahvuus)

    def lika(self, siemen, maara=.10):
        """Kevyt kohina ja alareunaan kertyvä pöly."""
        r = np.random.default_rng(siemen)
        pohja = np.repeat(np.repeat(r.normal(0, 1, (self.h // 8 + 1, self.w // 24 + 1)), 8, 0), 24, 1)
        pohja = pohja[:self.h, :self.w]
        polya = np.clip((1.6 - self.z) / 1.4, 0, 1) * maara * 2.2 + .02
        self.rgb *= (1 + .008 * pohja)[..., None]
        self.rgb += (np.array((104, 92, 78), np.float32) - self.rgb) * polya[..., None]


    def kulu(self, siemen, maara):
        """Käytön jäljet: valumia, ruostetta, jarrupölyä ja haalistumaa. maara 0-1."""
        r = np.random.default_rng(siemen)

        def kohina(askel_x, askel_z):
            """Pehmeä kohina, jonka läiskän koko on askel metreinä."""
            nx, nz = max(2, int(self.w / self.px / askel_x) + 2), max(2, int((Z1 - Z0) / askel_z) + 2)
            g = r.normal(0, 1, (nz, nx))
            x, z = np.linspace(0, nx - 1.001, self.w), np.linspace(0, nz - 1.001, self.h)
            i, j = x.astype(int), z.astype(int)
            u, v = (x - i), (z - j)[:, None]
            u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
            return ((g[j][:, i] * (1 - u) + g[j][:, i + 1] * u) * (1 - v) + (g[j + 1][:, i] * (1 - u) + g[j + 1][:, i + 1] * u) * v).astype(np.float32)

        def sekoita(vari, a):
            self.rgb += (np.array(vari, np.float32) - self.rgb) * np.clip(a, 0, 1)[..., None]
        lasi = np.where(self.karheus < .15, .35, 1.0)  # ikkunat ovat puhtaampia
        harmaa = self.rgb.mean(axis=2, keepdims=True)
        self.rgb += (harmaa * .92 + 8 - self.rgb) * (.22 * maara)                         # haalistuma
        self.rgb *= (1 + .07 * maara * kohina(2.2, 1.1) + .05 * maara * kohina(.35, .3))[..., None]
        valuma = np.clip(kohina(.12, 2.6) * .6 + kohina(.45, 3.5) * .6 - .35, 0, 1.4)
        sekoita((58, 50, 43), valuma * .38 * maara * lasi)                                  # pystyvalumat
        ruoste = np.clip(kohina(.3, .35) + .5 * kohina(.09, .1) + .35 * np.clip(2.2 - self.z, 0, 1.5) - 1.5, 0, 1)
        sekoita((104, 60, 36), ruoste * .75 * np.clip(maara * 1.5 - .45, 0, 1) * lasi)      # ruosteläiskät
        poly = np.clip((1.9 - self.z) / 1.5, 0, 1) * (.75 + .25 * np.clip(kohina(.8, .5), -1, 1))
        sekoita((92, 74, 58), poly * .55 * maara * lasi)                                    # jarrupöly alhaalla
        self.karheus += (.82 - self.karheus) * np.clip(.35 + .25 * valuma + .4 * poly, 0, 1) * min(maara, 1) * lasi


KULUMA = {"juna_puu": 1.4, "juna_sailio": 1.4, "juna_hake": 1.5, "juna_kate": 1.3, "juna_kontti_a": 1.5, "juna_kontti_b": 1.5,
          "juna_dv12": .6, "juna_sr1": .6, "juna_dr19": .3, "juna_sr2": .4, "juna_sr3": .3}  # muut matkustajajunat kevyesti

KATTOKULUMA = {"juna_kate": .3, "juna_hake": .45}  # iso yhtenäinen katto: karkea likakuvio näyttäisi ruudukolta
KATTOVARI = {("juna_hake", "oranssi"): (150, 114, 78)}  # hakkeen väri


class Atlas:
    """Kylki ylhäällä, päädyt ja värilaput alhaalla."""

    def __init__(self, pituus):
        self.pituus = pituus
        self.px = TW / pituus
        self.hs = 1100
        self.kylki = Kuva(pituus, self.hs, self.px, -pituus / 2)
        self.pp = 800 / (Z1 - Z0)
        self.keula = Kuva(PAATY_W, 800, self.pp, -PAATY_W / 2)
        self.pera = Kuva(PAATY_W, 800, self.pp, -PAATY_W / 2)

    def uv_kylki(self, f, z):
        return (min(max(f / self.pituus + .5, .0005), .9995),
                1 - min(max((Z1 - z) / (Z1 - Z0), .001), .999) * self.hs / TH)

    def uv_paaty(self, r, z, pera):
        x0 = 20 + (self.keula.w + 40 if pera else 0)
        u = min(max((r + PAATY_W / 2) * self.pp, 1), self.keula.w - 1)
        return ((x0 + u) / TW, 1 - (self.hs + 60 + min(max((Z1 - z) * self.pp, 1), 799)) / TH)

    def uv_katto(self, nimi, f, r):
        u = min(max(f / self.pituus + .5, .002), .998)
        v = min(max(r / 3.2 + .5, .08), .92)
        return ((KATTO_X + u * (TW - KATTO_X)) / TW, 1 - (KATTO_Y + (list(KATTOVARIT).index(nimi) + v) * KATTO_H) / TH)

    @staticmethod
    def katto(vari, siemen, maara):
        """Kattorivi: nokea, vesirajoja, ruostetta ja haalistumaa."""
        r = np.random.default_rng(siemen)
        h, w = KATTO_H, TW - KATTO_X

        def kohina(nx, nz):
            g = r.normal(0, 1, (nz + 2, nx + 2))
            x, z = np.linspace(0, nx, w), np.linspace(0, nz, h)
            i, j = x.astype(int), z.astype(int)
            u, v = x - i, (z - j)[:, None]
            u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
            return (g[j][:, i] * (1 - u) + g[j][:, i + 1] * u) * (1 - v) + (g[j + 1][:, i] * (1 - u) + g[j + 1][:, i + 1] * u) * v
        k = np.ones((h, w, 3), np.float32) * np.array(vari, np.float32)
        k *= (1 + .10 * maara * kohina(14, 3) + .06 * maara * kohina(120, 12))[..., None]
        for v, a in (((62, 55, 48), np.clip(kohina(9, 4) * .5 + kohina(50, 6) * .4 + .25, 0, 1) * .55),
                     ((98, 60, 40), np.clip(kohina(60, 8) + .5 * kohina(200, 25) - 1.1, 0, 1) * .8 * (maara > .5)),
                     ((134, 128, 116), np.clip(kohina(26, 3) - .9, 0, 1) * .5)):
            k += (np.array(v, np.float32) - k) * np.clip(a * maara, 0, .9)[..., None]
        return k

    def uv_vari(self, nimi):
        i = VARI_NIMET.index(nimi)
        return ((1600 + i * 128 + 64) / TW, 1 - (self.hs + 200) / TH)

    def tallenna(self, nimi, kansio, puolita=False):
        for n, k in enumerate((self.kylki, self.keula, self.pera)):
            k.kulu([n, *nimi.encode()], KULUMA.get(nimi, .28))
        rgb = np.full((TH, TW, 3), 60, np.float32)
        kar = np.full((TH, TW), .6, np.float32)
        met = np.zeros((TH, TW), np.float32)
        valo = np.zeros((TH, TW, 3), np.float32)

        def liita(k, x, y):
            rgb[y:y + k.h, x:x + k.w] = k.rgb[:, :TW - x]
            kar[y:y + k.h, x:x + k.w] = k.karheus[:, :TW - x]
            valo[y:y + k.h, x:x + k.w] = k.valo[:, :TW - x]
        liita(self.kylki, 0, 0)
        liita(self.keula, 20, self.hs + 60)
        liita(self.pera, 20 + self.keula.w + 40, self.hs + 60)
        for i, n in enumerate(VARI_NIMET):
            s = (slice(self.hs + 100, self.hs + 300), slice(1600 + i * 128, 1728 + i * 128))
            rgb[s] = VARIT[n]
            kar[s] = .45 if n in ("teras", "puna") else .75
            met[s] = .6 if n == "teras" else 0
        for i, (n, v) in enumerate(KATTOVARIT.items()):
            s = (slice(KATTO_Y + i * KATTO_H, KATTO_Y + (i + 1) * KATTO_H), slice(KATTO_X, TW))
            rgb[s] = self.katto(KATTOVARI.get((nimi, n), v), [i, *nimi.encode()], KATTOKULUMA.get(nimi, KULUMA.get(nimi, .4)))
            kar[s] = .85
        os.makedirs(kansio, exist_ok=True)
        orm = np.dstack([np.full_like(kar, 255), kar * 255, met * 255])
        kuvat = {}
        for paate, data, vari in (("albedo", rgb, True), ("comp", orm, False), ("emis", valo, True)):
            if puolita:
                data = data.reshape(TH // 2, 2, TW // 2, 2, 3).mean(axis=(1, 3))
            h, w = data.shape[:2]
            im = bpy.data.images.new(f"{nimi}_{paate}", w, h, alpha=False)
            if not vari:
                im.colorspace_settings.name = "Non-Color"
            px = np.ones((h, w, 4), np.float32)
            px[..., :3] = np.clip(data[::-1], 0, 255) / 255
            im.pixels.foreach_set(px.ravel())
            im.filepath_raw = os.path.join(kansio, f"{nimi}_{paate}.png")
            im.file_format = "PNG"
            im.save()
            kuvat[paate] = im
        return kuvat


# ------------------------------------------------------------------ geometria
class Malli:
    def __init__(self, atlas):
        self.a, self.v, self.f, self.uv, self.sileä = atlas, [], [], [], []

    def piste(self, f, r, z):
        self.v.append((-r, -f, z))
        return len(self.v) - 1

    def tahko(self, idx, uvs, sileä=False):
        self.f.append(idx)
        self.uv.append(uvs)
        self.sileä.append(sileä)

    def taso(self, pisteet, vari, molemmat=False):
        u = [self.a.uv_vari(vari)] * len(pisteet)
        i = [self.piste(*p) for p in pisteet]
        self.tahko(i, u)
        if molemmat:
            self.tahko([self.piste(*p) for p in pisteet[::-1]], u)

    def laatikko(self, f0, f1, r0, r1, z0, z1, vari, kapea=0.0):
        """kapea: yläpinnan kavennus joka sivulta."""
        k = kapea
        p = [(f0, r0, z0), (f1, r0, z0), (f1, r1, z0), (f0, r1, z0),
             (f0 + k, r0 + k, z1), (f1 - k, r0 + k, z1), (f1 - k, r1 - k, z1), (f0 + k, r1 - k, z1)]
        for q in ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            self.taso([p[i] for i in q][::-1], vari)

    def lierio(self, a, b, sade, vari, n=8, paat=True, kylki=False):
        """Lieriö pisteestä a pisteeseen b. kylki: pinta kylkikuvasta eikä yhdestä väristä."""
        a, b = np.array(a, float), np.array(b, float)
        d = (b - a) / np.linalg.norm(b - a)
        u = np.cross(d, (0, 0, 1) if abs(d[2]) < .9 else (1, 0, 0))
        u /= np.linalg.norm(u)
        w = np.cross(d, u)
        keh = [sade * (math.cos(2 * math.pi * i / n) * u + math.sin(2 * math.pi * i / n) * w) for i in range(n)]
        ia = [self.piste(*(a + k)) for k in keh]
        ib = [self.piste(*(b + k)) for k in keh]
        uv = self.a.uv_vari(vari)
        for i in range(n):
            j = (i + 1) % n
            uvt = [self.a.uv_kylki(p[0], p[2]) for p in (a + keh[i], b + keh[i], b + keh[j], a + keh[j])] if kylki else [uv] * 4
            self.tahko([ia[i], ib[i], ib[j], ia[j]], uvt, True)
        if paat:
            self.taso([tuple(a + k) for k in keh], vari)
            self.taso([tuple(b + k) for k in keh[::-1]], vari)

    def runko(self, tasot, f0, f1, kansi="katto", pohja="alusta", n=6):
        """Kori päällekkäisistä vaakaleikkauksista.

        tasot: (z, puolileveys, keulan sisennys, perän sisennys, keulan kulma (f, r), perän kulma (f, r), kaarevuus)
        """
        renkaat = []
        for z, hw, ek, ep, (kf, kr), (pf, pr), kaari in tasot:
            p = []
            F, P = f1 - ek, f0 + ep

            def keula(r):
                return F - kaari * (r / hw) ** 2
            # oikea kylki perästä keulaan, keulan kulma, keula, vasen kylki, perä
            for i in range(n + 1):
                t = math.pi / 2 * (1 - i / n)
                p.append((P + pf * (1 - math.cos(math.pi / 2 - t)), hw - pr * (1 - math.sin(math.pi / 2 - t))))
            p = p[::-1]
            p = [(P + pf * (1 - math.sin(t)), hw - pr * (1 - math.cos(t)))
                 for t in [math.pi / 2 * (1 - i / n) for i in range(n + 1)]]
            e = []
            for i in range(n + 1):
                t = math.pi / 2 * i / n
                r = hw - kr * (1 - math.cos(t))
                e.append((keula(r) - kf * (1 - math.sin(t)), r))
            p += e
            p += [(keula(r), r) for r in (hw - kr) * np.array([.5, 0, -.5])]
            p += [(a, -r) for a, r in e[::-1]]
            p += [(a, -r) for a, r in [(P + pf * (1 - math.sin(t)), hw - pr * (1 - math.cos(t)))
                                       for t in [math.pi / 2 * i / n for i in range(n + 1)]]]
            renkaat.append([(a, r, z) for a, r in p])
        m = len(renkaat[0])
        idx = [[self.piste(*p) for p in q] for q in renkaat]
        for k in range(len(renkaat) - 1):
            for i in range(m):
                j = (i + 1) % m
                q = [renkaat[k][i], renkaat[k][j], renkaat[k + 1][j], renkaat[k + 1][i]]
                df, dr = q[1][0] - q[0][0], q[1][1] - q[0][1]
                paaty = abs(dr) > abs(df)
                c = sum(x[0] for x in q) / 4
                if paaty:
                    uv = [self.a.uv_paaty(x[1] if c > (f0 + f1) / 2 else -x[1], x[2], c < (f0 + f1) / 2) for x in q]
                else:
                    uv = [self.a.uv_kylki(x[0], x[2]) for x in q]
                self.tahko([idx[k][i], idx[k][j], idx[k + 1][j], idx[k + 1][i]], uv, True)
        self.tahko([self.piste(*p) for p in renkaat[-1]], [self.a.uv_katto(kansi, f, r) if kansi in KATTOVARIT else self.a.uv_vari(kansi)
                                                         for f, r, _ in renkaat[-1]])
        self.tahko([self.piste(*p) for p in renkaat[0][::-1]], [self.a.uv_vari(pohja)] * m)

    def teli(self, f, vali, d, yksityiskohdat):
        for s in (-1, 1):
            for ff in (f - vali / 2, f + vali / 2):
                self.lierio((ff, s * .69, d / 2), (ff, s * .83, d / 2), d / 2, "pyora", 20 if yksityiskohdat else 8)
                if yksityiskohdat:
                    self.lierio((ff, s * .83, d / 2), (ff, s * 1.12, d / 2), .14, "alusta", 8)
                    self.laatikko(ff - .2, ff + .2, *sorted((s * .95, s * 1.15)), d / 2 + .1, d / 2 + .38, "kumi")
            self.laatikko(f - vali / 2 - .35, f + vali / 2 + .35, *sorted((s * .92, s * 1.1)),
                          d / 2 - .06, d / 2 + .16, "alusta")
        self.laatikko(f - .5, f + .5, -1.05, 1.05, d / 2 - .1, d / 2 + .45, "alusta")

    def puskurit(self, f, suunta, z=1.06):
        for s in (-1, 1):
            self.lierio((f, s * .87, z), (f + suunta * .42, s * .87, z), .11, "harmaa", 10)
            f2 = f + suunta * .42
            self.laatikko(min(f2, f2 + suunta * .06), max(f2, f2 + suunta * .06), s * .87 - .28, s * .87 + .28,
                          z - .18, z + .18, "alusta")
        self.laatikko(min(f, f + suunta * .35), max(f, f + suunta * .35), -.12, .12, z - .2, z + .1, "musta")

    def virroitin(self, f, suunta, nostettu):
        zk = 3.93
        for df in (-.75, .75):
            for r in (-.55, .55):
                self.lierio((f + df, r, zk - .1), (f + df, r, zk + .25), .07, "puna", 8)
        for r in (-.55, .55):
            self.lierio((f - .85, r, zk + .28), (f + .85, r, zk + .28), .04, "puna", 6)
        for df in (-.85, .85):
            self.lierio((f + df, -.55, zk + .28), (f + df, .55, zk + .28), .04, "puna", 6)
        h = 6.12 if nostettu else zk + .55
        polvi = (f + suunta * 1.25, 0, zk + .95 if nostettu else zk + .36)
        paa = (f - suunta * (.15 if nostettu else .95), 0, h - .08)
        self.lierio((f - suunta * .7, 0, zk + .3), polvi, .07, "puna", 8)
        for r in (-.1, .1):
            self.lierio((polvi[0], r, polvi[2]), (paa[0], r * 4.5, paa[2]), .03, "musta", 6)
        for df in (-.18, .18):
            self.lierio((paa[0] + df, -.55, h), (paa[0] + df, .55, h), .03, "musta", 6)
            for s in (-1, 1):
                self.lierio((paa[0] + df, s * .55, h), (paa[0] + df, s * .85, h - .16), .025, "musta", 6)
        for s in (-1, 1):
            self.lierio((paa[0] - .2, s * .45, h - .06), (paa[0] + .2, s * .45, h - .06), .03, "musta", 6)

    def objekti(self, nimi, materiaali):
        me = bpy.data.meshes.new(nimi)
        me.from_pydata(self.v, [], self.f)
        uv = me.uv_layers.new(name="UVMap")
        uv.data.foreach_set("uv", [c for q in self.uv for p in q for c in p])
        me.polygons.foreach_set("use_smooth", self.sileä)
        me.materials.append(materiaali)
        me.validate()
        me.set_sharp_from_angle(angle=math.radians(32))
        ob = bpy.data.objects.new(nimi, me)
        bpy.context.scene.collection.objects.link(ob)
        return ob


# ------------------------------------------------------------------ Sr3
VALK, VIHR = (228, 224, 215), (74, 174, 56)


def sr3_maalaus():
    a = Atlas(19.0)
    k = a.kylki
    k.rgb[:] = VARIT["harmaa"]
    k.laatikko(-9.5, 9.5, 1.3, 3.27, VIHR)
    k.laatikko(-9.5, 9.5, 3.27, 5.4, (163, 162, 158), karheus=.5)
    for s in (1, -1):  # ohjaamon harmaa huppu kaartuu tuulilasin reunaa pitkin
        k.monikulmio([(s * 8.9, 2.12), (s * 8.35, 2.75), (s * 7.4, 3.27), (s * 9.5, 3.4), (s * 9.5, 2.12)],
                     (163, 162, 158), karheus=.5)
        k.monikulmio([(s * 7.15, 2.36), (s * 8.62, 2.30), (s * 8.15, 2.78), (s * 7.75, 3.02), (s * 7.15, 3.10)],
                     (70, 88, 106), karheus=.1)
        k.ikkuna(*sorted((s * 7.25, s * 7.72)), 2.42, 2.98, False, .07)
    k.laatikko(3.4, 9.5, 1.72, 2.06, VALK)
    k.monikulmio([(3.0, 2.06), (3.22, 1.72), (3.5, 1.72), (3.5, 2.06)], VALK)
    k.laatikko(-9.5, -4.5, 1.72, 2.06, VALK)
    k.monikulmio([(-5.7, 1.3), (-3.3, 1.3), (-2.3, 3.27), (-4.7, 3.27)], VALK)
    k.monikulmio([(-2.8, 2.72), (.75, 2.72), (.55, 3.04), (-2.8, 3.04)], VALK)
    for s in (1, -1):
        x0, x1 = sorted((s * 5.85, s * 6.75))
        k.ikkuna(x0 + .22, x1 - .22, 2.3, 3.05, False, .1)
        for x in (x0, x1):
            k.viiva(x, 1.32, 3.25)
        k.vaaka(x0, x1, 3.2)
        for x in (x0 - .12, x1 + .12):
            k.viiva(x, 1.2, 3.2, (205, 205, 203), .035, 1)
        k.laatikko(*sorted((s * 6.85, s * 8.6)), 2.14, 2.18, (205, 205, 203))
        k.viiva(s * 7.0, 1.0, 3.3, (40, 70, 40), .015)
    k.vaaka(-9.5, 9.5, 1.3, (50, 54, 56), .025)
    k.vaaka(-9.5, 9.5, 3.27, (70, 72, 72), .04)
    # katon kupeet: säleiköt ja saumat
    for x0, x1, z0, z1, p in ((1.6, 2.9, 3.45, 3.95, False), (3.0, 4.4, 3.42, 3.98, True), (4.5, 5.6, 3.42, 3.75, True),
                              (-5.5, -4.4, 3.42, 3.75, True), (-4.3, -3.2, 3.42, 3.98, True),
                              (-3.0, -2.4, 3.45, 3.68, False), (-2.3, -1.7, 3.45, 3.68, False), (-2.9, -2.4, 3.76, 3.98, False)):
        k.saleikko(x0, x1, z0, z1, p)
    for x in (-5.7, -1.4, 1.4, 5.7):
        k.viiva(x, 3.27, 4.1)
    for x in np.arange(-8, 8.1, 1.6):  # palkin luukut
        k.laatikko(x, x + .35, 1.02, 1.14, (66, 70, 74), .03)
    k.lika(3, .05)
    for p in (a.keula, a.pera):
        p.rgb[:] = VARIT["harmaa"]
        p.laatikko(-1.8, 1.8, 1.3, 2.2, VIHR)
        p.laatikko(-1.8, 1.8, 2.2, 5.4, (163, 162, 158), karheus=.5)
        p.monikulmio([(-1.28, 2.26), (1.28, 2.26), (1.02, 3.46), (-1.02, 3.46)], (34, 38, 42), karheus=.08)
        p.monikulmio([(-1.18, 2.34), (1.18, 2.34), (.95, 3.22), (-.95, 3.22)], (62, 76, 86), karheus=.05)
        p.laatikko(-.16, .16, 3.5, 3.62, (235, 235, 225), .05, karheus=.1)
        for s in (1, -1):
            p.monikulmio([(s * .2, 1.3), (s * .62, 1.3), (s * 1.06, 1.9), (s * .86, 1.9)], VALK)
            p.monikulmio([(s * .92, 1.36), (s * 1.42, 1.42), (s * 1.5, 1.98), (s * 1.08, 1.9)], (26, 28, 30), karheus=.1)
            p.laatikko(*sorted((s * 1.1, s * 1.3)), 1.5, 1.7, (232, 232, 226), .09, karheus=.08)
            p.laatikko(*sorted((s * 1.16, s * 1.3)), 1.74, 1.84, (170, 26, 26), .04, karheus=.1)
            p.laatikko(*sorted((s * .1, s * .48)), 2.02, 2.08, (28, 60, 28), .02)
            p.monikulmio([(s * .2, 2.3), (s * .24, 2.3), (s * .52, 3.0), (s * .48, 3.0)], (18, 18, 18))
        p.lika(5, .05)
    return a


def sr3(a, hieno):
    m = Malli(a)
    k1, k2, k3 = (1.0, .28), (1.1, .34), (.9, .4)
    m.runko([(z, hw, e, e, k, k, c) for z, hw, e, k, c in (
        (.92, 1.46, .22, k1, .08), (1.3, 1.505, .12, k1, .10), (2.1, 1.505, .12, k1, .12), (2.25, 1.50, .2, k2, .12),
        (3.27, 1.46, .72, k2, .14), (3.55, 1.28, .95, k3, .14), (3.78, 1.02, 1.3, k3, .12), (3.86, .8, 1.75, k3, .1))],
        -9.08, 9.08, n=6 if hieno else 3)
    # korkea kattolaitteiden osuus keskellä
    m.runko([(3.28, 1.46, 0, 0, (.02, .02), (.02, .02), 0), (4.0, 1.04, .3, .3, (.02, .02), (.02, .02), 0),
             (4.08, .9, .4, .4, (.02, .02), (.02, .02), 0)], -5.7, 5.7, kansi="kattolaite", n=1)
    for f in (-4.75, 4.75):
        m.teli(f, 3.0, 1.25, hieno)
    m.laatikko(-2.6, 2.6, -1.25, 1.25, .38, .95, "alusta")
    for s in (-1, 1):
        f = s * 8.8
        m.laatikko(min(f, s * 7.3), max(f, s * 7.3), -1.2, 1.2, .6, .95, "alusta")
        p = [(s * 8.2, -1.35, .2), (s * 9.25, 0, .2), (s * 8.2, 1.35, .2), (s * 8.2, 1.35, .72), (s * 9.0, 0, .72), (s * 8.2, -1.35, .72)]
        m.taso([p[0], p[1], p[4], p[5]], "harmaa", True)
        m.taso([p[1], p[2], p[3], p[4]], "harmaa", True)
        m.puskurit(s * 9.02, s)
        m.virroitin(s * 6.75, s, s < 0)
    if hieno:
        for f in (-3.6, -1.2, 1.2, 3.6):
            m.laatikko(f - .7, f + .7, -.6, .6, 4.05, 4.2, "kattolaite", .05)
        for s in (-1, 1):
            for f in (-6.3, 6.3):  # askelmat
                for z in (.45, .72):
                    m.laatikko(f - .25, f + .25, *sorted((s * 1.2, s * 1.46)), z, z + .04, "alusta")
            m.lierio((s * 7.9, .5, 3.8), (s * 7.9, .5, 4.1), .04, "katto", 6)
    return m


# ------------------------------------------------------------------ kaksikerrosvaunut
P = 26.4
NAUHA, KVAALEA = (104, 178, 46), (132, 206, 70)


def vaunun_pohja(k):
    k.rgb[:] = VARIT["harmaa"]
    k.laatikko(-14, 14, 1.25, 3.45, VALK)
    k.laatikko(-14, 14, 3.45, 3.66, (120, 116, 112))
    k.laatikko(-14, 14, 3.66, 5.4, (152, 149, 145), karheus=.5)


def vihrea_kentta(k, s, f):
    """Vino vihreä kuva-aihe oven kohdalla, s = kaltevuuden suunta."""
    def x(d):
        return s * (f + d)
    k.monikulmio([(x(-1.75), 1.25), (x(1.25), 1.25), (x(2.75), 4.85), (x(-.45), 4.85)], KVAALEA)
    k.monikulmio([(x(-.95), 3.1), (x(2.02), 3.1), (x(2.25), 3.65), (x(-.75), 3.65)], (168, 220, 96))
    for d, h, v in ((-1.35, 1.0, (30, 112, 66)), (-.95, 1.5, (44, 138, 74)), (.85, 1.3, (30, 112, 66)),
                    (1.1, .9, (60, 150, 70))):
        k.monikulmio([(x(d - .22), 1.27), (x(d + .22), 1.27), (x(d), 1.27 + h)], v)


def ovi(k, f):
    k.laatikko(f - .47, f + .47, .58, 2.88, (80, 84, 84), .05)
    k.laatikko(f - .43, f + .43, .62, 2.84, (232, 229, 222), .04)
    k.ikkuna(f - .16, f + .16, 1.6, 2.45, True, .12)
    k.viiva(f + .36, 1.3, 1.75, (120, 120, 120), .03)


def ikkunat(k, fs):
    for f in fs:
        k.ikkuna(f - .55, f + .55, 1.37, 2.2)
        k.ikkuna(f - .58, f + .58, 3.78, 4.6)


def ed_maalaus():
    a = Atlas(P)
    k = a.kylki
    vaunun_pohja(k)
    for s in (1, -1):
        vihrea_kentta(k, s, 6.0)
        k.monikulmio([(s * 7.6, 1.62), (s * 13.3, 1.62), (s * 13.3, 1.96), (s * 7.75, 1.96)], NAUHA)
        ovi(k, s * 6.0)
        k.ikkuna(*sorted((s * 9.0, s * 10.1)), 2.14, 3.0)
        k.ikkuna(*sorted((s * 7.2, s * 7.65)), 2.35, 2.7, False, .04)
        k.ikkuna(*sorted((s * 5.15, s * 5.6)), 3.78, 4.6, True, .12)
        k.ikkuna(*sorted((s * 6.95, s * 7.4)), 3.78, 4.6, True, .12)
        k.saleikko(*sorted((s * 9.4, s * 10.5)), 4.0, 4.65, True)
        k.saleikko(*sorted((s * 10.6, s * 11.8)), 4.0, 4.65)
        k.viiva(s * 12.1, 3.45, 5.2)
        k.viiva(s * 12.3, 1.25, 3.45, (150, 146, 138))
    k.laatikko(-4.0, 4.0, 2.42, 2.8, NAUHA)
    ikkunat(k, np.arange(-2, 2.1) * 1.75)
    k.vaaka(-14, 14, 1.25, (60, 64, 66), .03)
    k.vaaka(-14, 14, 3.66, (84, 82, 80), .03)
    k.lika(7)
    for p in (a.keula, a.pera):
        vaunun_paaty(p)
    return a


def vaunun_paaty(p):
    p.rgb[:] = VARIT["harmaa"]
    p.laatikko(-1.8, 1.8, 1.25, 3.45, (214, 208, 196))
    p.laatikko(-1.8, 1.8, 3.45, 5.4, (136, 133, 129))
    p.laatikko(-.62, .62, 1.2, 3.3, (30, 31, 33), .05, karheus=.8)
    p.lika(9, .08)


ED_TELI, KULMA = 10.0, (.10, .12)


def vaunun_alusta(m, hieno, keula):
    """Helmat, telit ja päätylaitteet. keula=True jättää keulapään tekemättä ohjaamoa varten."""
    h = [(KULMA, KULMA)] * 2
    m.runko([(z, hw, 0, 0, *q, 0) for z, hw, q in ((.42, 1.44, h[0]), (1.16, 1.6, h[1]))], -7.6, 7.6, n=1)
    for s in ((-1,) if keula else (-1, 1)):
        a, b = sorted((s * 12.25, s * 12.95))
        m.runko([(z, hw, 0, 0, KULMA, KULMA, 0) for z, hw in ((.62, 1.5), (1.16, 1.6))], a, b, n=1)
        m.laatikko(*sorted((s * 12.93, s * 13.2)), -.62, .62, 1.1, 3.3, "kumi")
        m.laatikko(*sorted((s * 12.9, s * 13.2)), -.1, .1, .85, 1.08, "musta")
    for f in (-ED_TELI, ED_TELI):
        m.teli(f, 2.5, .92, hieno)
    m.laatikko(-12.9, 12.4, -1.2, 1.2, .95, 1.17, "alusta")


def ed(a, hieno):
    m = Malli(a)
    n = 4 if hieno else 2
    tasot = [(1.15, 1.6, 0), (3.5, 1.6, 0), (3.62, 1.6, .08), (4.7, 1.36, .62), (4.95, 1.2, .78), (5.12, .95, .95), (5.2, .6, 1.2)]
    m.runko([(z, hw, e, e, (.1 + e * .6, .12 + e * .5), (.1 + e * .6, .12 + e * .5), 0) for z, hw, e in tasot], -12.95, 12.95, n=n)
    vaunun_alusta(m, hieno, False)
    return m


def edo_maalaus():
    a = Atlas(P)
    k = a.kylki
    vaunun_pohja(k)
    k.monikulmio([(5.9, 1.62), (13.3, 1.62), (13.3, 2.08), (6.1, 2.08)], NAUHA)
    vihrea_kentta(k, 1, 4.3)
    ovi(k, 4.3)
    k.ikkuna(6.0, 6.45, 2.35, 2.7, False, .04)
    k.ikkuna(10.3, 11.35, 2.45, 3.25, False, .14)
    k.saleikko(8.6, 9.1, 4.0, 4.4)
    vihrea_kentta(k, -1, 6.6)
    k.monikulmio([(-13.3, 1.62), (-8.2, 1.62), (-8.35, 1.96), (-13.3, 1.96)], NAUHA)
    ovi(k, -6.6)
    k.ikkuna(-10.6, -9.5, 2.14, 3.0)
    k.saleikko(-11.8, -10.4, 4.0, 4.65)
    for f in (-5.95, -7.6, 3.45, 5.3):
        k.ikkuna(f - .22, f + .22, 3.78, 4.6, True, .12)
    k.laatikko(-4.7, 2.3, 2.42, 2.8, NAUHA)
    ikkunat(k, -1.3 + np.arange(-2, 2.1) * 1.75)
    k.vaaka(-14, 14, 1.25, (60, 64, 66), .03)
    k.vaaka(-14, 11.8, 3.66, (84, 82, 80), .03)
    k.monikulmio([(11.95, 1.0), (11.98, 1.0), (11.45, 3.6), (11.42, 3.6)], (40, 42, 42))  # keulamoduulin sauma
    k.monikulmio([(11.42, 3.6), (11.45, 3.6), (10.6, 4.6), (10.57, 4.6)], (40, 42, 42))
    k.lika(11)
    vaunun_paaty(a.pera)
    p = a.keula
    p.rgb[:] = VARIT["harmaa"]
    p.laatikko(-1.8, 1.8, 1.2, 3.62, VALK)
    p.laatikko(-1.8, 1.8, 3.62, 5.4, (152, 149, 145), karheus=.5)
    p.monikulmio([(-1.12, 2.2), (1.12, 2.2), (.98, 3.6), (-.98, 3.6)], (26, 29, 32), karheus=.06)
    p.monikulmio([(-1.02, 2.3), (1.02, 2.3), (.9, 3.3), (-.9, 3.3)], (52, 64, 72), karheus=.05)
    p.monikulmio([(-.02, 2.22), (.03, 2.22), (.42, 3.0), (.37, 3.0)], (16, 16, 16))
    p.laatikko(-.2, .2, 3.4, 3.53, (225, 228, 228), .04, karheus=.1)
    p.laatikko(-.72, .72, 1.42, 1.9, (70, 190, 40), .04)
    for s in (1, -1):
        p.laatikko(*sorted((s * .78, s * 1.5)), 1.42, 1.9, NAUHA, .03)
        p.laatikko(*sorted((s * .8, s * 1.34)), 1.46, 1.86, (222, 224, 222), .05, karheus=.1)
        p.laatikko(*sorted((s * .9, s * 1.08)), 1.56, 1.76, (250, 250, 244), .09, karheus=.05)
        p.laatikko(*sorted((s * 1.14, s * 1.3)), 1.58, 1.74, (176, 28, 28), .08, karheus=.1)
    for i in range(3):
        p.laatikko(-.35, .35, 4.5 + i * .09, 4.54 + i * .09, (60, 60, 58))
    p.lika(13, .05)
    return a


def edo(a, hieno):
    m = Malli(a)
    n = 6 if hieno else 3
    tasot = [(1.15, 1.6, 0, .02), (1.9, 1.6, 0, .0), (2.15, 1.6, 0, .10), (3.5, 1.6, 0, .62), (3.62, 1.6, .08, .68), (4.3, 1.45, .4, 1.05),
             (4.7, 1.36, .62, 1.45), (4.95, 1.2, .78, 1.9), (5.12, .95, .95, 2.5), (5.2, .6, 1.2, 3.2)]
    m.runko([(z, hw, ek, ep, (1.15 + ek * .3, min(.42 + ep * .35, hw * .7)), (.1 + ep * .6, .12 + ep * .5), .22)
             for z, hw, ep, ek in tasot], -12.95, 13.0, n=n)
    vaunun_alusta(m, hieno, True)
    m.runko([(z, hw, e, 0, (1.1, .5), KULMA, .2) for z, hw, e in ((.55, 1.42, .5), (1.16, 1.6, .03))], 12.2, 13.0, n=n)
    m.puskurit(12.75, 1)
    m.taso([(12.6, -1.3, .2), (13.1, 0, .2), (12.9, 0, .58), (12.5, -1.3, .58)], "alusta", True)
    m.taso([(13.1, 0, .2), (12.6, 1.3, .2), (12.5, 1.3, .58), (12.9, 0, .58)], "alusta", True)
    return m


# ------------------------------------------------------------------ vienti
MALLIT = {"juna_sr3": ("Juna Sr3 veturi", sr3_maalaus, sr3),
          "juna_ed": ("Juna Ed kaksikerrosvaunu", ed_maalaus, ed),
          "juna_edo": ("Juna Edo ohjausvaunu", edo_maalaus, edo)}
TARKAT = tuple(MALLIT)  # näiden tekstuurit ovat täysikokoisia, muiden puolet pienempiä


def materiaali(nimi, kuvat):
    mat = bpy.data.materials.new(nimi)
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    t = {}
    for p, im in kuvat.items():
        t[p] = nt.nodes.new("ShaderNodeTexImage")
        t[p].image = im
    nt.links.new(t["albedo"].outputs["Color"], b.inputs["Base Color"])
    ero = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t["comp"].outputs["Color"], ero.inputs["Color"])
    nt.links.new(ero.outputs["Green"], b.inputs["Roughness"])
    nt.links.new(ero.outputs["Blue"], b.inputs["Metallic"])
    nt.links.new(t["emis"].outputs["Color"], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 1.0
    return mat


def vie(ob, kansio, tiedosto):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    polku = os.path.join(kansio, tiedosto + ".gltf")
    bpy.ops.export_scene.gltf(filepath=polku, use_selection=True, export_format="GLTF_SEPARATE", export_yup=True,
                              export_apply=True, export_animations=False, export_cameras=False, export_lights=False,
                              export_image_format="AUTO", export_texture_dir="")
    with open(polku, encoding="utf8") as t:
        g = json.load(t)
    for im in g.get("images", []):
        nimi = os.path.basename(im["uri"])
        ylim = os.path.join(kansio, im["uri"])
        if os.path.exists(ylim):
            os.remove(ylim)  # sama kuva on jo texture-kansiossa
        im["uri"] = nimi
        if not os.path.exists(os.path.join(kansio, "..", "texture", nimi)):
            raise RuntimeError(f"tekstuuri puuttuu: {nimi}")
    for m in g["materials"]:
        m.setdefault("extensions", {})["ASOBO_material_emissive"] = {
            "emissiveDayMultiplier": 0.0, "emissiveNightMultiplier": 4.0}
    g.setdefault("extensionsUsed", []).append("ASOBO_material_emissive")
    with open(polku, "w", encoding="utf8") as t:
        json.dump(g, t)


def rakenna(vain=()):
    """vain: rakentaa uudelleen vain nämä mallit ja jättää muut ennalleen."""
    if vain:
        for nimi in vain:
            shutil.rmtree(os.path.join(OBJEKTIT, nimi), ignore_errors=True)
    elif os.path.isdir(OBJEKTIT):
        shutil.rmtree(OBJEKTIT)
    import lumi
    import valot
    obt, paadyt = [], {}
    for nimi, (otsikko, maalaa, tee) in MALLIT.items():
        if vain and nimi not in vain:
            continue
        juuri = os.path.join(OBJEKTIT, nimi)
        os.makedirs(os.path.join(juuri, "model"))
        atlas = maalaa()
        mat = materiaali(nimi, atlas.tallenna(nimi, os.path.join(juuri, "texture"), nimi not in TARKAT))
        for lod, hieno in ((0, True), (1, False)):
            ob = tee(atlas, hieno).objekti(f"{nimi}_LOD{lod}", mat)
            vie(ob, os.path.join(juuri, "model"), ob.name)
            xs = [v.co for v in ob.data.vertices]
            print(f"MALLI {ob.name}: {sum(len(p.vertices) - 2 for p in ob.data.polygons)} kolmiota, pituus "
                  f"{max(v.y for v in xs) - min(v.y for v in xs):.2f}, leveys {2 * max(v.x for v in xs):.2f}, "
                  f"korkeus {max(v.z for v in xs):.2f}, alin {min(v.z for v in xs):.2f}")
            if lod == 0:
                obt.append(ob)
                paadyt[otsikko] = valot.paadyt(nimi, ob)
            else:
                bpy.data.objects.remove(ob)
        mallitiedostot(juuri, nimi, otsikko, ((0, 72), (1, 0)))
    if vain:
        return obt
    valot.rakenna(OBJEKTIT)
    lumi.rakenna(OBJEKTIT)
    kirjoita(os.path.join(JUURI, "valot.json"), json.dumps(paadyt, ensure_ascii=False, indent=1))
    return obt


def mallitiedostot(juuri, nimi, otsikko, lodit):
    """Mallin xml- ja cfg-tiedostot. lodit: [(numero, pienin koko ruudulla)]."""
    rivit = "".join(f'    <LOD minSize="{koko}" ModelFile="{nimi}_LOD{n}.gltf"/>\n' for n, koko in lodit)
    kirjoita(os.path.join(juuri, "model", f"{nimi}.xml"),
             f'<?xml version="1.0" encoding="utf-8"?>\n<ModelInfo version="1.1" guid="{{{uuid.uuid5(NS, nimi)}}}">\n'
             f'  <LODS>\n{rivit}  </LODS>\n</ModelInfo>\n')
    kirjoita(os.path.join(juuri, "model", "model.cfg"), f"[models]\nnormal={nimi}.xml\n")
    kirjoita(os.path.join(juuri, "texture", "texture.cfg"), "[fltsim]\nfallback.1=..\\..\\..\\..\\texture\n")
    kirjoita(os.path.join(juuri, "sim.cfg"),
             f"[VERSION]\nMajor=1\nMinor=0\n\n[fltsim.0]\ntitle={otsikko}\nmodel=\ntexture=\n\n"
             "[General]\ncategory=StaticObject\n\n[contact_points]\nwheel_radius=0\nstatic_pitch=0.0\nstatic_cg_height=0\n")


def kirjoita(polku, teksti):
    os.makedirs(os.path.dirname(polku), exist_ok=True)
    with open(polku, "w", encoding="utf8", newline="\r\n") as t:
        t.write(teksti)


def projekti():
    kirjoita(os.path.join(JUURI, "junat-project.xml"), f'''<?xml version="1.0" encoding="utf-8"?>
<Project Version="2" Name="{PAKETTI}" FolderName="Packages" MetadataFolderName="PackagesMetadata">
    <OutputDirectory>.</OutputDirectory>
    <TemporaryOutputDirectory>_PackageInt</TemporaryOutputDirectory>
    <Packages>
        <Package>PackageDefinitions\\{PAKETTI}.xml</Package>
    </Packages>
</Project>
''')

    def ryhma(nimi, tyyppi, lahde, kohde):
        return f'''        <AssetGroup Name="{nimi}">
            <Type>{tyyppi}</Type>
            <Flags>
                <FSXCompatibility>false</FSXCompatibility>
            </Flags>
            <AssetDir>{lahde}\\</AssetDir>
            <OutputDir>{kohde}\\</OutputDir>
        </AssetGroup>
'''
    ryhmat = ryhma("ContentInfo", "ContentInfo", f"PackageDefinitions\\{PAKETTI}\\ContentInfo", f"ContentInfo\\{PAKETTI}")
    for n in sorted(os.listdir(OBJEKTIT)):
        ryhmat += ryhma(n, "SimObject", f"PackageSources\\SimObjects\\GroundVehicles\\{n}", f"SimObjects\\GroundVehicles\\{n}")
    kirjoita(os.path.join(JUURI, "PackageDefinitions", PAKETTI + ".xml"), f'''<?xml version="1.0" encoding="utf-8"?>
<AssetPackage Version="0.1.0">
    <ItemSettings>
        <ContentType>MISC</ContentType>
        <Title>Suomalaiset junat</Title>
        <Manufacturer></Manufacturer>
        <Creator>Harrasteprojekti</Creator>
    </ItemSettings>
    <Flags>
        <VisibleInStore>false</VisibleInStore>
        <CanBeReferenced>false</CanBeReferenced>
    </Flags>
    <AssetGroups>
{ryhmat}    </AssetGroups>
</AssetPackage>
''')


def kuvaa(obt):
    """Esikatselukuvat ja paketin pikkukuva."""
    sc = bpy.context.scene
    motit = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    sc.render.engine = next((m for m in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT") if m in motit), motit[0])
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (.55, .68, .85, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = .7
    bpy.ops.object.light_add(type="SUN", rotation=(.75, .25, 2.2))
    bpy.context.object.data.energy = 3
    for m in bpy.data.materials:
        m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 0
        m.use_backface_culling = True  # kuten simussa: väärin päin olevat pinnat näkyvät aukkoina
    bpy.ops.mesh.primitive_plane_add(size=600)
    maa = bpy.data.materials.new("maa")
    maa.use_nodes = True
    maa.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (.16, .15, .13, 1)
    bpy.context.object.data.materials.append(maa)
    for ob in obt:
        ob.hide_render = True
    loco, vaunu, ohjaus = obt[:3]
    e = os.path.join(JUURI, "esikatselu")
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    from mathutils import Vector

    def ota(nimi, paikka, kohde, mm, koko=(1600, 800)):
        cam.location = paikka
        cam.rotation_euler = (Vector(kohde) - Vector(paikka)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = mm
        sc.render.resolution_x, sc.render.resolution_y = koko
        sc.render.filepath = nimi
        sc.render.image_settings.file_format = "JPEG" if nimi.endswith("jpg") else "PNG"
        bpy.ops.render.render(write_still=True)
    # muu kalusto yksitellen koontikuviin
    W, H, sar = 800, 340, 2
    muut = obt[3:]
    for sivu in range(0, len(muut), 8):
        osa = muut[sivu:sivu + 8]
        rivit = math.ceil(len(osa) / sar)
        arkki = np.ones((rivit * H, sar * W, 4), np.float32)
        for i, ob in enumerate(osa):
            ob.hide_render = False
            p = os.path.join(e, "_osa.png")
            ota(p, (-15, -24, 7.5), (0, -.6, 1.9), 36, (W, H))
            ob.hide_render = True
            im = bpy.data.images.load(p)
            x, y = (i % sar) * W, (rivit - 1 - i // sar) * H
            arkki[y:y + H, x:x + W] = np.array(im.pixels[:], np.float32).reshape(H, W, 4)
            bpy.data.images.remove(im)
            os.remove(p)
        im = bpy.data.images.new("arkki", sar * W, rivit * H)
        im.pixels.foreach_set(arkki.ravel())
        im.filepath_raw, im.file_format = os.path.join(e, f"kalusto{sivu // 8 + 1}.png"), "PNG"
        im.save()
    for ob in (loco, vaunu, ohjaus):
        ob.hide_render = False
    f = 9.5 + 13.2
    vaunu.location.y = f        # taaksepäin = +Y
    v2 = vaunu.copy()
    sc.collection.objects.link(v2)
    v2.location.y = f + P
    ohjaus.location.y = f + 2 * P
    ohjaus.rotation_euler.z = math.pi
    ota(os.path.join(e, "veturi.png"), (-11, -19, 3.2), (0, -1.5, 2), 35)
    ota(os.path.join(e, "kylki.png"), (-38, 12, 5), (0, 12, 2.4), 28)
    ota(os.path.join(e, "ohjausvaunu.png"), (11, f + 2 * P + 25, 3.4), (0, f + 2 * P + 5, 2.4), 35)
    ota(os.path.join(e, "ilmasta.png"), (-60, -45, 45), (0, 34, 0), 40)
    ota(os.path.join(JUURI, "PackageDefinitions", PAKETTI, "ContentInfo", "Thumbnail.jpg"),
        (-11, -19, 3.2), (0, -1.5, 2), 30, (412, 170))


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sys.path.insert(0, JUURI)
    import kalusto
    MALLIT.update(kalusto.MALLIT)
    vain = [x[7:] for x in sys.argv if x.startswith("--vain=")]
    obt = rakenna(vain)
    if vain:
        print("VALMIS")
        return
    projekti()
    kuvaa(obt)
    import lumi
    lumi.kuvaa(JUURI)
    print("VALMIS")


if __name__ == "__main__":
    sys.path.insert(0, JUURI)
    import rakenna_mallit  # valot.py ja kalusto.py käyttävät samaa moduulia
    rakenna_mallit.main()
