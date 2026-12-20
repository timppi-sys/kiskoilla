"""Ratapihojen kiskot, penkereet, pylväät ja ajolangat malleiksi.

Lukee tiedoston data/rakenne.json (tekijä ratapiha.py) ja kirjoittaa pakettilähteet kansioon mallit/radat.
Ajo: blender -b --factory-startup --python rakenna_radat.py
"""
import json
import math
import os
import shutil
import sys
import uuid

import bpy
import numpy as np

JUURI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, JUURI)
import rakenna_mallit as R

R.JUURI = os.path.join(JUURI, "radat")
R.PAKETTI = "harraste-suomi-radat"
R.OBJEKTIT = os.path.join(R.JUURI, "PackageSources", "SimObjects", "GroundVehicles")
OBJEKTIT = R.OBJEKTIT
TW, TH, LAATTA = 512, 512, 4.8  # tekstuuri toistuu 4,8 m välein (8 pölkkyä)
PINTA = .45                     # m: kiskon pinta tasoitetusta maasta
VARIT = {"sora": (92, 85, 77), "kisko": (102, 92, 83), "kylki": (80, 54, 39), "pylvas": (116, 118, 113), "lanka": (56, 51, 46)}


def uv_vari(nimi):
    return (.56 + .09 * list(VARIT).index(nimi), .5)


def tekstuurit(kansio, nimi):
    """Likainen sepeli, tahriintuneet pölkyt ja ruosteiset kiskot. Kuva jatkuu saumatta radan suunnassa."""
    r = np.random.default_rng(4)

    def laiskat(nx, ny):
        """Pehmeä kohina, joka toistuu pystysuunnassa saumatta."""
        g = r.normal(0, 1, (ny, nx + 2))
        x, y = np.linspace(0, nx, TW), np.arange(TH) * ny / TH
        i, j = x.astype(int), y.astype(int)
        u, v = x - i, (y - j)[:, None]
        u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v)
        k = (j + 1) % ny
        return (g[j][:, i] * (1 - u) + g[j][:, i + 1] * u) * (1 - v) + (g[k][:, i] * (1 - u) + g[k][:, i + 1] * u) * v

    def sekoita(osa, vari, a):
        osa += (np.array(vari, np.float32) - osa) * np.clip(a, 0, 1)[..., None]
    rgb = np.zeros((TH, TW, 3), np.float32)
    q = TH // 256
    kivi = np.repeat(np.repeat(r.normal(0, 1, (TH // q, TW // q)), q, 0), q, 1)
    hieno = r.normal(0, 1, (TH, TW))
    rgb[:] = np.array(VARIT["sora"], np.float32) * (1 + .17 * kivi + .08 * hieno + .07 * laiskat(10, 6))[..., None]
    x = (np.arange(TW) + .5) / TW / .5 * 3.2 - 1.6     # vasen puolikas = penkereen 3,2 m leveä pinta
    polkky = np.abs(x) < 1.3
    for i in range(8):
        y0, k = int((i + .5) * TH / 8) - 7 * q, r.uniform(.84, 1.06)
        rgb[y0:y0 + 14 * q, polkky] = np.array((112, 105, 95), np.float32) * (k * (1 + .07 * hieno[y0:y0 + 14 * q, polkky]))[..., None]
    lika = laiskat(26, 10)
    sekoita(rgb, VARIT["sora"], np.where(polkky, np.clip(lika * .55 - .1, 0, .6), 0)[..., :] * np.ones((TH, 1)))  # soraa pölkkyjen päällä
    d = np.abs(np.abs(x) - .8)
    vasen = np.arange(TW) < TW // 2
    sekoita(rgb, (84, 58, 42), np.where(vasen, np.clip(1 - d / .38, 0, 1) * .62, 0) * (1 + .25 * laiskat(20, 16)))  # ruostetta kiskojen vierellä
    sekoita(rgb, (52, 46, 41), np.where(vasen, np.clip(1 - np.abs(x) / .42, 0, 1) * .30, 0) * (1 + .3 * laiskat(16, 5)))  # öljyä keskellä
    sekoita(rgb, (94, 92, 66), np.where(vasen, np.clip((np.abs(x) - 1.25) / .35, 0, 1), 0) * np.clip(.2 + .4 * laiskat(40, 9), 0, .6))  # heinää reunalla
    for i, v in enumerate(VARIT.values()):
        rgb[:, int((.56 + .09 * i - .04) * TW):int((.56 + .09 * i + .045) * TW)] = v
    reuna = slice(int(.52 * TW), int(.605 * TW))  # penkereen luiska: soraa, maata ja heinää, jotta raja maisemaan pehmenee
    n = reuna.stop - reuna.start
    rgb[:, reuna] = np.array((100, 95, 80), np.float32) * (1 + .10 * kivi[:, :n] + .06 * hieno[:, :n])[..., None]
    sekoita(rgb[:, reuna], (90, 90, 64), np.clip(.12 + .3 * laiskat(60, 12)[:, :n], 0, .55))
    kiskot = slice(int(.61 * TW), int(.69 * TW))
    kylki = slice(int(.70 * TW), int(.78 * TW))
    for s, m in ((kiskot, .05), (kylki, .05)):
        rgb[:, s] *= (1 + m * laiskat(8, 24)[:, :s.stop - s.start])[..., None]
    orm = np.zeros_like(rgb)
    orm[..., 0], orm[..., 1] = 255, 235
    orm[:, kiskot, 1], orm[:, kiskot, 2] = 150, 90
    kuvat = {}
    os.makedirs(kansio, exist_ok=True)
    for paate, data in (("albedo", rgb), ("comp", orm)):
        im = bpy.data.images.get(f"{nimi}_{paate}") or bpy.data.images.new(f"{nimi}_{paate}", TW, TH, alpha=False)
        if paate == "comp":
            im.colorspace_settings.name = "Non-Color"
        px = np.ones((TH, TW, 4), np.float32)
        px[..., :3] = np.clip(data[::-1], 0, 255) / 255
        im.pixels.foreach_set(px.ravel())
        im.filepath_raw, im.file_format = os.path.join(kansio, f"{nimi}_{paate}.png"), "PNG"
        im.save()
        kuvat[paate] = im
    return kuvat


class Atlas:
    uv_vari = staticmethod(uv_vari)


class Rata(R.Malli):
    """f = pohjoinen, r = itä, z = korkeus mallin origosta."""

    def __init__(self, tiedot):
        super().__init__(Atlas())
        self.t = tiedot

    def nauha(self, pisteet, poikki, uv):
        """Pyyhkii poikkileikkauksen [(oikealle, ylös)] pisteitä [(x, y, h, suunta, matka)] pitkin."""
        idx = []
        for x, y, h, kulma, _ in pisteet:
            ox, oy = math.cos(kulma), -math.sin(kulma)
            idx.append([self.piste(y + oy * r - self.t["y"], x + ox * r - self.t["x"], h + z - self.t["alt"]) for r, z in poikki])
        v0 = math.floor(pisteet[0][4] / LAATTA)
        for i in range(len(pisteet) - 1):
            va, vb = pisteet[i][4] / LAATTA - v0, pisteet[i + 1][4] / LAATTA - v0
            for k in range(len(poikki) - 1):
                (ua, ub) = uv[k]
                self.tahko([idx[i][k], idx[i][k + 1], idx[i + 1][k + 1], idx[i + 1][k]],
                           [(ua, va), (ub, va), (ub, vb), (ua, vb)])

    def rata(self, pisteet, taso, silta=None):
        """silta: None = penger, muuten [kaide vasemmalla, kaide oikealla]."""
        d = .012 * taso  # limittyvät penkereet eri korkeuksille
        sora, kisko, kylki = (uv_vari(n)[0] for n in ("sora", "kisko", "kylki"))
        y = PINTA - .17 - d
        if silta:
            self.kansi(pisteet, y, silta)
        else:
            self.nauha(pisteet, [(-6.6, -3.2), (-2.55, -.45), (-1.6, y), (1.6, y), (2.55, -.45), (6.6, -3.2)],
                       [(sora - .03, sora + .02)] * 2 + [(.004, .496)] + [(sora - .02, sora + .03)] * 2)
        for r in (-.8, .8):
            self.nauha(pisteet, [(r - .05, y - .02), (r - .036, PINTA), (r + .036, PINTA), (r + .05, y - .02)],
                       [(kylki, kylki), (kisko, kisko), (kylki, kylki)])

    def kansi(self, pisteet, y, kaiteet):
        """Sillan betonikaukalo, sepeli ja kaiteet."""
        sora, harmaa = uv_vari("sora")[0], uv_vari("pylvas")[0]
        h, s = (harmaa, harmaa), (sora - .02, sora + .02)
        self.nauha(pisteet, [(2.3, -.75), (-2.3, -.75), (-2.3, .4), (-2.1, .4), (-2.1, y), (-1.6, y), (1.6, y), (2.1, y), (2.1, .4),
                             (2.3, .4), (2.3, -.75)], [h, h, h, h, s, (.004, .496), s, h, h, h])
        for puoli, on in zip((-1, 1), kaiteet):
            if not on:
                continue
            r = 2.2 * puoli
            for z in (.9, 1.4):
                self.nauha(pisteet, [(r - .03, z), (r, z + .05), (r + .03, z), (r - .03, z)], [h, h, h])
            for a, b in zip(pisteet, pisteet[1:]):
                L = math.hypot(b[0] - a[0], b[1] - a[1])
                n = max(1, round(L / 2))
                for i in range(n):
                    q = [a[k] + (b[k] - a[k]) * (i + .5) / n for k in range(4)]
                    x, yy = q[0] + math.cos(a[3]) * r - self.t["x"], q[1] - math.sin(a[3]) * r - self.t["y"]
                    z = q[2] - self.t["alt"]
                    self.palkki((x, yy, z + .4), (x, yy, z + 1.42), .06, .06, "pylvas")

    def pilari(self, p):
        """Maatuki tai pilari kannen alta maan sisään."""
        ox, oy = math.cos(p["kulma"]), -math.sin(p["kulma"])
        x, y, z = p["x"] - self.t["x"], p["y"] - self.t["y"], p["h"] - self.t["alt"]

        def k(r, f, zz):  # (pohjoiseen, itään, ylös)
            return y + oy * r + ox * f, x + ox * r - oy * f, zz
        R_, F, z0, z1 = 2.1, .4, z - 12.0, z - .74
        kulmat = [(-R_, -F), (R_, -F), (R_, F), (-R_, F)]
        for (r0, f0), (r1, f1) in zip(kulmat, kulmat[1:] + kulmat[:1]):
            self.taso([k(r0, f0, z0), k(r1, f1, z0), k(r1, f1, z1), k(r0, f0, z1)], "pylvas")

    def lanka(self, pisteet):
        u = uv_vari("lanka")[0]
        s = .022
        for a, b in ((0, 1), (1, 2)):
            for korkeus in (lambda p: R_LANKA, lambda p: p[4]):
                p = [(q[0], q[1], q[2] + PINTA + korkeus(q), q[3], 0) for q in pisteet]
                kolmio = [(-s, 0), (0, s * 1.6), (s, 0), (-s, 0)]
                self.nauha(p, kolmio[a:b + 1] if a == 0 else kolmio[1:], [(u, u)] * 3)

    def palkki(self, a, b, w, h, vari):
        """Suorakulmainen palkki pisteestä a pisteeseen b (x, y, z)."""
        a, b = np.array(a, float), np.array(b, float)
        d = (b - a) / np.linalg.norm(b - a)
        u = np.cross(d, (0, 0, 1) if abs(d[2]) < .9 else (0, 1, 0))
        u = u / np.linalg.norm(u) * w / 2
        v = np.cross(u, d)
        v = v / np.linalg.norm(v) * h / 2
        k = [a - u - v, a + u - v, a + u + v, a - u + v, b - u - v, b + u - v, b + u + v, b - u + v]
        for q in ((0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (3, 2, 1, 0), (4, 5, 6, 7)):
            self.taso([(k[i][1], k[i][0], k[i][2]) for i in q], vari)

    def portaali(self, p):
        ox, oy = math.cos(p["kulma"]), -math.sin(p["kulma"])
        z0 = p["h"] + PINTA - self.t["alt"]

        def q(r, z):
            return p["x"] + ox * r - self.t["x"], p["y"] + oy * r - self.t["y"], z0 + z
        if p["r1"] is None:  # yksittäispylväs ja kääntöorsi
            r = p["r0"]
            self.palkki(q(r, -1.1 if p["silta"] else -3.0), q(r, 8.0), .24, .24, "pylvas")
            self.palkki(q(r, 7.35), q(0, 7.35), .06, .06, "pylvas")
            self.palkki(q(r, 6.1), q(0, 7.3), .06, .06, "pylvas")
            self.palkki(q(r * .55, 6.5), q(-.1 if r > 0 else .1, 6.14), .04, .04, "pylvas")
            return
        for r in (p["r0"], p["r1"]):
            self.palkki(q(r, -1.1 if p["silta"] else -3.0), q(r, 8.6), .28, .28, "pylvas")
        for z in (7.95, 8.5):  # ristikkopalkki: kaksi paarretta ja vinosauvat
            self.palkki(q(p["r0"], z), q(p["r1"], z), .12, .09, "pylvas")
        n = max(2, round((p["r1"] - p["r0"]) / 1.6))
        for i in range(n):
            a, b = (p["r0"] + (p["r1"] - p["r0"]) * (i + k) / n for k in (0, 1))
            self.palkki(q(a, 7.95 if i % 2 else 8.5), q(b, 8.5 if i % 2 else 7.95), .06, .06, "pylvas")
        for r in p["raiteet"]:
            self.palkki(q(r + .9, 7.95), q(r + .9, 6.2), .07, .07, "pylvas")
            self.palkki(q(r + .9, 6.35), q(r - .1, 6.14), .04, .04, "pylvas")
            self.palkki(q(r, 7.95), q(r, 7.35), .05, .05, "lanka")


R_LANKA = 6.1


def vie(ob, kansio):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    polku = os.path.join(kansio, ob.name + ".gltf")
    bpy.ops.export_scene.gltf(filepath=polku, use_selection=True, export_format="GLTF_SEPARATE", export_yup=True, export_apply=True,
                              export_animations=False, export_cameras=False, export_lights=False, export_image_format="AUTO")
    with open(polku, encoding="utf8") as t:
        g = json.load(t)
    for im in g.get("images", []):
        ylim = os.path.join(kansio, im["uri"])
        im["uri"] = os.path.basename(im["uri"])
        if os.path.exists(ylim):
            os.remove(ylim)
        if not os.path.exists(os.path.join(kansio, "..", "texture", im["uri"])):
            raise RuntimeError(f"tekstuuri puuttuu: {im['uri']}")
    with open(polku, "w", encoding="utf8") as t:
        json.dump(g, t)


def materiaali(nimi, kuvat):
    mat = bpy.data.materials.new(nimi)
    mat.use_nodes = True
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    a, c = nt.nodes.new("ShaderNodeTexImage"), nt.nodes.new("ShaderNodeTexImage")
    a.image, c.image = kuvat["albedo"], kuvat["comp"]
    nt.links.new(a.outputs["Color"], b.inputs["Base Color"])
    ero = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(c.outputs["Color"], ero.inputs["Color"])
    nt.links.new(ero.outputs["Green"], b.inputs["Roughness"])
    nt.links.new(ero.outputs["Blue"], b.inputs["Metallic"])
    return mat


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with open(os.path.join(JUURI, "..", "data", "rakenne.json"), encoding="utf8") as t:
        mallit = json.load(t)
    if os.path.isdir(OBJEKTIT):
        shutil.rmtree(OBJEKTIT)
    kolmioita, obt = 0, []
    for r in mallit:
        nimi = r["nimi"]
        juuri = os.path.join(OBJEKTIT, nimi)
        os.makedirs(os.path.join(juuri, "model"))
        m = Rata(r)
        for o in r["radat"]:
            m.rata(o["p"], o["taso"], o["silta"])
        for p in r["pilarit"]:
            m.pilari(p)
        for o in r["langat"]:
            m.lanka(o["p"])
        for p in r["portaalit"]:
            m.portaali(p)
        ob = m.objekti(f"{nimi}_LOD0", materiaali(nimi, tekstuurit(os.path.join(juuri, "texture"), nimi)))
        kolmioita += sum(len(p.vertices) - 2 for p in ob.data.polygons)
        vie(ob, os.path.join(juuri, "model"))
        obt.append((ob, r))
        R.kirjoita(os.path.join(juuri, "model", f"{nimi}.xml"),
                   f'<?xml version="1.0" encoding="utf-8"?>\n<ModelInfo version="1.1" guid="{{{uuid.uuid5(R.NS, nimi)}}}">\n'
                   f'  <LODS>\n    <LOD minSize="0" ModelFile="{nimi}_LOD0.gltf"/>\n  </LODS>\n</ModelInfo>\n')
        R.kirjoita(os.path.join(juuri, "model", "model.cfg"), f"[models]\nnormal={nimi}.xml\n")
        R.kirjoita(os.path.join(juuri, "texture", "texture.cfg"), "[fltsim]\nfallback.1=..\\..\\..\\..\\texture\n")
        R.kirjoita(os.path.join(juuri, "sim.cfg"),
                   f"[VERSION]\nMajor=1\nMinor=0\n\n[fltsim.0]\ntitle={r['otsikko']}\nmodel=\ntexture=\n\n"
                   "[General]\ncategory=StaticObject\n\n[contact_points]\nwheel_radius=0\nstatic_pitch=0.0\nstatic_cg_height=0\n")
    R.projekti()
    info = os.path.join(R.JUURI, "PackageDefinitions", R.PAKETTI, "ContentInfo")
    os.makedirs(info, exist_ok=True)
    shutil.copy(os.path.join(JUURI, "PackageDefinitions", "harraste-suomi-junat", "ContentInfo", "Thumbnail.jpg"), info)
    print(f"MALLEJA {len(mallit)}, kolmioita {kolmioita}")
    if "--kuva" in sys.argv:
        kuvaa(obt)
    print("VALMIS")


def kuvaa(obt):
    from mathutils import Vector
    sc = bpy.context.scene
    motit = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    sc.render.engine = next((m for m in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT") if m in motit), motit[0])
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("w")
    sc.world, w.use_nodes = w, True
    w.node_tree.nodes["Background"].inputs[0].default_value = (.6, .7, .85, 1)
    bpy.ops.object.light_add(type="SUN", rotation=(.7, .3, .4))
    bpy.context.object.data.energy = 3
    for m in bpy.data.materials:
        m.use_backface_culling = True
    # mallin -Y on pohjoinen ja -X itä
    ihin = max(obt, key=lambda o: len(o[1]["radat"]) + len(o[1]["portaalit"]))[1]
    for ob, r in obt:
        ob.location = (-(r["x"] - ihin["x"]), -(r["y"] - ihin["y"]), r["alt"] - ihin["alt"])
    bpy.ops.mesh.primitive_plane_add(size=6000, location=(0, 0, -.2))
    g = bpy.data.materials.new("maa")
    g.use_nodes = True
    g.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (.2, .2, .15, 1)
    bpy.context.object.data.materials.append(g)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    p = max(ihin["portaalit"], key=lambda p: len(p["raiteet"]))
    k = Vector((-(p["x"] - ihin["x"]), -(p["y"] - ihin["y"]), p["h"] - ihin["alt"]))
    suunta = Vector((-math.sin(p["kulma"]), -math.cos(p["kulma"]), 0))
    sivu = Vector((suunta.y, -suunta.x, 0))
    for nimi, paikka, kohde, mm in (("rata_lahelta.png", k - suunta * 45 + sivu * 16 + Vector((0, 0, 11)), k + Vector((0, 0, 3)), 30),
                                    ("rata_ilmasta.png", k - suunta * 260 + sivu * 120 + Vector((0, 0, 130)), k + suunta * 40, 35)):
        cam.location = paikka
        cam.rotation_euler = (kohde - paikka).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens, cam.data.clip_end = mm, 9000
        sc.render.resolution_x, sc.render.resolution_y = 1600, 800
        sc.render.filepath = os.path.join(JUURI, "esikatselu", nimi)
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
