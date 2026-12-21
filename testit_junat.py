"""Reaaliaikaisten junien testit ilman simua ja verkkoa: python testit_junat.py"""
import math
import re
import json
import struct
import tempfile
import unittest
from pathlib import Path

import aikataulut
import katkot
import linjaus
import liikenne
import aanet
import keksityt
import junat
import lumitila
import maasto
import ratapiha
import seisovat
import sillat
from liikenne import juna_kokoonpanosta
from pimeys import aurinko, pimeys
from rata import etaisyys, metreina
from seuranta import Profiili, Reitti, Seuranta, laske_profiili, rakennettuun
from simconnect import REQ_KAYTTAJA, REQ_LUE, pura
from verkko import Verkko


def verkko():
    """Suora päärata itään ja siitä 500 m kohdalla vaihteesta erkaneva sivuraide. Yksikkö metri."""
    ky, kx = metreina(60.45)

    def g(tunniste, pisteet):
        return {"geometry": {"type": "LineString", "coordinates": [(60.45 + y / ky, 22.26 + x / kx) for x, y in pisteet]},
                "properties": {"tunniste": tunniste}}
    haara = [(500 + x, 0.00015 * x * x if x < 300 else 13.5 + .09 * (x - 300)) for x in range(0, 1500, 20)]
    v = Verkko([g("paa", [(x, 0) for x in range(0, 4001, 50)]), g("haara", haara)])
    return v, lambda x, y=0.0: (60.45 + y / ky, 22.26 + x / kx)


class ReaaliaikaTestit(unittest.TestCase):
    def test_vaihde_ja_kaantyminen(self):
        v, q = verkko()
        m, palat, d = v.reitti((("paa", 0), 100.0, 1), ("haara", 0), 200.0, 2000)
        self.assertAlmostEqual(m, 600, delta=1)
        self.assertEqual([p[0][0] for p in palat], ["paa", "haara"])
        # haaralta pääradalle takaisinpäin pääsee, mutta vaihteessa ei voi tehdä U-käännöstä
        self.assertIsNotNone(v.reitti((("haara", 0), 200.0, -1), ("paa", 0), 100.0, 2000))
        self.assertIsNone(v.reitti((("haara", 0), 200.0, -1), ("paa", 0), 900.0, 2000))
        self.assertEqual([p[0][0] for p in v.jatka(("paa", 0), 100.0, 1, 2000)], ["paa", "paa"])

    def test_juna_seuraa_haaraa(self):
        v, q = verkko()
        s = Seuranta(v)
        for i in range(12):  # 20 m/s, sijainti 5 s välein; vaihde kohdassa 500 m
            x = 200 + 100 * i
            y = 0 if x < 500 else 0.00015 * (x - 500) ** 2 if x < 800 else 13.5 + .09 * (x - 800)
            self.assertTrue(s.lisaa(5.0 * i, q(x, y), 20.0))
        r = s.reitti(150)
        self.assertEqual([p[0][0] for p in r.palat], ["paa", "haara"])
        S, nopeus = r.keula(47.5)
        self.assertAlmostEqual(nopeus, 20, delta=.5)
        self.assertLess(etaisyys(r.kohta(S), q(1150, 45)), 3)
        self.assertLess(etaisyys(r.kohta(S - 800), q(350)), 4)
        S1, _ = r.keula(55 + 10)  # ennuste jatkuu samalla nopeudella
        self.assertAlmostEqual(S1 - r.pisteet[-1].s, 200, delta=1)
        self.assertEqual(r.keula(55 + 500)[1], 0)

    def test_toistuva_vanha_paikka_ohitetaan(self):
        v, q = verkko()
        s = Seuranta(v)
        for t, x in ((0, 100), (5, 200), (10, 200), (15, 200), (20, 500)):
            s.lisaa(t, q(x), 20.0)
        self.assertEqual([p.t for p in s.arvaukset[0].pisteet], [0, 5, 20])
        self.assertTrue(s.lisaa(25, q(540), 0.0) and s.lisaa(30, q(540), 0.0))  # oikea pysähdys kelpaa

    def test_suunnan_vaihto(self):
        v, q = verkko()
        s = Seuranta(v)
        for i in range(5):
            s.lisaa(5 * i, q(2000 + 100 * i), 20.0)
        polvi = s.polvi
        for i in range(8):
            s.lisaa(100 + 5 * i, q(2300 - 100 * i), 20.0)
        self.assertNotEqual(s.polvi, polvi)
        self.assertEqual(s.arvaukset[0].paikka[2], -1)

    def test_profiili_reitilla(self):
        v, q = verkko()
        s = Seuranta(v)
        for i in range(8):
            s.lisaa(5 * i, q(1500 + 100 * i), 20.0)
        r = s.reitti(150)
        pr, osuus = laske_profiili(r, 0, 700, lambda a, i: 10 + .005 * i * 20 if i % 2 == 0 else None)
        self.assertGreater(osuus, .95)
        self.assertAlmostEqual(pr.korkeus(350), 10 + .005 * 1850, delta=.05)

    def test_kayttajan_kone_tunnistetaan(self):
        def viesti(pyynto, obj):
            return struct.pack("<10I4d", 72, 0, 8, pyynto, obj, 1, 0, 0, 1, 4, 60.2, 24.9, 300.0, 20.0)
        self.assertEqual(pura(viesti(REQ_KAYTTAJA, 1)), ("data", 0, (60.2, 24.9, 300.0, 20.0)))
        self.assertEqual(pura(viesti(REQ_LUE + 77, 77))[1], 77)

    def test_kokoonpanot(self):
        o = {"locomotives": [{"location": 1, "locomotiveType": "Sr2"}],
             "wagons": [{"location": 3, "wagonType": "Edo", "length": 2740}, {"location": 2, "wagonType": "Ed", "length": 2640}]}
        self.assertEqual([x.malli[0][5:8] for x in juna_kokoonpanosta(o)], ["Sr2", "Ed ", "Edo"])
        self.assertTrue(juna_kokoonpanosta(o)[-1].perä_edellä)
        def yksi(tyyppi, n=1):
            return {"locomotives": [{"location": i + 1, "locomotiveType": tyyppi} for i in range(n)],
                    "wagons": [{"location": i + 1, "wagonType": tyyppi, "length": 1} for i in range(n)]}
        for tyyppi, n, yksikoita, pituus in (("Sm5", 2, 8, 150.4), ("Sm3", 1, 6, 159.9), ("Sm7", 1, 4, 106.4), ("Sm4", 3, 6, 163.2),
                                             ("Dm12", 2, 2, 50.4)):
            j = juna_kokoonpanosta(yksi(tyyppi, n))
            self.assertEqual(len(j), yksikoita, tyyppi)
            self.assertAlmostEqual(sum(x.pituus for x in j), pituus, delta=.2)
            if tyyppi != "Dm12":
                self.assertEqual((j[0].perä_edellä, j[-1].perä_edellä), (False, True))
        yojuna = {"locomotives": [{"location": 1, "locomotiveType": "Sr1"}],
                  "wagons": [{"location": 2 + i, "wagonType": w, "length": 2640} for i, w in enumerate(("CEmt", "Edm", "Rx", "Gd"))]}
        self.assertEqual([x.malli[0][5:8] for x in juna_kokoonpanosta(yojuna)], ["Sr1", "Eil", "Ed ", "Eil", "Gd "])

    def test_tavarajuna(self):
        junat = [juna_kokoonpanosta(None, "Cargo", f"2026-12-19/{i}") for i in range(300)]
        vaunut = [[v for v in j if "veturi" not in v.malli[0]] for j in junat]
        puu = sorted(len(j) for j in vaunut if set(j) == {liikenne.PUUVAUNU})
        muut = [len(j) for j in vaunut if set(j) != {liikenne.PUUVAUNU}]
        self.assertEqual((min(muut), max(muut)), (20, 30))
        self.assertEqual((puu[0], puu[len(puu) // 2], puu[-1]), (23, 25, 26))
        self.assertEqual(junat[7], juna_kokoonpanosta(None, "Cargo", "2026-12-19/7"))
        self.assertGreater(len({v.malli for j in junat for v in j}), 8)
        for laji in ("Commuter", "Long-distance", "Locomotive", "Shunting", "On-track machines", None):
            self.assertTrue(juna_kokoonpanosta(None, laji, "x"))

    def test_tavarajunan_veturi_sahkon_mukaan(self):
        for sahko, kielletyt in ((False, {"Sr1", "Sr3"}),):
            for i in range(60):
                veturit = {v.malli[0][5:8] for v in liikenne.tavarajuna(f"x{i}", sahko) if "veturi" in v.malli[0]}
                self.assertTrue(veturit and not veturit & kielletyt)

    def test_seisova_letka_mahtuu_vapaalle_osalle(self):
        ky, kx = metreina(60.45)

        def g(tunniste, pisteet):
            return {"geometry": {"type": "LineString", "coordinates": [(60.45 + y / ky, 22.26 + x / kx) for x, y in pisteet]},
                    "properties": {"tunniste": tunniste, "paaraide": tunniste == "r0", "sahkoistetty": False}}
        # viisi vierekkäistä raidetta, joista r1 yhtyy päissään r0:aan; r3:n vieressä on laituri kohdasta 400 m
        raiteet = [g("r0", [(0, 0), (800, 0)]), g("r1", [(0, 0), (100, 5), (700, 5), (800, 0)])]
        raiteet += [g(f"r{i}", [(100, 5 * i), (700, 5 * i)]) for i in (2, 3, 4)]
        v = Verkko(raiteet, laiturit=[g("laituri", [(500, 17), (700, 17)])])
        self.assertFalse(seisovat.ratapihalla(v, ("r0", 0)))
        self.assertTrue(seisovat.ratapihalla(v, ("r1", 0)))
        a, b = seisovat.vapaa_vali(v, ("r1", 0))
        self.assertTrue(80 < a < 100 and 700 < b < 725, (a, b))
        self.assertLess(seisovat.vapaa_vali(v, ("r3", 0))[1], 400)
        letka = seisovat.Letka(v, ("r1", 0), (a, b), "2026-12-19", False)
        self.assertTrue(a <= letka.takana and letka.edessa <= b)
        self.assertFalse({"Sr1", "Sr2", "Sr3"} & {x.malli[0][5:8] for x in letka.vaunut})

    def test_profiili_siirtyy_mallinnetuille_kiskoille(self):
        s = [20.0 * i for i in range(40)]
        z = rakennettuun(s, [10.0] * 40, [(20.0 * i, 10.5) for i in range(10, 21)])
        self.assertTrue(all(abs(h - 10.5) < 1e-9 for h in z[10:21]))
        self.assertEqual((z[0], z[39]), (10.0, 10.0))
        self.assertLess(max(abs(a - b) for a, b in zip(z, z[1:])), .12)

    def test_nopean_junan_profiili_ulottuu_nakyvaan_junaan(self):
        """Juna näytetään 18 s myöhässä: korkeudet pitää olla laskettu sielläkin, muuten juna irtoaa kiskoista."""
        ky, kx = metreina(60.45)
        raide = {"geometry": {"type": "LineString", "coordinates": [(60.45, 22.26), (60.45, 22.26 + 12000 / kx)]},
                 "properties": {"tunniste": "r", "paaraide": True, "sahkoistetty": True}}
        v = Verkko([raide])

        class K:
            def hae(self, a, i):
                return 10 + .01 * i * 20  # nousee 1 %

            valmis = hae

            def tallenna(self):
                pass
        li = liikenne.Liikenne(K(), 12000, 10, kello=lambda: 1000.0)
        li.viive, li.kayttaja, li._verkko = 18.0, (60.45, 22.26), v
        x = liikenne.Seurattu(v)
        x.juna, x.nimi = juna_kokoonpanosta(None, "Cargo", "a"), "T 1"
        for t in range(850, 1001, 5):
            x.seuranta.lisaa(float(t), (60.45, 22.26 + (50 * (t - 850) + 1000) / kx), 50.0)
        li._seuratut = {"a": x}
        li.laske()
        tila, = li.tilat.values()
        pituus = sum(w.pituus for w in x.juna)
        for aika in (1000.0, 982.0, 971.0):
            keula = tila.reitti.keula(aika)[0]
            for S in (keula, keula - pituus):
                lon = tila.reitti.kohta(S)[1]
                self.assertAlmostEqual(tila.profiili.korkeus(S), 10 + .01 * (lon - 22.26) * kx, delta=.15)

    def test_mallit_on_rakennettu(self):
        """Jokaiselle ohjelman käyttämälle mallille on pakettilähteissä samanniminen malli."""
        sim = Path(__file__).parent / "mallit" / "PackageSources" / "SimObjects" / "GroundVehicles"
        if not sim.exists():
            self.skipTest("malleja ei ole rakennettu")
        nimet = {r[6:] for f in sim.glob("*/sim.cfg") for r in f.read_text(encoding="utf8").splitlines() if r.startswith("title=")}
        kaytetyt = {x.malli[0] for o in vars(liikenne).values() for x in (o if isinstance(o, list) else [o]) if isinstance(x, liikenne.Vaunu)}
        self.assertEqual(kaytetyt | {junat.VALO_ETU[0], junat.VALO_TAKA[0], junat.VALO_ETU_YO[0], junat.VALO_TAKA_YO[0], junat.KAARI[0],
                                     *junat.VALO_VAIHDOT} | {junat.lumimalli(i, p)[0] for i in (-1, 0) for p in (0, 1, 2)}, nimet)
        self.assertEqual(kaytetyt, set(json.loads(junat.VALOT.read_text(encoding="utf8"))))

    def test_valot_junan_paissa(self):
        """Ajovalot tulevat junan keulaan ja takavalot perään, vaikka vaunu kulkisi perä edellä."""
        asetukset = {}

        class N:
            nosto = .15
            valopaikat = {"a": (9.0, 10.0, 1.5, None)}

            class sim:
                aseta = staticmethod(lambda obj, *x: asetukset.__setitem__(obj, x))
        ky, kx = metreina(60.45)
        for perä, etu, taka in ((False, 9.0, 10.0), (True, 10.0, 9.0)):
            j = object.__new__(junat.NakyvaJuna)
            j.n, j.valot = N, {junat.VALO_ETU: 1, junat.VALO_TAKA: 2}
            v = liikenne.Vaunu(("a", ""), 20.0, 10.0, perä)
            # kulkusuunta itään, ylämäki 1 %: keula on ylempänä
            for malli, s in ((junat.VALO_ETU, 1), (junat.VALO_TAKA, -1)):
                j._valo(malli, v, 60.45, 22.26, 50.0, -math.degrees(math.atan(.01)), 90.0, s)
            la, lo, h, pitch, _, hdg = asetukset[1]
            self.assertAlmostEqual((lo - 22.26) * kx, etu, 3)
            self.assertAlmostEqual(h, 51.65 + .01 * etu, 4)
            self.assertEqual(hdg, 90.0)
            la, lo, h, pitch, _, hdg = asetukset[2]
            self.assertAlmostEqual((lo - 22.26) * kx, -taka, 3)
            self.assertAlmostEqual(h, 51.65 - .01 * taka, 4)
            self.assertEqual(hdg, 270.0)

    def test_aani_vaimenee_ja_suunta(self):
        self.assertGreater(aanet.voimakkuudet(50, 30, False)[0], 3 * aanet.voimakkuudet(300, 30, False)[0])
        self.assertEqual(aanet.voimakkuudet(5000, 30, True), (0.0, 0.0))
        self.assertEqual(aanet.voimakkuudet(50, 0, True)[0], 0.0)
        self.assertGreater(aanet.voimakkuudet(50, 0, True)[1], aanet.voimakkuudet(50, 0, False)[1])
        j = object.__new__(junat.NakyvaJuna)
        ky, kx = metreina(60.45)
        # juna 100 m itään, kulkee pohjoisesta kohti etelää
        j.paikat, j.v, j.diesel = [(60.45, 22.26 + 100 / kx, 50.0), (60.45 + 100 / ky, 22.26 + 100 / kx, 50.0)], 20.0, False
        d, pan, v, kohti, _ = j.kuuluvuus((60.45, 22.26, 50.0, 48.0), 0.0)
        self.assertAlmostEqual(d, 100, 1)
        self.assertAlmostEqual(pan, 1, 3)
        self.assertAlmostEqual(kohti, 0, 1)
        self.assertAlmostEqual(j.kuuluvuus((60.45, 22.26, 50.0, 48.0), 180.0)[1], -1, 3)
        self.assertGreater(j.kuuluvuus((60.44, 22.26 + 100 / kx, 50.0, 48.0), 0.0)[3], 19)

    def test_siltojen_palat(self):
        self.assertEqual(sillat.yhdistetyt([("silta", 50, 60), ("ylikulku", 0, 9), ("silta", 10, 30), ("silta", 31, 40)]),
                         [(10, 40), (50, 60)])
        tuet = sillat.pilarit(100, 307)
        self.assertEqual((tuet[0], tuet[-1]), (100, 307))
        self.assertLess(max(y - x for x, y in zip(tuet, tuet[1:])), 1.5 * sillat.PILARIVALI)
        self.assertEqual({r["otsikko"] for r in ratapiha.siltapalat()}, {m for _, m in sillat.PALAT} | {sillat.PILARI})

    def test_pihat_maisemassa(self):
        """Jokaisella maisemaan sijoitetulla pihamallilla on malli, ja junat.py ei luo samoja pihoja itse."""
        import tempfile
        import pihat
        from junat import lataa_radat
        scene = pihat.JUURI / "PackageSources" / "scene" / "maa_pihat.xml"
        if not scene.exists():
            self.skipTest("pihoja ei ole laskettu")
        import re
        paikat = re.findall(r'LibraryObject name="([^"]+)"', scene.read_text(encoding="utf8"))
        mallit = {pihat.guid(p.stem) for p in pihat.KIRJASTO.glob("*.gltf")}
        self.assertEqual(sorted(paikat), sorted(mallit))
        KANSIO = pihat.KANSIO
        kohteet = [set(re.findall(r"<OutputDir>(scenery[^<]*)<", next((j / "PackageDefinitions").glob("*.xml")).read_text(encoding="utf8")))
                   for j in (pihat.JUURI, KANSIO / "mallit" / "valtarata")]
        self.assertFalse(kohteet[0] & kohteet[1])  # samannimiset BGL:t samassa polussa syrjäyttävät toisensa
        k = type("K", (), {"kiskot": {}})()
        with tempfile.TemporaryDirectory() as d:
            for on, n in ((True, 0), (False, 1)):
                f = Path(d) / "radat.json"
                f.write_text(json.dumps({"kiskot": [], "palat": [1], "maisemassa": on}), encoding="utf8")
                self.assertEqual(len(lataa_radat(k, f)), n)

    def test_rata_ei_kumpuile(self):
        """Raiteet kulkevat asemakannen alta suoraan ja risteävä rata jää sillan alle."""
        ky, kx = metreina(60.2)

        def raide(tunnus, p):
            return {"geometry": {"type": "MultiLineString", "coordinates": [[(60.2 + y / ky, 24.9 + x / kx) for x, y in p]]},
                    "properties": {"tunniste": tunnus}}
        silta = {"geometry": {"type": "MultiLineString", "coordinates": [[(60.2 + 900 / ky, 24.9), (60.2 + 940 / ky, 24.9)]]},
                 "properties": {"tunniste": "s", "ylittavatRaiteet": ["a", "b"]}}
        v = Verkko([raide("a", [(0, 0), (0, 1400)]), raide("b", [(4.5, 0), (4.5, 1400)]),
                           raide("x", [(-500, 920), (500, 920)])], [silta])

        class Maa:
            @staticmethod
            def hae(avain, i):
                if avain[0] == "x":
                    return 14.0
                return 20 + .16 * i + (10 if 400 <= i * 20 <= 540 else 0)  # 8 promillea ja 10 m:n kansi 140 m:n matkalla
        k = linjaus.Linjaus(v, Maa, (60.2 + 700 / ky, 24.9), 800)
        for a in ("a", "b"):
            h = [k((a, 0), s) for s in range(0, 1401, 10)]
            self.assertLess(max(abs(y - 20 - .08 * n) for n, y in enumerate(h)), .3)
            self.assertLess(max(abs(y - x) / 10 for x, y in zip(h, h[1:])), .0135)
        self.assertEqual(len(k.risteykset), 2)
        self.assertGreater(k(("a", 0), 920) - k(("x", 0), 500), 6.3)

    def test_kaistaleet_jattavat_sillan_vapaaksi(self):
        class Verkko:
            rakenteet = staticmethod(lambda avain: [("silta", 200, 260), ("ylikulku", 400, 410)])

        class P_:
            q, ky, kx, verkko = (60.0, 22.0), 111400.0, 55800.0, Verkko
            raiteet = {"r": [(s, 0.0, float(s), 10.0, 0.0) for s in range(0, 601, 20)]}
            sillat = staticmethod(lambda avain: [(200, 260)])
            peitetyt = staticmethod(lambda avain: [])
            kohta = staticmethod(lambda avain, s: [0.0, s, 10.0, 0.0])
        rivit, tark = maasto.kaistaleet(P_)
        tyvi = []
        for r in rivit:
            e = dict(re.findall(r'(\w+)="([^"]*)"', r))
            a, b = ((float(e[k]) - 60) * 111400 for k in ("latitude", "latitude2"))
            self.assertAlmostEqual(float(e["altitude"]), 10 + maasto.MAA, 3)
            self.assertIn("surface", e)
            self.assertFalse(a < 259.9 and b > 200.1, (a, b))
            if e["priority"] == "0":
                tyvi.append((a, b))
                f = float(e["falloff"])
                self.assertTrue(b + f < 202 or a - f > 258 or f <= maasto.SILTALUISKA)
        self.assertAlmostEqual(sum(b - a for a, b in tyvi), 540, 1)
        self.assertTrue(tark)

    def test_lumitila(self):
        import datetime
        x = "".join(f"<gml:pos>{a} {b} </gml:pos><x/><BsWfs:ParameterValue>{v}</BsWfs:ParameterValue>"
                    for a, b, v in ((60.5, 22.3, 12.0), (60.5, 22.3, "NaN"), (60.4, 22.1, -1.0), (62.0, 25.0, 40.0)))
        h = lumitila.pura(x)
        self.assertEqual(sorted(h), [(60.4, 22.1, 0.0), (60.5, 22.3, 12.0), (62.0, 25.0, 40.0)])
        self.assertTrue(8 < lumitila.syvyys((60.49, 22.29), h) < 12)
        self.assertIsNone(lumitila.syvyys((65.0, 25.0), h))
        t = lumitila.Lumitila(loki=lambda x: None, hae=lambda *q: h, tanaan=lambda: datetime.date(2026, 12, 19))
        t.havainnot, t.haettu, t.paikka = h, 0, (60.49, 22.29)
        self.assertTrue(t.paivita((60.49, 22.29), 1))
        t.simu((2, 0, 7, 19))  # simussa on kesä: havainnot eivät päde
        self.assertFalse(t.paivita((60.49, 22.29), 2))
        t.simu((8, 0, 7, 19))  # simussa sataa lunta
        self.assertTrue(t.paivita((60.49, 22.29), 3))
        t.simu((2, 3, 1, 1))
        self.assertTrue(t.paivita((65.0, 25.0), 4))
        self.assertFalse(lumitila.Lumitila("ei").paivita((60.49, 22.29)))

    def test_lumipolly_nopealla_junalla(self):
        class N:
            kayttaja, nro, poistetut, myohassa, pimeys = (60.45, 22.26, 300.0, 40.0), 0, [], set(), 0

            def luo(self, *x):
                self.nro += 1
                return self.nro

            def poista(self, obj, seurattu=True):
                self.poistetut.append(obj)
        j = object.__new__(junat.NakyvaJuna)
        j.lumipimeys, j.lumivoima, j.lumi_loppuu = 0, 0.0, False
        j.n, j.lumi, j.lumiluonnit, j.paikat, j.etaisyys = N(), {}, {}, [(60.45, 22.26, 40.0)], 1000.0
        for maara in (1, 3, 8, 20):
            j.juna, j.v = [None] * maara, 30.0
            j.paivita_lumi(True)
            self.assertEqual(len(j.lumiluonnit), 1 + min(maara, 8))
            self.assertTrue(all(-1 <= i < maara for i in j.lumiluonnit.values()))
            j.lumi, j.lumiluonnit = {-1: 500}, {}
            j.v = 17.0  # hidastuessa pölly säilyy hetken
            j.paivita_lumi(True)
            self.assertTrue(j.lumi)
            j.v = 30.0
            voimat = [j._lumivoima(.05) or j.lumivoima for _ in range(120)]
            self.assertEqual(j.lumivoima, 1.0)
            j.v = 10.0
            j.paivita_lumi(True)
            self.assertTrue(j.lumi)  # häipyy ensin, poistetaan vasta sitten
            voimat += [j._lumivoima(.05) or j.lumivoima for _ in range(160)]
            self.assertEqual(j.lumivoima, 0.0)
            for i in (-1, 0):  # pölly ei hyppää ruutujen välillä
                syvyydet = [junat.lumen_asento(i, w)[0] for w in voimat]
                self.assertLess(max(abs(a - b) for a, b in zip(syvyydet, syvyydet[1:])), .12)
            j.paivita_lumi(True)
            self.assertFalse(j.lumi)
            j.paivita_lumi(True)
            self.assertFalse(j.lumiluonnit)
        j.v = 30.0
        j.paivita_lumi(False)
        self.assertFalse(j.lumiluonnit)

    def test_aurinko_ja_pimeys(self):
        self.assertAlmostEqual(aurinko(60.45, 22.26, 172, 10.55 * 3600), 53.0, 0)  # juhannus, keskipäivä Turussa
        self.assertAlmostEqual(aurinko(60.45, 22.26, 353, 10.45 * 3600), 6.1, 0)   # joulukuun puoliväli
        self.assertAlmostEqual(aurinko(60.45, 22.26, 353, (13 + 26 / 60) * 3600), -.8, delta=.6)  # auringonlasku 15.26
        self.assertEqual([pimeys(h) for h in (20, 0, -10)], [0, 1, 2])
        self.assertEqual((pimeys(1.2, 1), pimeys(1.2, 0), pimeys(-4.8, 2)), (1, 0, 2))

    def test_automaattikaynnistys(self):
        """Muiden ohjelmien rivit säilyvät merkilleen, ja poisto palauttaa tiedoston entiselleen."""
        import autostart as A
        muut = "    <Launch.Addon>\r\n        <Name>Toinen ä</Name>\r\n        <Path>C:\\a & b.exe</Path>\r\n    </Launch.Addon>\r\n".replace("&", "&amp;")
        python = Path("C:\\Pelit & ä ☃\\python.exe")
        for merkisto in ("utf-8", "utf-8-sig", "windows-1252"):
            alku = (A.POHJA.replace("\n", "\r\n").replace("utf-8", merkisto.replace("-sig", "")).replace("</SimBase", muut + "</SimBase")).encode(merkisto)
            with tempfile.TemporaryDirectory() as d:
                f = Path(d) / "exe.xml"
                f.write_bytes(alku)
                for _ in range(2):  # toinen kerta ei lisää samaa riviä uudelleen
                    A.aseta(f, True, python)
                    self.assertTrue(A.kaytossa(f))
                r = A.ET.fromstring(f.read_bytes())
                self.assertEqual([x.findtext("Name") for x in r.findall("Launch.Addon")], ["Toinen ä", "Kiskoilla"])
                self.assertEqual(r.findall("Launch.Addon")[1].findtext("Path"), str(python))
                A.aseta(f, False, python)
                self.assertEqual(f.read_bytes(), alku)
                f.write_bytes(b"<rikki")
                self.assertRaises(A.ET.ParseError, A.aseta, f, True, python)
                self.assertEqual(f.read_bytes(), b"<rikki")
                f.unlink()
                A.aseta(f, False, python)
                self.assertFalse(f.exists())
                A.aseta(f, True, python)
                self.assertTrue(A.kaytossa(f))

    def test_lennon_vaihto(self):
        """Valvottu silmukka päättyy, kun kone ei ole enää Suomessa, muuten se jatkuu."""
        for paikka, loppuu in (((60.2, 24.9, 300.0, 20.0), False), ((0.0, 0.0, 0.0, 0.0), True), ((40.6, -73.8, 300.0, 3.0), True)):
            kello = [0.0]
            sim = type("S", (), {"seuraa": lambda s, o: None, "tilaa_ruudut": lambda s: None})()
            n = type("N", (), {"sim": sim, "kayttaja": paikka, "liikenne": type("L", (), {"mitattavat": []})(), "ruutuja": 1, "loki": lambda s, x: None,
                               "lue": lambda s: True, "ruutu": lambda s, t: None, "paivita_junat": lambda s: None, "siivoa": lambda s: None,
                               "anturit": type("A", (), {"askel": lambda s, *x: None})()})()
            ajo = lambda: junat.aja(n, 30, lambda: kello[0], lambda s: kello.__setitem__(0, kello[0] + .5), 1e9, valvo=True)
            self.assertRaises(junat.LentoLoppui, ajo) if loppuu else self.assertEqual(ajo(), 1)

    def test_valokaari_virroittimessa(self):
        """Kaari syttyy ajolangan korkeudelle virroittimen kohdalle, lepattaa ja sammuu maan alle."""
        asetukset = []

        class N:
            nosto, lunta = .15, True

            class sim:
                aseta = staticmethod(lambda obj, *x: asetukset.append(x))
        ky, kx = metreina(60.45)
        for perä, itään in ((False, 6.0), (True, -6.0)):
            asetukset.clear()
            j = object.__new__(junat.NakyvaJuna)
            j.n, j.kaari, j.virroittimet, j.v, j.kipina, j.palaa = N, 7, [(0, 6.0)], 40.0, None, False
            j.juna = [liikenne.Vaunu(("a", ""), 20.0, 10.0, perä)]
            for i in range(60 * 600):
                j._kipinoi(i / 60, {0: (60.45, 22.26, 50.0, 0.0, 90.0)})
            paalla = [x for x in asetukset if x[2] > 50]
            self.assertTrue(40 < len(paalla) < 3000, len(paalla))
            self.assertTrue(all(abs(x[2] - 56.25) < .01 and abs((x[1] - 22.26) * kx - itään) < .01 for x in paalla))
            j.kipina = (0, 0, 0, 6.0)
            j._kipinoi(700, {0: (60.45, 22.26, 50.0, 0.0, 90.0)})
            self.assertFalse(j.palaa)
            self.assertLess(asetukset[-1][2], 0)

    def test_lyhyt_tunneli_ei_piilota_junaa(self):
        ky, kx = metreina(60.0)

        def viiva(tunnus, a, b, **p):
            return {"geometry": {"type": "MultiLineString", "coordinates": [[(60.0, 22.0 + s / kx) for s in (a, b)]]},
                    "properties": {"tunniste": tunnus, **p}}
        for pituus, tyyppi, alas in ((180, "kate", 0.0), (600, "tunneli", 30.0)):
            raide = viiva("r", 0, 1000)
            tunneli = viiva("t", 200, 200 + pituus, ylittavatRaiteet=["r"], alittavatRaiteet=[])
            v = Verkko([raide], (), [tunneli])
            avain = next(iter(v.linjat))
            self.assertEqual([x[0] for x in v.rakenteet(avain)], [tyyppi])
            r = Reitti(v, 0.0, [(avain, 0.0, 1000.0)], [])
            pr = Profiili(0.0, 100.0, [50.0] * 11)
            self.assertAlmostEqual(r.vaunu(300, 18, pr)[2], 50.0 - alas, 6)

    def test_maa_ei_puhkaise_pengerta(self):
        pisteet = [(x * 20.0, y * 5.0, 40 + (1.5 if x == 10 and y == 2 else 0)) for x in range(21) for y in range(5)]
        kentta = ratapiha.Kentta(pisteet)
        self.assertLess(max(h - kentta(x, y) for x, y, h in pisteet), ratapiha.VARA + 1e-6)
        self.assertLess(abs(kentta(0, 0) - 40), .01)

    def test_keksityt_sailiojunat(self):
        ky, kx = metreina(60.35)
        k = keksityt.Sailiojunat([(60.35, 25.1 + x / kx) for x in range(0, 27001, 100)])
        nahdyt, ennen = set(), {}
        for t in range(1_700_000_000, 1_700_000_000 + 48 * 3600, 5):
            xs = k.sijainnit(t)
            self.assertLessEqual(len(xs), 1)
            for x in xs:
                nro, q = x["trainNumber"], x["location"]["coordinates"][::-1]
                self.assertTrue(k.oma(nro))
                if nro in ennen:  # ei hyppyjä
                    self.assertLess(etaisyys(ennen[nro], q), 5 * keksityt.NOPEUS[1] + 1)
                ennen[nro] = q
                nahdyt.add(nro)
        self.assertTrue(9 <= len(nahdyt) <= 11)  # 5 vuorokaudessa
        juna = k.juna(min(nahdyt))
        self.assertEqual(juna, k.juna(min(nahdyt)))
        vaunut = [v for v in juna if v is liikenne.SAILIOVAUNU]
        self.assertTrue(20 <= len(vaunut) <= 30 and len(juna) - len(vaunut) in (1, 2))
        # oikea juna radalla estää lähdön, Keravan pääradalla kulkeva ei
        lahto = k.vuoro(98000)[0]
        oikea = lambda m: [{"location": {"coordinates": k.kohta(m)[::-1]}}]
        self.assertEqual(len(k.sijainnit(lahto + 60, oikea(1000))), 1)
        k.paatos = {}
        self.assertEqual(k.sijainnit(lahto + 60, oikea(15000)), [])


class KatkoTestit(unittest.TestCase):
    """Sijaintikatkot, siirtoajot, tavarajunien raiteet ja rakennusten kohdat."""

    def test_osuuden_nimet(self):
        for a, b in (("ErV0104/V0108", "V104/V108"), ("LLH_711", "Ak711"), ("198_251", "Ak198/251"), ("V015ab", "ErV0015"), ("001", "Er001")):
            self.assertEqual(katkot.normaali(a), katkot.normaali(b))
        self.assertNotEqual(katkot.normaali("V101"), katkot.normaali("101"))

    def seuranta(self):
        v, q = verkko()
        s = Seuranta(v)
        for t in range(0, 31, 5):
            s.lisaa(1000 + t, q(100 + 20 * t), 20.0)
        return s, q  # hetkellä 1030 paikassa 700, 20 m/s

    def test_katko_jatkuu_asemalle(self):
        s, q = self.seuranta()
        S0 = s.reitti(100).pisteet[-1].s
        self.assertAlmostEqual(s.reitti(100).keula(1300)[0] - S0, 800, delta=2)  # ilman aikataulua pysähtyy
        s.ohje = [katkot.Rivi(q(3000), 1030 + 115, True)]
        r = s.reitti(100)
        S, v = r.keula(1090)
        self.assertGreater(S - S0, 1100)
        S, v = r.keula(1400)
        self.assertAlmostEqual(S - S0, 2350, delta=60)  # keskikohta asemalla
        self.assertEqual(v, 0)
        ss = [r.keula(1030 + t)[0] for t in range(300)]
        self.assertTrue(all(b >= a - 1e-6 for a, b in zip(ss, ss[1:])))

    def test_raideosuus_ankkuroi_ja_gps_palaa(self):
        s, q = self.seuranta()
        polvi = s.polvi
        self.assertTrue(s.lisaa_osuus(1130, [[q(2500), q(3200)]]))
        self.assertAlmostEqual(s.arvaukset[0].pisteet[-1].s - s.arvaukset[0].pisteet[-2].s, 1800, delta=3)
        self.assertFalse(s.lisaa_osuus(1140, [[q(2400), q(3200)]]))  # osuudella jo
        self.assertTrue(s.lisaa(1133, q(2440), 20.0))  # GPS näyttää junan hieman taaempana
        self.assertTrue(s.lisaa(1143, q(2640), 20.0))
        self.assertEqual(s.polvi, polvi)
        self.assertFalse(s.ankkuri)

    def test_mahdoton_hyppy_vahvistetaan(self):
        s, q = self.seuranta()
        self.assertFalse(s.lisaa(1035, q(2500), 20.0))
        self.assertTrue(s.lisaa(1040, q(900), 20.0))
        for t, x, ok in ((1045, 2500, False), (1050, 2600, False), (1055, 2700, True)):
            self.assertEqual(s.lisaa(t, q(x), 20.0), ok)

    def test_siirtoajo_ja_seisonnat(self):
        def rivi(tyyppi, klo, raide, asema=None, toteuma=None):
            r = {"type": tyyppi, "scheduledTime": f"2026-12-21T{klo}:00Z", "actualTime": toteuma and f"2026-12-21T{toteuma}:00Z", "commercialTrack": raide}
            return {**r, "station": {"shortCode": asema}} if asema else r

        def juna(nro, laji, *rivit):
            return {"trainNumber": nro, "cancelled": False, "trainType": {"trainCategory": {"name": laji}}, "timeTableRows": list(rivit)}
        hki = [juna(1, "Long-distance", rivi("ARRIVAL", "10:00", "7")), juna(2, "Commuter", rivi("ARRIVAL", "10:30", "8")),
               juna(3, "Long-distance", rivi("DEPARTURE", "11:20", "007")), juna(60001, "Shunting", rivi("DEPARTURE", "10:40", "007")),
               juna(60002, "Shunting", rivi("ARRIVAL", "11:00", "7"))]
        tavara = [juna(2001, "Cargo", rivi("DEPARTURE", "15:00", "605", "IMT"), rivi("ARRIVAL", "20:00", "006", "JY")),
                  juna(2002, "Cargo", rivi("DEPARTURE", "05:00", "1", "KEM", "05:01"), rivi("ARRIVAL", "09:00", "605", "IMT", "09:10"))]

        def hae(osoite, aika=0, lahetys=None):
            k = lahetys["query"]
            return {"data": {"x": [] if "2026-12-21" not in k else hki if "HKI" in k else tavara}}, None
        a, nyt = aikataulut.Aikataulut(hae), aikataulut.aika("2026-12-21T10:45:00Z")
        self.assertEqual(a.pari("2026-12-21", 60001, nyt)[1:], (1, True))
        self.assertEqual(a.pari("2026-12-21", 60002, nyt)[1:], (3, False))
        self.assertEqual([(x.asema, x.raide, x.nro, x.saapunut) for x in a.seisonnat(nyt)], [("IMT", "605", 2002, True), ("IMT", "605", 2001, False)])

    def test_kaannettyna(self):
        j = liikenne.kaannettyna([liikenne.SR2, liikenne.KERROSVAUNU, liikenne.perin(liikenne.OHJAUSVAUNU)])
        self.assertEqual([v.malli for v in j], [liikenne.OHJAUSVAUNU.malli, liikenne.KERROSVAUNU.malli, liikenne.SR2.malli])
        self.assertFalse(j[0].perä_edellä)

    def test_rakennus_jaa_muokkaamatta(self):
        ky, kx = 111412.0, 111412.0 * math.cos(math.radians(60.2))
        q = lambda x, y: (60.2 + y / ky, 24.9 + x / kx)
        talo = [q(0, 0), q(40, 0), q(40, 30), q(0, 30)]

        def rivi(x0, x1, y):
            (a, b), (c, d) = q(x0, y), q(x1, y)
            return (f'  <Rectangle width="5.4" falloff="14.0" latitude="{a:.8f}" longitude="{b:.8f}" altitude="10.000" '
                    f'latitude2="{c:.8f}" longitude2="{d:.8f}" altitude2="12.000" priority="0" surface="x" precision="TRUE"/>')
        u = [maasto.KAISTALE.search(x) for x in maasto.rajaa_rakennukset([rivi(-100, 100, 15)], [talo])]
        for m in u:
            for i in (8, 14):
                x = (float(m[i]) - 24.9) * kx
                self.assertFalse(-3 < x < 43)
        self.assertAlmostEqual(float(u[0][10]), 10, delta=.01)
        self.assertAlmostEqual(float(u[-1][16]), 12, delta=.01)
        self.assertEqual(maasto.rajaa_rakennukset([rivi(-100, 100, 200)], [talo]), [rivi(-100, 100, 200)])
        vieressa = maasto.KAISTALE.search(maasto.rajaa_rakennukset([rivi(5, 35, 40)], [talo])[0])
        self.assertLess(float(vieressa[4]), 14)


if __name__ == "__main__":
    unittest.main()
