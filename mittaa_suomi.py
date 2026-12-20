r"""Mittaa simun maan korkeutta näytteinä koko Suomen radoilta, jotta avoin korkeusmalli voidaan kohdistaa simuun.

Simu auki: python mittaa_suomi.py. Kone siirtyy mittauksen ajaksi ja palautetaan lopuksi. Keskeytys: Ctrl+C tai tiedosto
data\suomi_seis. Sama komento jatkaa siitä, mihin jäätiin.
"""
import math
import sys
import time
from pathlib import Path

import suomi
from liikenne import Korkeudet
from mittaus import Keskeytys
from rata import etaisyys, metreina
from ratapiha import LEIJUNTAKORKEUS, Kierros
from siirto import Siirtaja
from simconnect import Sim, SimVirhe
from tasoitus import rakenteella
from verkko import lataa_verkko

KANSIO = Path(__file__).parent
SEIS = KANSIO / "data" / "suomi_seis"
TIHEYDET = (12000.0, 5000.0)  # m: näytepaikkojen väli ensimmäisellä ja toisella kierroksella
NAYTTEITA, SADE, VALI = 12, 160.0, 20.0
ERA, TAUKO = 15, 40.0


class Harvennus:
    """Muistaa pisteet ja kertoo, onko jokin niistä lähempänä kuin väli."""

    def __init__(self, vali):
        self.vali, self.solut = vali, {}

    def _solu(self, q):
        return math.floor(q[0] * 111400 / self.vali), math.floor(q[1] * 111400 * math.cos(math.radians(round(q[0]))) / self.vali)

    def lahella(self, q):
        a, b = self._solu(q)
        return any(etaisyys(q, p) < self.vali for i in (-1, 0, 1) for j in range(-3, 4) for p in self.solut.get((a + i, b + j), ()))

    def lisaa(self, q):
        self.solut.setdefault(self._solu(q), []).append(q)


def paikat(verkko, tarkat, vali):
    """Näytepaikat, joiden lähellä ei ole vielä mittauksia."""
    h = Harvennus(vali)
    for (a, o, i) in tarkat:
        if i % 10 == 0 and (a, o) in verkko.linjat:
            q = verkko.linjat[a, o].kohta(i * VALI)
            if not h.lahella(q):
                h.lisaa(q)
    ulos = []
    for avain, linja in sorted(verkko.linjat.items(), key=lambda x: -x[1].pituus):
        for s in range(200, int(linja.pituus) - 200, 500):
            q = linja.kohta(s)
            if not h.lahella(q):
                h.lisaa(q)
                ulos.append((q, avain, s))
    return ulos


def nayte(verkko, avain, s):
    linja = verkko.linjat[avain]
    rak = [{"tyyppi": t, "alku": a, "loppu": b} for t, a, b in verkko.rakenteet(avain)]
    ii = [i for i in range(math.ceil((s - SADE) / VALI), int((s + SADE) // VALI) + 1)
          if 0 <= i * VALI <= linja.pituus and not rakenteella(i * VALI, rak, 40, True)]
    return [(avain, i, linja.kohta(i * VALI)) for i in ii[:NAYTTEITA + 4]]


def main():
    sys.stdout.reconfigure(encoding="utf8", errors="replace", line_buffering=True)
    SEIS.unlink(missing_ok=True)
    verkko = lataa_verkko(suomi.lataa_kaikki())
    korkeudet = Korkeudet(KANSIO / "data" / "korkeudet.sqlite")
    k = None
    try:
        k = Kierros(Sim(), korkeudet)
        k.siirtaja = Siirtaja(k.m)
        nyt = k.kone
        for vali in TIHEYDET:
            jono, alku, n, ohi = paikat(verkko, korkeudet.tarkat, vali), time.monotonic(), 0, 0
            yht = len(jono)
            print(f"Väli {vali / 1000:.0f} km: {yht} paikkaa")
            while jono and not SEIS.exists():
                p = min(jono, key=lambda x: etaisyys(nyt, x[0]))
                jono.remove(p)
                pisteet = nayte(verkko, p[1], p[2])
                nyt, n = p[0], n + 1
                if len(pisteet) < 4:
                    continue
                k.siirtaja.siirra(p[0])
                k.m.odota(lambda: False, 6.0)  # maaston pitää ehtiä latautua ennen mittausobjektien luontia
                ed = None
                for _ in range(10):
                    k._leiju(p[0], 1.0)
                    t = k._lue(pisteet)
                    if ed and len(t) > 3 and all(i in ed and abs(t[i][0] - ed[i][0]) < .02 for i in t):
                        for i, (h, d) in t.items():
                            korkeudet.aseta(pisteet[i][0], pisteet[i][1], h, d, tarkka=True)
                        break
                    ed = t
                else:
                    ohi += 1
                if n % ERA == 0:  # tiheät siirrot ovat jumiuttaneet simun, joten se saa välillä levätä
                    k.m.odota(lambda: False, TAUKO)
                if n % 5 == 0:
                    korkeudet.tallenna()
                    kulunut = time.monotonic() - alku
                    print(f"  {n}/{yht}, {kulunut / n:.1f} s paikkaa kohti, jäljellä noin {kulunut / n * (yht - n) / 60:.0f} min, ohitettu {ohi}")
            korkeudet.tallenna()
            if SEIS.exists():
                print("Keskeytetty")
                break
        print("Mittaus päättyi")
    except KeyboardInterrupt:
        print("Keskeytetty")
    except (Keskeytys, SimVirhe, OSError) as e:
        print(f"Virhe: {e}")
    finally:
        korkeudet.tallenna()
        if k and k.siirtaja:
            try:
                k.siirtaja.palauta()
                print("Kone on palautettu lähtöpaikkaan.")
            except (Keskeytys, SimVirhe) as e:
                print(f"Konetta ei saatu palautettua: {e}")
        korkeudet.sulje()


if __name__ == "__main__":
    main()
