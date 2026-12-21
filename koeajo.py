"""Koeajo oikealla junadatalla mutta ilman simua: python koeajo.py [lat lon kesto]

Simua esittää yksinkertainen korvike, jonka maasto on keksitty. Tulostaa, kuinka sulavasti junat liikkuvat.
"""
import math
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

import junat
import seuranta
from liikenne import Korkeudet, Liikenne
from rata import etaisyys


def maasto(lat, lon):
    return 40 + 8 * math.sin(lat * 900) + 6 * math.sin(lon * 500)


class ValeSim:
    """Luo, poistaa ja siirtää objekteja kuten simu, 40 ruutua sekunnissa."""

    def __init__(self, lat, lon, hz=40):
        self.q, self.hz = (lat, lon, 300.0, maasto(lat, lon)), hz
        self.obj, self.jono, self.seurattu, self.n = {}, [], set(), 100
        self.seuraava = time.perf_counter()
        self.jaljet, self.enimmillaan, self.asetuksia = defaultdict(list), 0, 0

    def luo(self, nro, malli, livery, lat, lon, alt, maassa):
        self.n += 1
        self.valoja = getattr(self, "valoja", 0) + malli.startswith("Juna valo")
        self.lunta = getattr(self, "lunta", 0) + malli.startswith("Juna lumi")
        self.obj[self.n] = [malli, lat, lon, alt, maasto(lat, lon)]
        self.enimmillaan = max(self.enimmillaan, len(self.obj))
        self.jono.append((time.perf_counter() + .15, ("luotu", nro, self.n)))

    def ota_haltuun(self, obj):
        assert obj in self.obj
    jaadyta = ota_haltuun

    def seuraa(self, obj, paalla=True):
        (self.seurattu.add if paalla else self.seurattu.discard)(obj)

    def lue_kone(self):
        self.jono.append((0, ("kone", (0.0, 0.0, 90.0, 0.0))))

    def lue_saa(self):
        self.jono.append((0, ("saa", (8.0, 0.0, 12.0, 19.0, 353.0, 61200.0))))

    def tilaa_ruudut(self):
        pass

    def aseta(self, obj, lat, lon, alt, pitch, bank, hdg):
        o = self.obj[obj]
        o[1:4] = lat, lon, alt
        self.asetuksia += 1
        self.jaljet[obj].append((time.perf_counter(), lat, lon, alt, pitch, hdg))

    def poista(self, obj):
        del self.obj[obj]
        self.seurattu.discard(obj)

    def tapahtumat(self):
        nyt, ulos = time.perf_counter(), []
        ulos += [t for a, t in self.jono if a <= nyt]
        self.jono = [x for x in self.jono if x[0] > nyt]
        if nyt >= self.seuraava:
            self.seuraava = max(self.seuraava + 1 / self.hz, nyt - .05)
            for o in self.seurattu:
                ulos.append(("data", o, self.q if o == 0 else (*self.obj[o][1:4], self.obj[o][4])))
            ulos.append(("ruutu",))
        return ulos


def main():
    sys.stdout.reconfigure(encoding="utf8", errors="replace")
    lat, lon, kesto = [float(x) for x in (sys.argv[1:] + ["60.20", "24.93", "120"][len(sys.argv) - 1:])]

    class Arg:
        nosto, viive, sade, junia = .15, 18.0, 12.0, 10
    sys.setswitchinterval(.001)
    with tempfile.TemporaryDirectory() as k:
        sim, kork = ValeSim(lat, lon), Korkeudet(Path(k) / "k.sqlite")
        lk = Liikenne(kork, Arg.sade * 1000, Arg.junia, seisojat=junat.Suunnittelija(kork, junat.SEISOVIEN_SADE, 200),
                      sillat=junat.Siltasuunnittelija(kork, junat.SILTOJEN_SADE, 250))
        n = junat.Nayttamo(sim, lk, kork, ("anturi", ""), True, Arg)
        n.valopaikat = junat.json.loads(junat.VALOT.read_text(encoding="utf8"))

        class Aanet:
            enintaan = 0

            def aseta(self, d):
                self.enintaan = max(self.enintaan, len(d))
                self.lahin = min((x for x in d.values()), default=None)
        n.aanet = Aanet()
        n.lumitila = junat.Lumitila()
        ajat, alkup = [], n.ruutu

        def mitattu(nyt):
            t = time.perf_counter()
            alkup(nyt)
            ajat.append(time.perf_counter() - t)
        n.ruutu = mitattu
        nimet, liiku = {}, junat.NakyvaJuna.liiku

        def valvottu(j, tila, aika, dt):
            S, polvi, kohta = j.S, j.polvi, j.paikat[0][:2] if j.paikat else None
            liiku(j, tila, aika, dt)
            nimet.update({o: tila.nimi for o in j.objektit})
            uusi = tila.reitti.kohta(j.S - j.keskikohdat[0])
            if kohta and (polvi, tila.nimi) not in nimet and etaisyys(kohta, uusi) > 15 and j.etaisyys < junat.LAHELLA:
                p = tila.reitti.pisteet
                nimet[polvi, tila.nimi] = 1
                print(f"  ! {tila.nimi}: {etaisyys(kohta, uusi):.0f} m, S {S:.0f} -> {j.S:.0f}, polvi {polvi} -> {j.polvi}, "
                      f"reitti {tila.reitti.alku:.0f}..{tila.reitti.loppu:.0f}, viimeiset "
                      f"{[(round(x.t - aika, 1), round(x.s), round(x.v * 3.6)) for x in p[-5:]]} palat {[(a[0][-6:], round(x), round(y)) for a, x, y in tila.reitti.palat][-6:]}")
        ohi = seuranta.Seuranta._ohi

        def ohi2(s, t, q, v):
            print(f"  ohi {id(s) % 1000} {time.strftime('%H:%M:%S', time.gmtime(t))} {q} {v * 3.6:.0f} km/h, edellinen {s.edellinen}, lähellä "
                  f"{[(round(d, 1), a[0][-6:], round(x)) for d, a, x in s.verkko.lahella(q, 30)]}, paikat {[(a.paikka[0][0][-6:], round(a.paikka[1]), a.paikka[2], round(a.hinta)) for a in s.arvaukset]}")
            return ohi(s, t, q, v)
        seuranta.Seuranta._ohi = ohi2
        junat.NakyvaJuna.liiku = valvottu
        lk.aloita()
        try:
            junat.aja(n, kesto, tiivistys=20)
            for k in list(lk.seisojat.letkat.values())[:8]:
                print(f"  {k.raide[0][-6:]}: {len(k.vaunut)} vaunua {k.takana:.0f}..{k.edessa:.0f} m, {', '.join(sorted({v.malli[0][5:] for v in k.vaunut}))}")
            print(f"Valoja {sim.valoja}, lumipilviä {sim.lunta}, ääniä enintään {n.aanet.enintaan}, lähin {n.aanet.lahin}")
            print(f"Siltoja {len(lk.sillat.sillat)}, valmiina {len(lk.sillat.valmiit)}, pituudet "
                  f"{sorted(round(s.b - s.a) for s in lk.sillat.valmiit)}")
            print(f"Letkoja {len(lk.seisojat.letkat)}, valmiina {len(lk.seisojat.valmiit)}, oikeiden junien tieltä poistettu {len(lk.seisojat.kaytossa)}")
        finally:
            lk.lopeta()
            kork.sulje()
    ajat.sort()
    print(f"\nRuutuja {len(ajat)}, laskenta p50 {ajat[len(ajat) // 2] * 1000:.1f} ms, p99 {ajat[int(len(ajat) * .99)] * 1000:.1f} ms, "
          f"max {ajat[-1] * 1000:.1f} ms. Objekteja enimmillään {sim.enimmillaan}, jäljellä {len(sim.obj)}")
    hypyt = kaikki = 0
    for o, j in sim.jaljet.items():
        kiiht, pysty, kaannos = [], [], []
        for a, b in zip(j, j[1:]):
            dt = b[0] - a[0]
            d = etaisyys(a[1:3], b[1:3])
            kaikki += 1
            if d > 5 + 70 * dt:
                hypyt += 1
                print(f"  hyppy {d:.0f} m, {nimet.get(o)} objekti {o}, hetki {b[0] - j[0][0]:.1f} s")
            elif dt < .2:
                pysty.append(abs(b[3] - a[3]) / max(dt, .01))
                kaannos.append(abs((b[5] - a[5] + 180) % 360 - 180))
        pysty.sort(), kaannos.sort()
        if pysty and (pysty[int(len(pysty) * .99)] > 3 or kaannos[-1] > 5):
            print(f"  objekti {o}: pystynopeus p99 {pysty[int(len(pysty) * .99)]:.1f} m/s max {pysty[-1]:.1f}, käännös max {kaannos[-1]:.1f} astetta")
    print(f"Siirtoja {kaikki}, hyppyjä {hypyt}")


if __name__ == "__main__":
    main()
