"""Junan ajovalot, takavalot ja ajolangan valokaari omina pieninä malleinaan.

Pimeällä käytetään yö-malleja, joissa lamppujen ympärillä on hohto ja mukana on maata valaiseva valonlähde.

junat.py asettaa valot junan ensimmäisen ja viimeisen vaunun päätyyn. Päädyn paikka jokaisessa mallissa
mitataan täällä ja tallennetaan tiedostoon valot.json.
"""
import json
import math
import os

import bpy
import numpy as np
from mathutils import Vector

import rakenna_mallit as R

VALI = 1.0  # m: lampun etäisyys keskilinjasta
# lamppujen korkeus kiskosta; muilla 1,3 m
KORKEUS = {"juna_sr3": 1.6, "juna_edo": 1.66, "juna_sm3_paa": 1.82, "juna_sm5_paa": 1.72, "juna_sm7_paa": 1.75, "juna_sm4": 1.16,
           "juna_sm2": 1.5, "juna_dm12": 1.5, "juna_sr1": 1.68, "juna_sr2": 1.32, "juna_dr19": 1.57, "juna_dv12": 1.62}
KELA = {"has_symmetry": False, "flash_frequency": 0.0, "flash_duration": 0.2, "flash_phase": 0.0, "rotation_speed": 0.0}
VALK, PUN, SIN = (1.0, .93, .78), (1.0, .04, .02), (.55, .75, 1.0)


def suunnattu(vari, voima, keila):
    """MSFS 2024:n valonlähde. Simussa todettu: tämä valaisee +Z:n suuntaan, joten sen kanssa käytetään taaksepäin = True."""
    return {"ASOBO_advanced_light": {"color": [28 * x for x in vari], "intensity": voima, "shape_type": 3, "source_radius": .3,
                                     "inner_cone_angle": keila * .3, "outer_cone_angle": keila, "day_night_cycle": False,
                                     "channel_exterior": True, "channel_interior": True, "flare_enabled": True}}


def makro(vari, voima, keila):
    """Vanhempi valonlähde, jota lentokoneiden ja kentän kaluston mallit käyttävät."""
    return {"ASOBO_macro_light": {"color": list(vari), "intensity": voima, "cone_angle": keila, "day_night_cycle": False,
                                  "has_simmetry": False, "flash_duration": .2, "flash_frequency": 0.0, "flash_phase": 0.0,
                                  "rotation_speed": 0.0}}


# otsikko, väri, lampun hehku (päivä, yö), hohdon halkaisija (m) ja hehku, valonlähteet [(laajennus, kallistus alas, taaksepäin)]
VALOT = {
    "juna_valo_etu": ("Juna valo etu", VALK, (12.0, 60.0), None, []),
    "juna_valo_taka": ("Juna valo taka", PUN, (6.0, 30.0), None, []),
    "juna_valo_etu_yo": ("Juna valo etu yö", VALK, (12.0, 60.0), (2.2, 14.0), [(suunnattu(VALK, 1500.0, 50.0), 4, False)]),
    "juna_valo_etu_yo_b": ("Juna valo etu yö b", VALK, (12.0, 60.0), (2.2, 14.0), [(makro(VALK, 30000.0, 40.0), 4, False)]),
    "juna_valo_etu_yo_c": ("Juna valo etu yö c", VALK, (12.0, 60.0), (2.2, 14.0), [(suunnattu(VALK, 1500.0, 50.0), 4, True)]),
    "juna_valo_taka_yo": ("Juna valo taka yö", PUN, (6.0, 30.0), (1.1, 8.0), [(suunnattu(PUN, 6.0, 110.0), 10, True)]),
}
KAARI = ("juna_valokaari", "Juna valokaari")


def paadyt(nimi, ob):
    """Lampun paikka: [keulan f, perän f (positiivinen), korkeus, virroittimen f tai null]."""
    z = KORKEUS.get(nimi, 1.3)
    xs = [v.co.y for v in ob.data.vertices]
    ulos = []
    for s in (-1, 1):  # keula on -Y
        osumat = []
        for r in (-VALI, VALI):
            ok, p, _, _ = ob.ray_cast(Vector((r, s * 40, z)), Vector((0, -s, 0)))
            if ok and abs(p.y) > .35 * (max(xs) - min(xs)):
                osumat.append(abs(p.y))
        ulos.append(round((max(osumat) if osumat else (max(xs) - min(xs)) / 2 - .45) + .03, 3))
    return ulos + [z, virroitin(ob)]


def virroitin(ob):
    """Ylös nostetun virroittimen pään etäisyys vaunun keskeltä keulaan päin, tai None."""
    y = [v.co.y for v in ob.data.vertices if v.co.z > 6.0]
    return round(-(min(y) + max(y)) / 2, 2) if y else None


def hohtokuva(polku, vari, kaari=False):
    """Pehmeä hohto keskeltä ulospäin; valokaaressa lisäksi säteet. Kirjoittaa kaksi kuvaa: väri ja hehku."""
    n = 128 if not kaari else 256
    y, x = (np.mgrid[0:n, 0:n] + .5) / n * 2 - 1
    d = np.hypot(x, y)
    reuna = np.clip(1 - d, 0, 1)
    a = .85 * np.exp(-(d / .11) ** 2) + .5 * reuna ** 3
    if kaari:
        kulma, arpa = np.arctan2(y, x), np.random.default_rng(3)
        for _ in range(13):  # kipinäsäteet
            k, leveys, pituus = arpa.uniform(-math.pi, math.pi), arpa.uniform(.015, .05), arpa.uniform(.35, .95)
            ero = np.abs((kulma - k + math.pi) % (2 * math.pi) - math.pi)
            a += .8 * np.exp(-(ero / leveys) ** 2) * np.clip(1 - d / pituus, 0, 1)
    a = np.clip(a * np.clip(reuna / .1, 0, 1), 0, 1)
    ydin = np.clip(a * 1.3 - .3, 0, 1)[..., None]
    rgb = np.array(vari) * (1 - ydin) + ydin  # keskusta on valkoinen
    for paate, kuva in (("albedo", np.dstack((np.zeros((n, n, 3)), a))), ("emis", np.dstack((rgb * a[..., None], np.ones((n, n)))))):
        im = bpy.data.images.new(paate, n, n, alpha=True)
        im.alpha_mode = "CHANNEL_PACKED"
        im.pixels.foreach_set(kuva.astype(np.float32).ravel())
        im.filepath_raw, im.file_format = f"{polku}_{paate}.png", "PNG"
        im.save()
        bpy.data.images.remove(im)


def tee(objektit, nimi, otsikko, vari, hehku, hohto, lahteet, kaari=False):
    juuri = os.path.join(objektit, nimi)
    for k in ("model", "texture"):
        os.makedirs(os.path.join(juuri, k))
    v, f, uv, laji, n, sade = [], [], [], [], 12, .085
    if not kaari:
        for r in (-VALI, VALI):  # lamput katsovat eteenpäin eli -Y:hyn
            v0 = len(v)
            # kupu ja lyhyt varsi: näkyy myös viistossa keulassa ja sivulta, ei jää leijumaan eikä uppoa
            renkaat = [(.16, 1.0), (0, 1.0), (-.045, .85), (-.075, .5)]
            v += [(r + sade * q * math.cos(2 * math.pi * i / n), y, sade * q * math.sin(2 * math.pi * i / n)) for y, q in renkaat for i in range(n)]
            uv += [(.5, .5)] * (n * len(renkaat))
            tahkot = [[v0 + (len(renkaat) - 1) * n + i for i in range(n)]]
            tahkot += [[v0 + j * n + i, v0 + j * n + (i + 1) % n, v0 + (j + 1) * n + (i + 1) % n, v0 + (j + 1) * n + i]
                       for j in range(len(renkaat) - 1) for i in range(n)]
            f += tahkot
            laji += [0] * len(tahkot)
    if hohto:
        k = hohto[0] / 2
        tasot = [((1, 0, 0), (0, 0, 1)), ((1, 0, 0), (0, 1, 0)), ((0, 1, 0), (0, 0, 1))]
        for r in ((0,) if kaari else (-VALI, VALI)):
            for a, b in tasot if kaari else tasot[:2]:  # sivulta näkyvä taso vain kaaressa
                v0 = len(v)
                for s, u in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    v.append([(r, 0 if kaari else -.09, 0)[j] + k * (s * a[j] + u * b[j]) for j in range(3)])
                    uv.append(((s + 1) / 2, (u + 1) / 2))
                f.append([v0, v0 + 1, v0 + 2, v0 + 3])
                laji.append(1)
    me = bpy.data.meshes.new(nimi)
    me.from_pydata(v, [], f)
    kerros = me.uv_layers.new(name="UVMap")
    for s in me.loops:
        kerros.data[s.index].uv = uv[s.vertex_index]
    nimet = [x for x, on in (("lamppu", not kaari), ("hohto", hohto)) if on]
    for x in nimet:
        mat = bpy.data.materials.new(f"{nimi}_{x}")
        mat.use_nodes = True
        b = mat.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (.35, .35, .33, 1) if vari is VALK else (.2, .02, .02, 1)
        b.inputs["Roughness"].default_value = .2 if x == "lamppu" else 1.0
        b.inputs["Emission Color"].default_value = (*vari, 1)
        b.inputs["Emission Strength"].default_value = 1.0
        me.materials.append(mat)
    for p, x in zip(me.polygons, laji):
        p.material_index = nimet.index(("lamppu", "hohto")[x])
    ob = bpy.data.objects.new(f"{nimi}_LOD0", me)
    bpy.context.scene.collection.objects.link(ob)
    assert kaari or me.polygons[0].normal.y < 0
    R.vie(ob, os.path.join(juuri, "model"), ob.name)
    bpy.data.objects.remove(ob)
    polku = os.path.join(juuri, "model", f"{nimi}_LOD0.gltf")
    with open(polku, encoding="utf8") as t:
        g = json.load(t)
    kaytetyt = set(g["extensionsUsed"])
    for m in g["materials"]:
        e = m["extensions"]["ASOBO_material_emissive"]
        if m["name"].endswith("_lamppu"):
            e["emissiveDayMultiplier"], e["emissiveNightMultiplier"] = hehku
            continue
        hohtokuva(os.path.join(juuri, "texture", nimi), vari, kaari)
        g["images"] = [{"uri": f"{nimi}_albedo.png"}, {"uri": f"{nimi}_emis.png"}]
        g["textures"] = [{"source": 0}, {"source": 1}]
        e["emissiveDayMultiplier"], e["emissiveNightMultiplier"] = hohto[1] * (3 if kaari else 1), hohto[1]
        m["pbrMetallicRoughness"] = {"baseColorTexture": {"index": 0}, "metallicFactor": 0, "roughnessFactor": 1}
        m["emissiveTexture"], m["emissiveFactor"] = {"index": 1}, [1, 1, 1]
        m["alphaMode"], m["doubleSided"] = "BLEND", True
        m["extensions"]["ASOBO_material_shadow_options"] = {"noCastShadow": True}
        kaytetyt.add("ASOBO_material_shadow_options")
    for i, (laajennus, alas, taakse) in enumerate(lahteet):
        # valonlähde osoittaa -Z:aan, junan keula +Z:aan; valo kallistuu alaviistoon
        g["nodes"].append({"name": f"{nimi}_valo{i}", "translation": [0, 0, 0 if kaari else .3],
                           "rotation": kallistettu(math.radians(alas), taakse), "extensions": laajennus})
        g["scenes"][0]["nodes"].append(len(g["nodes"]) - 1)
        kaytetyt |= laajennus.keys()
    g["extensionsUsed"] = sorted(kaytetyt)
    with open(polku, "w", encoding="utf8") as t:
        json.dump(g, t)
    R.mallitiedostot(juuri, nimi, otsikko, ((0, 0),))


def rakenna(objektit):
    for nimi, tiedot in VALOT.items():
        tee(objektit, nimi, *tiedot)
    # valokaari valaisee alaspäin; molemmat suunnat, koska valonlähteen suunta varmistuu vasta simussa
    lahteet = [(suunnattu(SIN, 900.0, 150.0), 89, False), (suunnattu(SIN, 900.0, 150.0), -89, False)]
    tee(objektit, *KAARI, SIN, None, (2.6, 40.0), lahteet, True)


def kallistettu(alas, taakse=False):
    """Kvaternio, joka kääntää suunnan -Z suuntaan +Z ja kulman verran alaspäin (glTF: Y ylös). taakse = vastakkaiseen suuntaan."""
    s = 1 if not taakse else -1
    kohde = Vector((.0001, -math.sin(alas), math.cos(alas))) * s
    q = Vector((0, 0, -1)).rotation_difference(kohde).normalized()
    assert ((q @ Vector((0, 0, -1))) - kohde).length < .01
    return [q.x, q.y, q.z, q.w]
