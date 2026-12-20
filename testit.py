"""Testit ilman simulaattoria: python testit.py"""
import math
import random
import re
import struct
import unittest
from pathlib import Path

import simconnect as sc
from mittaus import Keskeytys, Mittaaja
from rata import Linja, etaisyys, metreina
from tasoitus import KALTEVUUS_MAX, ratkaise, tasoita
from testijuna import Ajo, Rata, Tahti, aja, intercity, keskikohdat


def maasto(lat, lon):
    return 20 + 300 * (lat - 60.5) + 5 * math.sin(lon * 900)


class FakeSim:
    """Kuten simu: luonti kestää, ja korkeus on aluksi 0."""

    def __init__(self, rikki=()):
        self.t, self.jono, self.obj, self.rikki, self.eniten = 0.0, [], {}, rikki, 0

    def kello(self):
        return self.t

    def nuku(self, s):
        self.t += 0.016

    def seuraa(self, obj, paalla=True):
        pass

    def ota_haltuun(self, obj):
        pass

    def listaa_ajoneuvot(self):
        self.jono.append(("lista", [("Viallinen Asobo cone", ""), ("Asobo car", "")], 0, 1))

    def luo(self, nro, malli, livery, lat, lon, alt, maassa):
        if "Viallinen" in malli:
            self.jono.append(("virhe", 22, ("luo", nro)))
            return
        self.obj[500 + nro] = (self.t, lat, lon)
        self.eniten = max(self.eniten, len(self.obj))
        self.jono.append(("luotu", nro, 500 + nro))

    def poista(self, obj):
        self.obj.pop(obj)

    def tapahtumat(self):
        ulos, self.jono = self.jono, []
        ulos.append(("data", 1, (60.51, 22.26, 50.0, 48.0)))
        for o, (alku, lat, lon) in self.obj.items():
            if round(lat, 6) not in self.rikki:
                ulos.append(("data", o, (lat, lon, 80.0, maasto(lat, lon) if self.t - alku > .5 else 0.0)))
        return ulos


class Testit(unittest.TestCase):
    def test_vakiot_vastaavat_sdk_otsikkoa(self):
        otsikko = Path(sc.etsi_dll()).parents[1] / "include" / "SimConnect.h"
        t = re.sub(r"//.*", "", otsikko.read_text(encoding="utf8", errors="replace"))

        def jasenet(nimi):
            runko = re.search(r"SIMCONNECT_ENUM " + nimi + r"\s*(?::\s*\w+\s*)?\{(.*?)\};", t, re.S).group(1)
            arvot, n = {}, -1
            for osa in re.findall(r"(SIMCONNECT_\w+)\s*(?:=\s*(\w+))?", runko):
                n = int(osa[1], 0) if osa[1] else n + 1
                arvot[osa[0]] = n
            return arvot
        r = jasenet("SIMCONNECT_RECV_ID")
        for nimi, arvo in (("EXCEPTION", sc.ID_EXCEPTION), ("OPEN", sc.ID_OPEN), ("QUIT", sc.ID_QUIT),
                           ("EVENT_FRAME", sc.ID_FRAME),
                           ("SIMOBJECT_DATA", sc.ID_SIMOBJECT_DATA), ("ASSIGNED_OBJECT_ID", sc.ID_ASSIGNED),
                           ("ENUMERATE_SIMOBJECT_AND_LIVERY_LIST", sc.ID_SIMOBJECT_LIST)):
            self.assertEqual(r["SIMCONNECT_RECV_ID_" + nimi], arvo, nimi)
        self.assertEqual(jasenet("SIMCONNECT_SIMOBJECT_TYPE")["SIMCONNECT_SIMOBJECT_TYPE_GROUND"], sc.TYPE_GROUND)
        self.assertEqual(jasenet("SIMCONNECT_DATATYPE")["SIMCONNECT_DATATYPE_FLOAT64"], sc.FLOAT64)
        self.assertEqual(jasenet("SIMCONNECT_PERIOD")["SIMCONNECT_PERIOD_VISUAL_FRAME"], sc.PERIOD_VISUAL_FRAME)

    def test_viestien_purku(self):
        b = struct.pack("<10I4d", 72, 1, 8, 7, 42, 1, 0, 1, 1, 4, 60.5, 22.2, 80.0, 48.0)
        self.assertEqual(sc.pura(b), ("data", 42, (60.5, 22.2, 80.0, 48.0)))
        self.assertEqual(sc.pura(struct.pack("<5I", 20, 1, 12, sc.REQ_LUO + 3, 99)), ("luotu", 3, 99))
        self.assertEqual(sc.pura(struct.pack("<6I", 24, 1, 1, 22, 77, 0)), ("virhe", 22, 77))
        b = struct.pack("<7I", 540, 1, 38, 2, 1, 0, 1) + b"Auto".ljust(256, b"\0") + b"Sin".ljust(256, b"\0")
        self.assertEqual(sc.pura(b), ("lista", [("Auto", "Sin")], 0, 1))
        self.assertEqual(sc.C.sizeof(sc.InitPos), 56)

    def test_mittaus(self):
        pisteet = [{"lat": 60.50 + i * 2e-4, "lon": 22.25 + i * 1e-4} for i in range(60)]
        f = FakeSim(rikki={round(pisteet[7]["lat"], 6)})
        m = Mittaaja(f, f.kello, f.nuku, lambda *_: None)
        m.paikanna()
        malli, o1 = m.valitse_malli(None, 60.4, 22.2, 80)
        self.assertEqual(malli[0], "Asobo car")
        m.poista(o1)
        tulos = {}
        hylatyt = m.mittaa(malli, pisteet, tulos, rinnan=4)
        self.assertEqual(sorted(tulos), [i for i in range(60) if i != 7])
        self.assertEqual(hylatyt, {"ei luotu": 0, "ei vakaa": 1})
        for i, (h, _) in tulos.items():
            self.assertAlmostEqual(h, maasto(pisteet[i]["lat"], pisteet[i]["lon"]), places=6)
        self.assertFalse(f.obj)
        self.assertLessEqual(f.eniten, 4)
        self.assertEqual(m.mittaa(("Viallinen", ""), pisteet[:2], {}), {"ei luotu": 2, "ei vakaa": 0})

    def test_ei_jaa_jumiin_ilman_korkeuksia(self):
        pisteet = [{"lat": round(60.5 + i * 1e-3, 6), "lon": 22.2} for i in range(50)]
        f = FakeSim(rikki={p["lat"] for p in pisteet})
        m = Mittaaja(f, f.kello, f.nuku, lambda *_: None)
        m.paikanna()
        with self.assertRaises(Keskeytys):
            m.mittaa(("Asobo car", ""), pisteet, {})
        self.assertFalse(f.obj)

    def test_keskeytys_siivoaa(self):
        f = FakeSim()
        m = Mittaaja(f, f.kello, f.nuku, lambda *_: None)
        m.paikanna()

        def keskeyta(*_):
            raise KeyboardInterrupt
        tulos = {}
        with self.assertRaises(KeyboardInterrupt):
            m.mittaa(("Asobo car", ""), [{"lat": 60.5 + i * 1e-3, "lon": 22.2} for i in range(9)], tulos,
                     edistyminen=keskeyta)
        self.assertEqual(len(tulos), 1)
        self.assertFalse(f.obj)

    def test_ratkaisija(self):
        r = random.Random(2)
        n, lam = 30, 50.0
        w, y = [r.choice([0, 1, .4]) for _ in range(n)], [r.gauss(0, 3) for _ in range(n)]
        w[0] = w[9] = w[20] = 1
        z = ratkaise(w, y, lam)
        g = [w[i] * (z[i] - y[i]) for i in range(n)]  # gradientin pitää olla nolla
        for i in range(n - 2):
            q = lam * (z[i] - 2 * z[i + 1] + z[i + 2])
            g[i] += q
            g[i + 1] -= 2 * q
            g[i + 2] += q
        self.assertLess(max(map(abs, g)), 1e-6)

    def test_tasoitus_ohittaa_sillan_ja_piikin(self):
        s = [i * 20.0 for i in range(200)]
        oikea = [30 + 0.005 * x for x in s]
        r = random.Random(3)
        maa = [v + r.gauss(0, .1) for v in oikea]
        for i in range(98, 104):
            maa[i] -= 12  # joki
        maa[50] += 8      # yksittäinen piikki
        maa[150] = None
        z = tasoita(s, maa, [{"tyyppi": "silta", "alku": 1960, "loppu": 2060}])
        self.assertLess(max(abs(a - b) for a, b in zip(z, oikea)), 0.4)

    def test_kaltevuus_rajataan(self):
        s = [i * 20.0 for i in range(200)]
        maa = [20 + (0.02 * (x - 1500) if 1500 < x < 2000 else 10 if x >= 2000 else 0) for x in s]
        z = tasoita(s, maa, [])
        self.assertLess(max(abs(b - a) / 20 for a, b in zip(z, z[1:])), KALTEVUUS_MAX * 1.03)
        self.assertLess(abs(z[0] - 20) + abs(z[-1] - 30), 0.1)

    def rata(self, rakenteet=()):
        # Suora pohjoiseen ja 300 m säteinen kaarre, nousu 10 promillea
        ky, kx = metreina(60.45)
        p = [(0, y) for y in range(0, 1000, 20)]
        p += [(300 - 300 * math.cos(a / 100), 1000 + 300 * math.sin(a / 100)) for a in range(0, 158, 4)]
        linja = Linja([(60.45 + y / ky, 22.26 + x / kx) for x, y in p])
        s = [linja.pituus * i / 80 for i in range(81)]
        return Rata(linja, s, [10 + .01 * x for x in s], rakenteet)

    def test_vaunut_seuraavat_rataa(self):
        r = self.rata([{"tyyppi": "tunneli", "alku": 100, "loppu": 200}])
        lat, lon, h, pitch, hdg = r.vaunu(500, 20)
        self.assertAlmostEqual(h, 15, places=3)
        self.assertAlmostEqual(pitch, -0.573, places=2)  # ylämäessä nokka ylös = negatiivinen
        self.assertAlmostEqual(min(hdg, 360 - hdg), 0, places=3)
        self.assertAlmostEqual(r.vaunu(150, 20)[2], 11.5 - 15, places=3)
        for s in range(1050, 1400, 25):
            q = r.vaunu(s, 20)
            self.assertLess(r.linja.projisoi(q[:2])[1], 0.35)
            self.assertAlmostEqual(q[4], math.degrees((s - 1000) / 300), delta=2)

    def test_ajo_pysyy_radalla(self):
        ajo, ennen, v, kaannot = Ajo(100, 1300, 20), 100, 0, 0
        for _ in range(60 * 400):
            s = ajo.askel(1 / 60)
            self.assertTrue(100 <= s <= 1300)
            self.assertLess(abs(s - ennen), 20 / 60 + 1e-6)
            self.assertLess(abs(ajo.v - v), 0.15)
            kaannot += ajo.seiso == 10.0 and v > 0
            ennen, v = s, ajo.v
        self.assertGreaterEqual(kaannot, 3)

    def test_tahti_tasaa(self):
        r, t = random.Random(4), Tahti()
        askeleet = [t.askel(i / 60 + r.uniform(0, .006)) for i in range(1000)]
        self.assertAlmostEqual(sum(askeleet), 999 / 60, delta=.01)
        self.assertLess(max(askeleet[200:]) - min(askeleet[200:]), .004)

    def test_juna_ajaa_ja_siivoaa(self):
        class JunaSim(FakeSim):
            paikat = {}

            def tilaa_ruudut(self):
                pass

            def aseta(self, obj, *a):
                self.paikat[obj] = a

            def tapahtumat(self):
                return super().tapahtumat() + [("ruutu",)]
        f = JunaSim()
        m = Mittaaja(f, f.kello, f.nuku, lambda *_: None)
        m.paikanna()
        r, juna = self.rata(), intercity(3)
        self.assertGreater(aja(m, r, juna, 60, 1.0, kesto=40, perf=f.kello), 1000)
        self.assertFalse(f.obj)
        s = [r.linja.projisoi(a[:2])[0] for a in f.paikat.values()]
        self.assertGreater(s[0], 200)
        k = keskikohdat(juna)
        self.assertEqual(len(s), 5)
        for i in range(4):
            self.assertAlmostEqual(s[i] - s[i + 1], k[i + 1] - k[i], delta=.15)
        suunnat = [a[5] for a in f.paikat.values()]  # vain ohjausvaunu kulkee perä edellä
        erot = [abs((x - suunnat[0] + 180) % 360 - 180) for x in suunnat]
        self.assertTrue(all(e < 30 for e in erot[:4]) and erot[4] > 150, erot)

    def test_linja(self):
        l = Linja([(60.5, 22.2), (60.51, 22.2), (60.51, 22.22)])
        self.assertAlmostEqual(etaisyys((60.5, 22.2), l.kohta(400)), 400, places=3)
        s, d = l.projisoi((60.505, 22.2001))
        self.assertAlmostEqual(s, l.s[1] / 2, delta=1)
        self.assertAlmostEqual(d, 5.5, delta=.1)


if __name__ == "__main__":
    unittest.main()
