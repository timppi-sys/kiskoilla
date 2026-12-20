"""Koko Suomen rataverkko ruutuina."""
import json
import math
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rata import API, Linja, metreina, viivat
from verkko import RUUTU, hae_ruutu, pyyda

LUETTELO = Path(__file__).parent / "data" / "suomen_ruudut.json"


def ruudut_suomi():
    """Kaikki ruudut, joissa on raidetta: {(i, j): raidekilometrit}."""
    if LUETTELO.exists():
        return {tuple(map(int, k.split("_"))): v for k, v in json.loads(LUETTELO.read_text(encoding="utf8")).items()}
    d, _ = pyyda(f"{API}/raiteet.geojson?srsName=epsg:4326&propertyName=tunniste,geometria", 300)
    ulos = defaultdict(float)
    for r in d["features"]:
        for v in viivat(r):
            if len(v) > 1:
                linja = Linja([tuple(c[:2]) for c in v])
                for s in range(0, int(linja.pituus) + 1, 100):
                    q = linja.kohta(s)
                    ulos[math.floor(q[0] / RUUTU[0]), math.floor(q[1] / RUUTU[1])] += .1
    LUETTELO.write_text(json.dumps({f"{i}_{j}": round(v, 1) for (i, j), v in sorted(ulos.items())}), encoding="utf8")
    return dict(ulos)


def lataa_kaikki():
    """Hakee kaikkien ruutujen kohteet levylle."""
    r = sorted(ruudut_suomi())
    tyot = [(n, x) for x in r for n in ("raiteet", "sillat", "tunnelit", "laiturit")]
    with ThreadPoolExecutor(4) as ex:
        for _ in ex.map(lambda t: hae_ruutu(*t) and None, tyot):
            pass
    return r
