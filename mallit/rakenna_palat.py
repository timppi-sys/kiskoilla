"""Koko maan radan palat mallikirjastoon. Lukee data/valtapalat.json (tekijä valtarata.py). Ajo Blenderillä."""
import json
import math
import os
import shutil
import sys

import bpy

TAALLA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TAALLA)
import rakenna_mallit as R
import rakenna_radat as Q

ASKEL = {"100": 1e-4, "50": 3e-4, "25": 1.2e-3, "12.5": 4e-3}  # samat kuin valtarata.py:ssä
KOHDE = os.path.join(TAALLA, "valtarata", "PackageSources", "modelLib")
TEKSTUURI = "suomi_rata"
Q.TW = Q.TH = 1024  # kaikilla paloilla on yhteinen kuva, joten tarkempi ei maksa mitään
NOLLA = {"x": 0.0, "y": 0.0, "alt": 0.0}


def kaari(L, k):
    """Pisteet pohjoiseen kulkevalla kaarella, jonka päät ovat jänteellä x = 0. k > 0 kaartuu oikealle."""
    n = 1 if not k else max(2, math.ceil(L / 12.5))
    ulos = []
    for i in range(n + 1):
        f = -L / 2 + L * i / n
        ulos.append((-k * ((L / 2) ** 2 - f * f) / 2, f, 0.0, math.atan(k * f), f + L / 2))
    return ulos


def tee(nimi):
    m = Q.Rata(NOLLA)
    laji, _, loput = nimi.partition("_")
    if laji.startswith(("penger", "silta")):
        L, aste = loput.split("_")
        p = kaari(float(L), int(aste) * ASKEL[L])
        if laji.startswith("silta"):
            m.rata(p, 0, ["v" in laji[5:], "o" in laji[5:]])
        else:
            m.rata(p, int(laji[6:]))
    elif laji == "pilari":
        m.pilari({"x": 0.0, "y": 0.0, "h": 0.0, "kulma": 0.0})
    elif laji.startswith("lanka"):
        L = float(loput) + .3
        riippuma = 0 if laji.endswith("p") else min(.95, L * L / 3800)
        n = max(2, math.ceil(L / 10))
        m.lanka([(0.0, -L / 2 + L * i / n, 0.0, 0.0, 7.35 - riippuma * 4 * (i / n) * (1 - i / n)) for i in range(n + 1)])
    elif laji.startswith("pylvas"):
        r = float(loput[1:]) * (1 if loput[0] == "o" else -1)
        m.portaali({"x": 0.0, "y": 0.0, "h": 0.0, "kulma": 0.0, "r0": r, "r1": None, "raiteet": [0.0], "silta": laji.endswith("ss")})
    elif laji.startswith("portaali"):
        w = int(loput) / 4
        m.portaali({"x": 0.0, "y": 0.0, "h": 0.0, "kulma": 0.0, "r0": -w, "r1": w, "raiteet": [], "silta": laji.endswith("s")})
    elif laji == "riippu":
        z = Q.PINTA
        m.palkki((.9, 0, z + 7.95), (.9, 0, z + 6.2), .07, .07, "pylvas")
        m.palkki((.9, 0, z + 6.35), (-.1, 0, z + 6.14), .04, .04, "pylvas")
        m.palkki((0, 0, z + 7.95), (0, 0, z + 7.35), .05, .05, "lanka")
    else:
        raise ValueError(nimi)
    return m


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with open(os.path.join(TAALLA, "..", "data", "valtapalat.json"), encoding="utf8") as t:
        palat = json.load(t)
    if os.path.isdir(KOHDE):
        shutil.rmtree(KOHDE)
    kuvat = Q.tekstuurit(os.path.join(KOHDE, "texture"), TEKSTUURI)
    mat, kolmioita = Q.materiaali(TEKSTUURI, kuvat), 0
    for nimi, guid in palat.items():
        tied = "rata_" + nimi.replace("-", "m").replace(".", "p")
        ob = tee(nimi).objekti(tied, mat)
        kolmioita += sum(len(p.vertices) - 2 for p in ob.data.polygons)
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        polku = os.path.join(KOHDE, tied + ".gltf")
        bpy.ops.export_scene.gltf(filepath=polku, use_selection=True, export_format="GLTF_SEPARATE", export_yup=True, export_apply=True,
                                  export_animations=False, export_cameras=False, export_lights=False, export_image_format="AUTO")
        with open(polku, encoding="utf8") as t:
            g = json.load(t)
        for im in g.get("images", []):
            ylim = os.path.join(KOHDE, im["uri"])
            im["uri"] = os.path.basename(im["uri"])
            if os.path.exists(ylim):
                os.remove(ylim)
            assert os.path.exists(os.path.join(KOHDE, "texture", im["uri"])), im["uri"]
        with open(polku, "w", encoding="utf8") as t:
            json.dump(g, t)
        R.kirjoita(os.path.join(KOHDE, tied + ".xml"),
                   f'<?xml version="1.0" encoding="utf-8"?>\n<ModelInfo version="1.1" guid="{guid}" name="{tied}">\n'
                   f'  <LODS>\n    <LOD minSize="0" ModelFile="{tied}.gltf"/>\n  </LODS>\n</ModelInfo>\n')
        bpy.data.objects.remove(ob)
    print(f"PALOJA {len(palat)}, kolmioita {kolmioita}\nVALMIS")


main()
