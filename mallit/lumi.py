"""Junan nostattama lumipölly kahtena animoituna mallina: pilvi junan perään ja matala pölly vaunun sivuille.

Pilvi on joukko läpikuultavia hattaroita, jotka syntyvät, kasvavat, jäävät jälkeen ja häviävät silmukassa. glTF
kirjoitetaan suoraan, koska jokaisella hattaralla on oma animoitu solmunsa. Junan keula on +Z ja ylös on +Y.
"""
import itertools
import json
import os
import random
import struct
import uuid

import bpy
import numpy as np

import rakenna_mallit as R

N, NAYTTEITA = 256, 14
# otsikko, hattaroita, kierto (s), z alussa ja lopussa, korkeus, koko alussa ja lopussa, sivusiirtymä alussa ja lopussa
PILVET = {
    "juna_lumi_pera": ("Juna lumi perä", 60, 2.0, (5.0, -58.0), (.6, 2.9), (3.2, 11.0), (.7, 2.4)),
    "juna_lumi_sivu": ("Juna lumi sivu", 36, 1.0, (13.5, -15.0), (.3, 1.0), (1.8, 4.0), (1.5, 2.3)),
}
# Simu valaisee läpikuultavan pölyn koko taivaan valolla, joten pimeässä se hohtaisi. Siksi hämärälle ja yölle on omat mallit:
# tunnus, otsikon lisä, värin kirkkaus, peittävyys, osuus hattaroista
SAVYT = (("", "", 1.0, 1.0, 1.0), ("_hamara", " hämärä", .3, .65, .8), ("_yo", " yö", .07, .4, .6))


def tekstuuri(polku):
    """Pehmeäreunainen, epätasainen hattara; väri on valkoinen ja muoto on läpikuultavuudessa."""
    r = np.random.default_rng(11)
    y, x = (np.mgrid[0:N, 0:N] + .5) / N * 2 - 1
    kohina = np.zeros((N, N))
    for k, w in ((4, 1.0), (8, .6), (16, .4), (32, .25), (64, .12)):
        ruutu = r.random((k + 1, k + 1))
        u = (np.arange(N) + .5) / N * k
        i, f = u.astype(int), u % 1
        f = f * f * (3 - 2 * f)
        a = ruutu[i][:, i] * (1 - f)[None] + ruutu[i][:, i + 1] * f[None]
        b = ruutu[i + 1][:, i] * (1 - f)[None] + ruutu[i + 1][:, i + 1] * f[None]
        kohina += w * (a * (1 - f)[:, None] + b * f[:, None])
    kohina = (kohina - kohina.min()) / (kohina.max() - kohina.min())
    reuna = np.clip((1 - np.hypot(x, y)) / .75, 0, 1)
    reuna = reuna * reuna * (3 - 2 * reuna)  # keskeltä tasainen, reunoilta pehmeä
    px = np.ones((N, N, 4), np.float32)
    px[..., 3] = np.clip(reuna * (.12 + kohina) * .42, 0, 1)
    im = bpy.data.images.new("lumi", N, N, alpha=True)
    im.alpha_mode = "CHANNEL_PACKED"
    im.pixels.foreach_set(px.ravel())
    im.filepath_raw, im.file_format = polku, "PNG"
    im.save()
    bpy.data.images.remove(im)


def rata(u, pilvi, sivu, heitto):
    """Hattaran paikka ja koko elinkaaren kohdassa u = 0..1."""
    _, _, _, z, y, koko, x = pilvi
    k = koko[0] + (koko[1] - koko[0]) * u ** .7
    k *= min(1.0, u / .08, (1 - u) / .22)  # syntyy ja häviää huomaamatta
    return ((sivu * (x[0] + (x[1] - x[0]) * u) + heitto[0] * u, y[0] + (y[1] - y[0]) * u ** .8 + heitto[1] * u,
             z[0] + (z[1] - z[0]) * u), max(k, .001))


def gltf(nimi, pilvi, kansio, savy):
    """Kirjoittaa mallin: yksi hattara (kolme ristikkäistä nelikulmiota) ja animoidut solmut."""
    data, nakymat, saantajat = bytearray(), [], []

    def lisaa(taulukko, tyyppi, laji=5126, rajat=False, kohde=None):
        b = taulukko.tobytes()
        while len(data) % 4:
            data.append(0)
        nakymat.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(b), **({"target": kohde} if kohde else {})})
        data.extend(b)
        s = {"bufferView": len(nakymat) - 1, "componentType": laji, "count": len(taulukko), "type": tyyppi}
        if rajat:
            t = taulukko.reshape(len(taulukko), -1)
            s["min"], s["max"] = [float(v) for v in t.min(0)], [float(v) for v in t.max(0)]
        saantajat.append(s)
        return len(saantajat) - 1
    p, uv, idx = [], [], []
    for a, b in (((1, 0, 0), (0, 1, 0)), ((0, 0, 1), (0, 1, 0)), ((1, 0, 0), (0, 0, 1))):
        for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p.append([.5 * (s * a[k] + t * b[k]) for k in range(3)])
            uv.append([(s + 1) / 2, (1 - t) / 2])
        n = len(p) - 4
        idx += [n, n + 1, n + 2, n, n + 2, n + 3]
    paikat = lisaa(np.array(p, np.float32), "VEC3", rajat=True, kohde=34962)
    normaalit = lisaa(np.array([[0, 1, 0]] * len(p), np.float32), "VEC3", kohde=34962)  # valaistuu tasaisesti ylhäältä
    uvt = lisaa(np.array(uv, np.float32), "VEC2", kohde=34962)
    indeksit = lisaa(np.array(idx, np.uint16), "SCALAR", 5123, kohde=34963)

    arpa, maara, kierto = random.Random(7), pilvi[1], pilvi[2]
    solmut, naytteet, kanavat = [], [], []
    for i in range(maara):
        sivu = -1 if i % 2 else 1
        heitto, vaihe = (arpa.uniform(-.6, .6), arpa.uniform(-.2, .7)), (i + arpa.uniform(-.2, .2)) / maara % 1
        kierto4 = np.array([arpa.gauss(0, 1) for _ in range(4)])  # satunnainen asento, jottei ristikko erotu
        kierto4 = kierto4 / np.linalg.norm(kierto4)
        ajat = sorted({0.0, kierto} | {((k / NAYTTEITA - vaihe) % 1) * kierto for k in range(NAYTTEITA)}
                      | {max(0.0, ((1 - vaihe) % 1) * kierto - .002)})
        siirto, koko = [], []
        for t in ajat:
            u = (t / kierto + vaihe) % 1
            q, k = rata(u, pilvi, sivu, heitto)
            siirto.append(q)
            koko.append((k, k, k))
        lepo, klepo = rata(vaihe, pilvi, sivu, heitto)  # näkyvä muoto, vaikka animaatio ei pyörisi
        solmut.append({"mesh": 0, "name": f"hattara_{i}", "translation": [round(v, 4) for v in lepo],
                       "rotation": [float(v) for v in kierto4],
                       "scale": [klepo] * 3})
        ta = lisaa(np.array(ajat, np.float32), "SCALAR", rajat=True)
        for polku, arvot in (("translation", siirto), ("scale", koko)):
            naytteet.append({"input": ta, "output": lisaa(np.array(arvot, np.float32), "VEC3"), "interpolation": "LINEAR"})
            kanavat.append({"sampler": len(naytteet) - 1, "target": {"node": i + 1, "path": polku}})
    g = {"asset": {"generator": "kiskoilla", "version": "2.0"}, "scene": 0, "scenes": [{"name": "Scene", "nodes": [0]}],
         "nodes": [{"name": f"{nimi}_LOD0", "children": list(range(1, maara + 1))}, *solmut],
         "meshes": [{"name": "hattara", "primitives": [{"attributes": {"POSITION": paikat, "NORMAL": normaalit, "TEXCOORD_0": uvt},
                                                        "indices": indeksit, "material": 0}]}],
         "materials": [{"name": nimi, "alphaMode": "BLEND", "doubleSided": True,
                        "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}, "baseColorFactor": [savy[2]] * 3 + [savy[3]],
                                                 "metallicFactor": 0, "roughnessFactor": 1},
                        "extensions": {"ASOBO_material_shadow_options": {"noCastShadow": True}}}],
         "textures": [{"source": 0}], "images": [{"uri": f"{nimi}_albedo.png"}],
         "animations": [{"name": "Lumi", "channels": kanavat, "samplers": naytteet}],
         "accessors": saantajat, "bufferViews": nakymat, "buffers": [{"byteLength": len(data), "uri": f"{nimi}_LOD0.bin"}],
         "extensionsUsed": ["ASOBO_material_shadow_options"]}
    with open(os.path.join(kansio, f"{nimi}_LOD0.bin"), "wb") as t:
        t.write(data)
    with open(os.path.join(kansio, f"{nimi}_LOD0.gltf"), "w", encoding="utf8") as t:
        json.dump(g, t)


def rakenna(objektit):
    for (perus, pilvi), savy in itertools.product(PILVET.items(), SAVYT):
        nimi, otsikko = perus + savy[0], pilvi[0] + savy[1]
        pilvi = (otsikko, round(pilvi[1] * savy[4]), *pilvi[2:])
        juuri = os.path.join(objektit, nimi)
        for k in ("model", "texture"):
            os.makedirs(os.path.join(juuri, k))
        tekstuuri(os.path.join(juuri, "texture", f"{nimi}_albedo.png"))
        gltf(nimi, pilvi, os.path.join(juuri, "model"), savy)
        R.mallitiedostot(juuri, nimi, pilvi[0], ((0, 0),))
        polku = os.path.join(juuri, "model", f"{nimi}.xml")
        with open(polku, encoding="utf8") as t:
            x = t.read()
        x = x.replace("</ModelInfo>", f'  <Animation guid="{uuid.uuid5(R.NS, nimi + "/Lumi")}" name="Lumi" type="Standard" '
                                      'typeparam="AutoPlay" typeparam2="Lumi"/>\n</ModelInfo>')
        R.kirjoita(polku, x)


def kuvaa(juuri):
    """Esikatselu: juna ja lumipilvet yhdellä hetkellä."""
    import math
    from mathutils import Vector
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = 24
    o = os.path.join(juuri, "PackageSources", "SimObjects", "GroundVehicles")
    f = 0.0  # taaksepäin on +Y

    def tuo(nimi, y):
        ennen = set(bpy.data.objects)
        polku = os.path.join(o, nimi, "model", f"{nimi}_LOD0.gltf")
        with open(polku, encoding="utf8") as t:
            g = json.load(t)
        for im in g.get("images", []):
            im["uri"] = "../texture/" + os.path.basename(im["uri"])
        apu = polku.replace(".gltf", "_kuva.gltf")
        with open(apu, "w", encoding="utf8") as t:
            json.dump(g, t)
        bpy.ops.import_scene.gltf(filepath=apu)
        os.remove(apu)
        for ob in set(bpy.data.objects) - ennen:
            if ob.parent is None:
                ob.location.y += y
        for ob in set(bpy.data.objects) - ennen:
            if nimi.startswith("juna_lumi"):
                ob.visible_shadow = False
    for nimi, pituus in (("juna_sr2", 19), ("juna_ed", 26.4), ("juna_ed", 26.4), ("juna_ed", 26.4)):
        tuo(nimi, f + pituus / 2)
        tuo("juna_lumi_sivu", f + pituus / 2)
        f += pituus
    tuo("juna_lumi_pera", f)
    w = bpy.data.worlds.new("w")
    sc.world, w.use_nodes = w, True
    w.node_tree.nodes["Background"].inputs[0].default_value = (.5, .62, .8, 1)
    bpy.ops.object.light_add(type="SUN", rotation=(.9, .3, .8))
    bpy.context.object.data.energy = 2.2
    bpy.ops.mesh.primitive_plane_add(size=900, location=(0, 0, -.5))
    m = bpy.data.materials.new("lumimaa")
    m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (.3, .34, .36, 1)
    m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1
    m.node_tree.nodes["Principled BSDF"].inputs["Specular IOR Level"].default_value = 0
    bpy.context.object.data.materials.append(m)
    motit = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    sc.render.engine = next((x for x in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT") if x in motit), motit[0])
    sc.view_settings.view_transform = "Standard"
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.frame_set(12)
    for nimi, paikka, kohde, mm in (("lumi_sivulta.png", (-46, f + 48, 11), (0, f - 12, 1.5), 32),
                                    ("lumi_ilmasta.png", (-75, f - 20, 62), (0, f - 8, 0), 30)):
        cam.location = paikka
        cam.rotation_euler = (Vector(kohde) - Vector(paikka)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens, cam.data.clip_end = mm, 3000
        sc.render.resolution_x, sc.render.resolution_y = 1600, 800
        sc.render.filepath = os.path.join(juuri, "esikatselu", nimi)
        bpy.ops.render.render(write_still=True)
