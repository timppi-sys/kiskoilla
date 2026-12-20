"""Maanpinnan mittaus apuobjekteilla. Sim voi olla oikea yhteys tai testin korvike."""
import time

from rata import etaisyys

PERILLA_M = 2.0      # objektin pitää olla näin lähellä kohdetta
VAKAA_M = 0.03       # peräkkäisten lukemien suurin ero
LUKEMIA = 5          # näin monta vakaata lukemaa peräkkäin
MIN_ODOTUS = 0.25    # s: ohittaa siirtoa edeltäneet lukemat
AIKARAJA = 6.0       # s per piste
YLHAALLA = 30.0      # m maanpinnan yläpuolella mitattaessa


class Keskeytys(RuntimeError):
    pass


class Mittaaja:
    def __init__(self, sim, kello=time.monotonic, nuku=time.sleep, loki=print):
        self.sim, self.kello, self.nuku, self.loki = sim, kello, nuku, loki
        self.kayttaja = self.asento = None
        self.luodut, self.epaonnistuneet, self.data = {}, set(), {}
        self.objektit = set()
        self.mallit, self.lista_valmis = [], False
        self.nro = 0
        self.hylatyt_luonnit = set()

    def kierros(self):
        self.data = {}
        for t in self.sim.tapahtumat():
            if t[0] == "data":
                if t[1] == 0 or t[1] not in self.objektit:
                    self.kayttaja = t[2]
                else:
                    self.data.setdefault(t[1], []).append(t[2])
            elif t[0] == "luotu":
                self.luodut[t[1]] = t[2]
                self.objektit.add(t[2])
                if t[1] in self.hylatyt_luonnit:  # valmistui vasta aikarajan jälkeen
                    self.sim.poista(t[2])
            elif t[0] == "kone":
                self.asento = t[1]
            elif t[0] == "lista":
                self.mallit += t[1]
                self.lista_valmis = t[2] + 1 >= t[3]
            elif t[0] == "auki":
                self.loki(f"Yhteys: {t[1]} {t[2]}")
            elif t[0] == "sulkeutui":
                raise Keskeytys("Simulaattori suljettiin")
            elif t[0] == "virhe":
                if isinstance(t[2], tuple) and t[2][0] == "luo":
                    self.epaonnistuneet.add(t[2][1])
                else:
                    self.loki(f"  SimConnect-virhe {t[1]} kutsussa {t[2]}")
        self.nuku(0.01)

    def odota(self, ehto, raja):
        loppu = self.kello() + raja
        while not ehto():
            if self.kello() > loppu:
                return False
            self.kierros()
        return True

    def paikanna(self):
        """Odottaa, että käyttäjän kone on maailmassa (ei valikossa)."""
        self.sim.seuraa(0)
        kelpaa = lambda: self.kayttaja and (abs(self.kayttaja[0]) > .5 or abs(self.kayttaja[1]) > .5)
        if not self.odota(kelpaa, 5):
            self.loki("Odotan, että lento on ladattu...")
            while not self.odota(kelpaa, 5):
                pass
        return self.kayttaja

    def luo(self, malli, lat, lon, alt, maassa=False):
        self.nro += 1
        n = self.nro
        self.sim.luo(n, malli[0], malli[1], lat, lon, alt, maassa)
        self.odota(lambda: n in self.luodut or n in self.epaonnistuneet, 8)
        return self.luodut.get(n)

    def valitse_malli(self, toive, lat, lon, alt,
                      sanat=("cone", "chock", "cart", "tug", "car", "truck"), ei=()):
        """Etsii ajoneuvomallin, jonka luonti onnistuu. Palauttaa (malli, objekti)."""
        if toive:
            ehdokkaat = [(toive, "")]
        else:
            self.sim.listaa_ajoneuvot()
            self.odota(lambda: self.lista_valmis, 15)
            if not self.mallit:
                raise Keskeytys("Simulaattori ei palauttanut yhtään ajoneuvomallia")

            def jarj(m):
                nimi = m[0].lower()
                osuma = next((i for i, w in enumerate(sanat) if w in nimi), len(sanat))
                return (any(w in nimi for w in ei), "asobo" not in nimi, osuma, m)
            ehdokkaat = sorted(set(self.mallit), key=jarj)
            self.loki(f"Ajoneuvomalleja {len(ehdokkaat)}")
        for m in ehdokkaat[:12]:
            obj = self.luo(m, lat, lon, alt)
            if obj:
                self.loki(f"Apuobjekti: {m[0]}")
                return m, obj
        raise Keskeytys("Apuobjektin luonti ei onnistunut. Kokeile --malli \"nimi\"")

    def valmistele(self, obj):
        self.sim.ota_haltuun(obj)
        self.sim.seuraa(obj)

    def lue_vakaa(self, obj, tila):
        """Päivittää objektin lukemat. Palauttaa korkeuden, kun se on vakaa."""
        for lat, lon, _, maa in self.data.get(obj, []):
            if self.kello() - tila["alku"] < MIN_ODOTUS:
                continue
            if etaisyys((lat, lon), (tila["lat"], tila["lon"])) > PERILLA_M:
                tila["lukemat"] = []
                continue
            if maa == 0:  # korkeutta ei ole vielä laskettu
                continue
            luk = tila["lukemat"] = (tila["lukemat"] + [maa])[-LUKEMIA:]
            if len(luk) == LUKEMIA and max(luk) - min(luk) <= VAKAA_M:
                return luk[-1]
        return None

    def mittaa(self, malli, pisteet, tulos, rinnan=8, maassa=False, edistyminen=None, korkeus=YLHAALLA):
        """Luo jokaiseen pisteeseen uuden objektin, lukee korkeuden ja poistaa objektin.

        Objektia ei siirretä pisteestä toiseen: simu jättää siirretyn objektin
        GROUND ALTITUDE -arvon vanhaksi jopa kymmeniksi sekunneiksi.
        Täyttää sanakirjan tulos {indeksi: (korkeus, etäisyys koneesta)}.
        """
        jono = list(range(len(pisteet)))
        yritys, tyot = {}, {}
        hylatyt = {"ei luotu": 0, "ei vakaa": 0}

        def uudelleen(i, syy):
            yritys[i] = yritys.get(i, 0) + 1
            if not tulos and sum(yritys.values()) >= 24:
                raise Keskeytys(f"24 yritystä eikä yhtään korkeutta (syy: {syy})")
            if yritys[i] < 3:
                jono.append(i)
            else:
                hylatyt[syy] += 1

        try:
            while jono or tyot:
                while jono and len(tyot) < rinnan:
                    i = jono.pop(0)
                    p = pisteet[i]
                    self.nro += 1
                    self.sim.luo(self.nro, malli[0], malli[1], p["lat"], p["lon"],
                                 self.kayttaja[3] + korkeus, maassa)
                    tyot[self.nro] = {"i": i, "lat": p["lat"], "lon": p["lon"], "obj": None,
                                      "alku": self.kello(), "lukemat": []}
                self.kierros()
                for n, tila in list(tyot.items()):
                    if tila["obj"] is None:
                        if n in self.luodut:
                            tila["obj"], tila["alku"] = self.luodut[n], self.kello()
                            self.valmistele(tila["obj"])
                        elif n in self.epaonnistuneet or self.kello() - tila["alku"] > AIKARAJA:
                            self.hylatyt_luonnit.add(n)
                            del tyot[n]
                            uudelleen(tila["i"], "ei luotu")
                        continue
                    maa = self.lue_vakaa(tila["obj"], tila)
                    if maa is None and self.kello() - tila["alku"] <= AIKARAJA:
                        continue
                    self.poista(tila["obj"])
                    del tyot[n]
                    if maa is None:
                        uudelleen(tila["i"], "ei vakaa")
                    else:
                        tulos[tila["i"]] = (maa, etaisyys(self.kayttaja[:2], (tila["lat"], tila["lon"])))
                        if edistyminen:
                            edistyminen(len(tulos), len(pisteet))
        finally:
            self.siivoa([x["obj"] for x in tyot.values() if x["obj"]])
        return hylatyt

    def poista(self, obj):
        self.sim.seuraa(obj, False)
        self.sim.poista(obj)

    def siivoa(self, objektit):
        for obj in objektit:
            try:
                self.poista(obj)
            except Exception:
                pass
