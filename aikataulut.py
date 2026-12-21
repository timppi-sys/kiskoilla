"""Digitrafficin aikataulut kevyinä hakuina (GraphQL): siirtoajojen kokoonpanot ja tavarajunien lähtöraiteet."""
import time
from collections import namedtuple
from datetime import datetime, timedelta

from verkko import pyyda

API = "https://rata.digitraffic.fi/api/v1"
KYSELY = "https://rata.digitraffic.fi/api/v2/graphql/graphql"
TUOREUS = 600.0           # s: aikataulut haetaan uudelleen näin harvoin
PARI = 90 * 60.0          # s: siirtoajo ja sen matkustajajuna ovat samalla raiteella enintään näin kaukana toisistaan
ENNEN = 12 * 3600.0       # s: lähtevän tavarajunan vaunut seisovat raiteella näin kauan
JALKEEN = 3 * 3600.0      # s: saapuneen tavarajunan vaunut jäävät raiteelle näin pitkäksi aikaa
MYOHASSA = 4 * 3600.0     # s: tätä enemmän myöhässä oleva lähtö on luultavasti peruttu

Pari = namedtuple("Pari", "paiva nro saapuva")           # matkustajajuna, jonka kalustoa siirretään
Seisonta = namedtuple("Seisonta", "asema raide paiva nro saapunut")  # tavarajunan vaunut raiteella


def aika(x):
    return datetime.fromisoformat(x.replace("Z", "+00:00")).timestamp()


def numero(raide):
    return (raide or "").strip().lstrip("0").upper()


class Aikataulut:
    def __init__(self, hae=pyyda):
        self.hae = hae
        self._asemat, self._helsinki, self._tavarat, self._seisonnat = None, {}, {}, (-1e18, [])

    def kysy(self, kysely):
        d, _ = self.hae(KYSELY, 30, {"query": kysely})
        if not d.get("data"):
            raise OSError("aikatauluhaku ei onnistunut")
        return next(iter(d["data"].values())) or []

    def asemat(self):
        """Asemien paikat: lyhenne -> (lat, lon)."""
        if self._asemat is None:
            d, _ = self.hae(f"{API}/metadata/stations")
            self._asemat = {x["stationShortCode"]: (x["latitude"], x["longitude"]) for x in d}
        return self._asemat

    # -------------------------------------------------------------- siirtoajot Ilmala-Helsinki
    def pari(self, paiva, nro, nyt):
        """Juna, jonka kalustoa siirtoajo vie varikolle tai tuo laituriin, tai None."""
        haettu, junat = self._helsinki.get(paiva, (-1e18, []))
        if nyt - haettu > TUOREUS:
            junat = self.kysy(f'{{trainsByDepartureDate(departureDate:"{paiva}"){{trainNumber cancelled trainType{{trainCategory{{name}}}} '
                              'timeTableRows(where:{station:{shortCode:{equals:"HKI"}}}){type scheduledTime actualTime commercialTrack}}}')
            self._helsinki = {k: v for k, v in self._helsinki.items() if k >= paiva or nyt - v[0] < 86400}
            self._helsinki[paiva] = nyt, junat
        oma = next((j for j in junat if j["trainNumber"] == nro), None)
        for r in oma["timeTableRows"] if oma else ():
            lahtee, raide = r["type"] == "DEPARTURE", numero(r["commercialTrack"])
            if not raide:
                continue
            t, paras = aika(r["actualTime"] or r["scheduledTime"]), None
            for j in junat:
                if j["cancelled"] or j["trainType"]["trainCategory"]["name"] not in ("Long-distance", "Commuter"):
                    continue
                for x in j["timeTableRows"]:
                    if x["type"] == ("ARRIVAL" if lahtee else "DEPARTURE") and numero(x["commercialTrack"]) == raide:
                        ero = (t - aika(x["actualTime"] or x["scheduledTime"])) * (1 if lahtee else -1)
                        if 0 <= ero <= PARI and (paras is None or ero < paras[0]):
                            paras = ero, j["trainNumber"]
            if paras:
                return Pari(paiva, paras[1], lahtee)
        return None

    # -------------------------------------------------------------- seisovat tavarajunat
    def seisonnat(self, nyt):
        """Raiteet, joilla on lähtöä odottavan tai juuri saapuneen tavarajunan vaunut. Kiireisin ensin."""
        if nyt - self._seisonnat[0] < 60:
            return self._seisonnat[1]
        ulos = []
        for ero in (-1, 0, 1):
            paiva = (datetime.fromtimestamp(nyt) + timedelta(days=ero)).strftime("%Y-%m-%d")
            haettu, junat = self._tavarat.get(paiva, (-1e18, []))
            if nyt - haettu > TUOREUS:
                junat = self.kysy(f'{{trainsByDepartureDate(departureDate:"{paiva}",where:{{trainType:{{trainCategory:{{name:{{equals:"Cargo"}}}}}}}})'
                                  '{trainNumber cancelled timeTableRows(where:{trainStopping:{equals:true}})'
                                  '{type scheduledTime actualTime commercialTrack station{shortCode}}}}')
                self._tavarat = {k: v for k, v in self._tavarat.items() if nyt - v[0] < 2 * 86400}
                self._tavarat[paiva] = nyt, junat
            for j in junat:
                rivit = j["timeTableRows"]
                if j["cancelled"] or len(rivit) < 2:
                    continue
                a, b = rivit[0], rivit[-1]
                t = aika(a["scheduledTime"])
                if a["commercialTrack"] and not a["actualTime"] and t - ENNEN < nyt < t + MYOHASSA:
                    ulos.append((1, t, Seisonta(a["station"]["shortCode"], numero(a["commercialTrack"]), paiva, j["trainNumber"], False)))
                if b["commercialTrack"] and b["actualTime"] and 0 <= nyt - aika(b["actualTime"]) < JALKEEN:
                    ulos.append((0, -aika(b["actualTime"]), Seisonta(b["station"]["shortCode"], numero(b["commercialTrack"]), paiva, j["trainNumber"], True)))
        ulos = [s for _, _, s in sorted(ulos)]
        self._seisonnat = nyt, ulos
        return ulos
