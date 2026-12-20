"""Käyttäjän koneen siirto mittauksen ajaksi ja palautus lähtöpaikkaan."""
import json
from pathlib import Path

from mittaus import Keskeytys
from rata import etaisyys

PALUU = Path(__file__).parent / "data" / "paluu.json"  # säilyy, jos ohjelma kaatuu kesken kierroksen
KORKEUS = 400.0  # m maanpinnasta


class Siirtaja:
    def __init__(self, mittaaja):
        self.m, self.sim = mittaaja, mittaaja.sim
        if PALUU.exists():
            self.lahto = json.loads(PALUU.read_text(encoding="utf8"))
            print("Edellinen kierros jäi kesken. Kone palautetaan lopuksi sen lähtöpaikkaan.")
            return
        self.m.paikanna()
        self.sim.lue_kone()
        if not self.m.odota(lambda: self.m.asento, 5):
            raise Keskeytys("Koneen asentoa ei saatu luettua")
        lat, lon, alt, maa = self.m.kayttaja
        self.lahto = {"lat": lat, "lon": lon, "alt": alt, "maa": maa, "asento": self.m.asento[:3], "solmut": self.m.asento[3]}
        PALUU.parent.mkdir(exist_ok=True)
        PALUU.write_text(json.dumps(self.lahto), encoding="utf8")

    def _vie(self, lat, lon, alt, asento):
        self.sim.jaadyta(0)
        self.sim.aseta(0, lat, lon, alt, *asento)
        if not self.m.odota(lambda: etaisyys(self.m.kayttaja[:2], (lat, lon)) < 50, 20):
            raise Keskeytys("Koneen siirto ei onnistunut")

    def siirra(self, q, maa=None, korkeus=KORKEUS):
        """Vie koneen kohdan q yläpuolelle leijumaan."""
        self._vie(*q, (maa if maa is not None else 250.0) + korkeus, (0.0, 0.0, 0.0))

    def palauta(self):
        k = self.lahto
        self._vie(k["lat"], k["lon"], k["alt"], k["asento"])
        # odotetaan, että lähtöpaikan maasto on ladattu, ennen kuin kone vapautetaan
        self.m.odota(lambda: False, 5)
        self.m.odota(lambda: abs(self.m.kayttaja[3] - k["maa"]) < .3, 40)
        self.sim.aseta(0, k["lat"], k["lon"], k["alt"], *k["asento"])
        self.m.odota(lambda: False, .5)
        self.sim.jaadyta(0, False)
        self.m.odota(lambda: False, 1)
        PALUU.unlink(missing_ok=True)
