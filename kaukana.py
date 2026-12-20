"""Saa simun piirtämään mallit kauempaa: kasvattaa mallin ulkomitat näkymättömillä pisteillä.

Simu jättää mallin piirtämättä, kun se on ulkomittojensa perusteella ruudulla liian pieni tai kaukana. Siksi vaunut
katosivat 1,4-2 km:n päässä. Malliin lisätään kaksi millimetrin kolmiota maan alle, kummankin pään suuntaan.
Ajo on turvallinen toistaa: jo käsitelty malli ohitetaan, jos säde on sama.
"""
import json
import re
import struct
import sys
from pathlib import Path

MALLIT = Path(__file__).parent / "mallit"
VAUNU, RATA = 70.0, 160.0   # m: mallin näennäinen puolikas
SYVYYS = 6.0                # m kiskon alla
TARKKA = 12                 # tarkan vaunumallin minSize ennen kasvatusta
MUOTO = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
OSIA = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def laajenna(polku, sade):
    g = json.loads(polku.read_text(encoding="utf8"))
    if g["asset"].get("extras", {}).get("sade") == sade:
        return False
    assert "sade" not in g["asset"].get("extras", {}), f"{polku.name}: rakenna malli ensin uudelleen"
    bin_ = polku.parent / g["buffers"][0]["uri"]
    data = bytearray(bin_.read_bytes())
    pr = g["meshes"][0]["primitives"][0]

    def lue(i):
        a, v = g["accessors"][i], None
        v = g["bufferViews"][a["bufferView"]]
        m, k = MUOTO[a["componentType"]]
        n = OSIA[a["type"]]
        assert v.get("byteStride", n * k) == n * k
        alku = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        return a, m, n, bytes(data[alku:alku + a["count"] * n * k])

    def kirjoita(a, tavut, lisaa):
        while len(data) % 4:
            data.append(0)
        v = dict(g["bufferViews"][a["bufferView"]])
        v.update(byteOffset=len(data), byteLength=len(tavut))
        data.extend(tavut)
        g["bufferViews"].append(v)
        a.update(bufferView=len(g["bufferViews"]) - 1, count=a["count"] + lisaa)
        a.pop("byteOffset", None)

    lkm = g["accessors"][pr["attributes"]["POSITION"]]["count"]
    for nimi, i in pr["attributes"].items():
        a, m, n, t = lue(i)
        if nimi == "POSITION":
            uudet = [(x, -SYVYYS, s * sade + z) for s in (-1, 1) for x, z in ((0, 0), (.001, 0), (0, .001))]
            t += b"".join(struct.pack("<3f", *p) for p in uudet)
            a["min"] = [min(p[j] for p in [a["min"], *uudet]) for j in range(3)]
            a["max"] = [max(p[j] for p in [a["max"], *uudet]) for j in range(3)]
        else:
            t += t[:len(t) // a["count"]] * 6
        kirjoita(a, t, 6)
    a, m, n, t = lue(pr["indices"])
    assert lkm + 6 < 65536 or m == "I"
    kirjoita(a, t + struct.pack(f"<6{m}", *range(lkm, lkm + 6)), 6)
    a.pop("min", None), a.pop("max", None)
    g["buffers"][0]["byteLength"] = len(data)
    g["asset"].setdefault("extras", {})["sade"] = sade
    bin_.write_bytes(data)
    polku.write_text(json.dumps(g), encoding="utf8")
    return True


def junat():
    n = 0
    for d in sorted((MALLIT / "PackageSources" / "SimObjects" / "GroundVehicles").glob("juna_*")):
        if re.match(r"juna_(valo|lumi)", d.name):
            continue
        for f in d.glob("model/*_LOD*.gltf"):
            n += laajenna(f, VAUNU)
        x = d / "model" / f"{d.name}.xml"
        x.write_text(x.read_text(encoding="utf8").replace(f'minSize="{TARKKA}"', f'minSize="{TARKKA * 6}"'), encoding="utf8")
    return n


def rata():
    return sum(laajenna(f, RATA) for k in ("rata_penger*", "rata_silta*") for f in (MALLIT / "valtarata" / "PackageSources" / "modelLib").glob(k + ".gltf"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    print("vaunuja", junat(), "ratapaloja", rata())
