"""Muu kalusto: moottorijunat, veturit, yksikerrosvaunut ja tavaravaunut.

Päämitat Wikipediasta, muodot ja maalaukset arvioitu Wikimedia Commonsin valokuvista. Logoja ei ole.
Koordinaatit kuten rakenna_mallit.py:ssä: f eteenpäin, r oikealle, z ylös kiskon pinnasta.
"""
import math

import numpy as np

from rakenna_mallit import VARIT, Atlas, Malli

VALK, VIHR, TVIHR = (232, 231, 226), (84, 178, 48), (34, 128, 74)
HARM, KATTO, LASI, MUSTA = (98, 104, 108), (150, 150, 148), (40, 50, 58), (26, 28, 30)
LILA, PUN, KERMA = (146, 38, 132), (196, 34, 40), (226, 214, 184)
UUSIVIHR = (22, 150, 62)


# ------------------------------------------------------------------ apurit
def kori(m, f0, f1, leveys, keula=((0, 0),), pera=((0, 0),), kk=(.1, .12), kp=(.1, .12), kaari=0.0, n=4, kansi="katto"):
    """Kori profiileista: leveys [(z, puolileveys)], keula ja pera [(z, sisennys)]."""
    zt = sorted({z for z, _ in leveys} | {z for p in (keula, pera) for z, _ in p if leveys[0][0] < z < leveys[-1][0]})

    def arvo(p, z):
        return float(np.interp(z, [a for a, _ in p], [b for _, b in p]))
    tasot = []
    for z in zt:
        hw = arvo(leveys, z)
        tasot.append((z, hw, arvo(keula, z), arvo(pera, z), (kk[0], min(kk[1], hw * .8)), (kp[0], min(kp[1], hw * .8)), kaari))
    m.runko(tasot, f0, f1, kansi=kansi, n=n)


def profiili(hw, z0, zs, zk):
    """Suorat seinät korkeuteen zs ja kaareva katto korkeuteen zk."""
    h = zk - zs
    return [(z0, hw), (zs, hw), (zs + .45 * h, hw * .92), (zs + .8 * h, hw * .72), (zk, hw * .42)]


def pohjamaali(a, seina, zs, helma=1.0, katto=KATTO, alle=HARM):
    for k in (a.kylki, a.keula, a.pera):
        k.rgb[:] = alle
        k.laatikko(-20, 20, helma, zs, seina)
        k.laatikko(-20, 20, zs, 5.4, katto, karheus=.55)


def valot(p, r, z, w=.2, h=.14):
    for s in (1, -1):
        p.laatikko(*sorted((s * (r - w), s * (r + w))), z - h, z + h, MUSTA, .05, karheus=.1)
        p.laatikko(*sorted((s * r, s * (r + w - .03))), z - h + .03, z + h - .03, (245, 245, 238), .06, karheus=.05)
        p.laatikko(*sorted((s * (r - w + .04), s * (r - .03))), z - h + .04, z + h - .04, (170, 26, 26), .05, karheus=.1)


def tuulilasi(p, z0, z1, w0, w1):
    p.monikulmio([(-w0, z0), (w0, z0), (w1, z1), (-w1, z1)], MUSTA, karheus=.07)
    p.monikulmio([(-w0 + .1, z0 + .1), (w0 - .1, z0 + .1), (w1 - .1, z1 - .1), (-w1 + .1, z1 - .1)], (54, 66, 74), karheus=.05)
    for s in (-1, 1):
        p.monikulmio([(s * .1, z0 + .05), (s * .14, z0 + .05), (s * .42, z0 + .62), (s * .38, z0 + .62)], (14, 14, 14))


def valikko(p, zs, seina=(206, 204, 198)):
    """Vaunun pääty, jossa on kulkuaukko ja palje."""
    p.laatikko(-1.8, 1.8, 1.0, zs, seina)
    p.laatikko(-.62, .62, 1.05, 3.2, (30, 31, 33), .05, karheus=.8)
    p.lika(9, .08)


def ovipari(k, f, z0, z1, vari, w=.65, lasi=True):
    k.laatikko(f - w - .05, f + w + .05, z0 - .04, z1 + .04, (70, 74, 74), .04)
    for s in (-1, 1):
        x0, x1 = sorted((f, f + s * w))
        k.laatikko(x0 + .02, x1 - .02, z0, z1, vari, .03)
        if lasi:
            k.ikkuna(x0 + .14, x1 - .14, z0 + (z1 - z0) * .42, z1 - .2, True, .08)


def raidat(p, z0, z1):
    """Keltamustat varoitusraidat päädyn alaosaan."""
    p.laatikko(-1.8, 1.8, z0, z1, (226, 186, 30))
    for x in np.arange(-2.4, 2.5, .44):
        p.monikulmio([(x, z0), (x + .2, z0), (x + .2 + (z1 - z0), z1), (x + (z1 - z0), z1)], MUSTA)
    p.laatikko(-1.8, 1.8, z0 - 1, z0, HARM)


def kuvakentta(k, f, s=1, z0=1.0, z1=3.5):
    """Vino vihreä metsäaihe."""
    def x(d):
        return f + s * d
    h = z1 - z0
    k.monikulmio([(x(-1.6), z0), (x(1.3), z0), (x(2.4), z1), (x(-.5), z1)], (120, 198, 88))
    for d, kork, v in ((-1.1, .5, TVIHR), (-.55, .75, (44, 146, 80)), (.35, .6, (60, 160, 84)), (.9, .42, TVIHR)):
        k.monikulmio([(x(d - .3), z0), (x(d + .3), z0), (x(d), z0 + kork * h)], v)


def kattolaatikot(m, paikat, z, hw, h=.3, vari="kattolaite"):
    for f0, f1 in paikat:
        m.laatikko(f0, f1, -hw, hw, z, z + h, vari, .1)


def alusta(m, f0, f1, z0=.45, z1=1.1, hw=1.25):
    m.laatikko(f0, f1, -hw, hw, z0, z1, "alusta")


def palje(m, f, s, z0=1.05, z1=3.3):
    m.laatikko(*sorted((f, f + s * .24)), -.66, .66, z0, z1, "kumi")


def virroitin(m, f, s, zk, nostettu=True):
    """Virroitin katon korkeudella zk."""
    for r in (-.55, .55):
        m.lierio((f - .8, r, zk + .2), (f + .8, r, zk + .2), .04, "puna", 6)
        for d in (-.7, .7):
            m.lierio((f + d, r, zk - .1), (f + d, r, zk + .2), .06, "harmaa", 6)
    h = 6.1 if nostettu else zk + .5
    polvi = np.array((f + s * 1.2, 0, zk + (h - zk) * .45))
    paa = np.array((f - s * .2, 0, h - .06))
    m.lierio((f - s * .7, 0, zk + .2), polvi, .06, "puna", 6)
    for r in (-.1, .1):
        m.lierio((polvi[0], r, polvi[2]), (paa[0], r * 4.5, paa[2]), .03, "musta", 5)
    for d in (-.18, .18):
        m.lierio((paa[0] + d, -.8, h), (paa[0] + d, .8, h), .03, "musta", 5)


# ------------------------------------------------------------------ Sm3 Pendolino
SM3_P, SM3_V = 28.14, 25.9


def sm3_kylki(k, L, keula):
    h = L / 2
    k.laatikko(-20, 20, 1.22, 1.62, VIHR)
    k.vaaka(-20, 20, 1.0, (60, 64, 66), .03)
    alku = h - 8.3 if keula else h - 3.2
    kuvakentta(k, alku - .9, -1, 1.62, 3.12)
    for f in np.arange(-h + 3.2, alku - .2, 1.9):
        k.ikkuna(f - .62, f + .62, 2.02, 2.68, True, .16)
    for f in ([-h + 1.2, h - 6.0] if keula else [-h + 1.2, h - 1.2]):
        k.laatikko(f - .5, f + .5, 1.06, 3.0, (96, 100, 100), .06)
        k.laatikko(f - .47, f + .47, 1.09, 2.97, VALK, .05)
        k.ikkuna(f - .17, f + .17, 2.0, 2.65, True, .12)
    if keula:
        k.monikulmio([(h - 4.1, 2.12), (h - 2.2, 2.02), (h - 2.95, 2.62), (h - 3.75, 2.84)], MUSTA, karheus=.08)
        k.monikulmio([(h - 2.4, 1.2), (h, 1.0), (h, 1.5), (h - 2.4, 1.64)], VIHR)


def sm3_maalaus(keula):
    def tee():
        L = SM3_P if keula else SM3_V
        a = Atlas(L)
        pohjamaali(a, VALK, 3.12)
        sm3_kylki(a.kylki, L, keula)
        a.kylki.lika(21, .06)
        valikko(a.pera, 3.1)
        if not keula:
            valikko(a.keula, 3.1)
            return a
        p = a.keula
        p.laatikko(-1.8, 1.8, .2, 5.4, VALK)
        p.laatikko(-1.8, 1.8, 1.0, 1.56, VIHR)
        p.laatikko(-1.8, 1.8, .2, .72, HARM)
        p.laatikko(-.62, .62, 1.62, 1.8, (112, 118, 120), .05)
        tuulilasi(p, 2.0, 3.3, 1.12, .84)
        valot(p, 1.0, 1.82, .26, .12)
        p.lika(22, .05)
        return a
    return tee


def sm3(keula):
    def tee(a, hieno):
        m, L, n = Malli(a), SM3_P if keula else SM3_V, 6 if hieno else 3
        h = L / 2 - .1
        lev = [(.5, 1.36), (1.0, 1.52), (1.7, 1.6), (2.3, 1.56), (3.1, 1.36), (3.45, 1.12), (3.65, .75), (3.73, .4)]
        if keula:
            kori(m, -h, h, lev, ((.5, .75), (.8, .2), (1.2, 0), (1.6, .12), (2.0, .6), (3.1, 2.5), (3.45, 3.3), (3.73, 4.8)),
                 kk=(1.7, .85), kaari=.3, n=n)
        else:
            kori(m, -h, h, lev, n=n if hieno else 2)
            palje(m, h, 1)
        palje(m, -h, -1)
        for f in (-9.5, 9.5):
            m.teli(f, 2.7, .89, hieno)
        alusta(m, -7.5, 7.5, .4, .6, 1.2)
        kattolaatikot(m, [(-h + 2, -h + 5), (-1.5, 1.5)], 3.66, .62, .16, "katto")
        if not keula and hieno:
            m.laatikko(h - 5, h - 2, -.8, .8, 3.64, 3.84, "kattolaite", .1)
        return m
    return tee


# ------------------------------------------------------------------ Sm5 ja Sm7 (Flirt)
SM5_P, SM5_V, SM7_P = 20.6, 17.0, 26.6
FLIRT = [(.42, 1.45), (.75, 1.58), (3.1, 1.6), (3.55, 1.5), (3.85, 1.25), (3.98, .95)]
FLIRT_KEULA = ((.42, .55), (.8, .08), (1.3, 0), (1.9, .2), (3.3, 1.35), (3.7, 1.9), (3.98, 2.8))


def sm5_maalaus(keula):
    def tee():
        L = SM5_P if keula else SM5_V
        a, h = Atlas(L), L / 2
        pohjamaali(a, VALK, 3.42, .8, (138, 140, 142))
        k = a.kylki
        x1 = h - 3.4 if keula else 20
        k.laatikko(-20, x1, 1.02, 3.0, LILA, .5 if keula else 0)
        k.laatikko(-20, x1 - .9, 1.72, 2.78, (52, 54, 58), .12)
        k.laatikko(-20, 20, 3.2, 3.32, LILA)
        ovet = (h - 6.6, -h + 4.6) if keula else (-3.8, 3.8)
        for f in np.arange(-h + 1.4, x1 - 1.3, 1.95):
            if min(abs(f - o) for o in ovet) > 1.45:
                k.ikkuna(f - .78, f + .78, 1.78, 2.72, True, .1)
        for o in ovet:
            ovipari(k, o, .72, 2.85, (236, 236, 232))
        if keula:
            k.monikulmio([(h - 3.0, 1.9), (h - 1.35, 1.9), (h - 2.1, 2.75), (h - 3.0, 2.75)], MUSTA, karheus=.08)
            p = a.keula
            p.laatikko(-1.8, 1.8, .2, 5.4, VALK)
            p.laatikko(-1.8, 1.8, .2, .85, (66, 68, 72))
            p.laatikko(-1.15, 1.15, 1.25, 1.95, LILA, .2)
            tuulilasi(p, 1.9, 3.45, 1.22, 1.02)
            p.laatikko(-.62, .62, 3.2, 3.42, (255, 150, 30), .03, valo=(255, 150, 30))
            valot(p, 1.25, 1.72, .18, .12)
        for p in (a.pera,) if keula else (a.pera, a.keula):
            valikko(p, 3.42)
        k.lika(31, .06)
        return a
    return tee


def sm5(keula):
    def tee(a, hieno):
        m, L, n = Malli(a), SM5_P if keula else SM5_V, 6 if hieno else 3
        h = L / 2 - .25
        kori(m, -h, h + (.2 if keula else 0), FLIRT, FLIRT_KEULA if keula else ((0, 0),),
             kk=(1.2, .6) if keula else (.1, .12), kaari=.25 if keula else 0, n=n if keula else 2)
        for s in (-1,) if keula else (-1, 1):
            m.laatikko(*sorted((s * h, s * L / 2)), -1.35, 1.35, .9, 3.6, "kumi")
        m.teli(-L / 2, 2.7, .78, hieno)  # vaunujen yhteinen teli
        if keula:
            m.teli(h - 3.9, 2.7, .87, hieno)
            kattolaatikot(m, [(-h + 1, -2), (-1.2, 4.6)], 3.95, 1.0, .34)
        else:
            m.teli(L / 2, 2.7, .78, hieno)
            kattolaatikot(m, [(-6.5, -3)], 3.95, 1.0, .34)
            virroitin(m, 2.5, 1, 4.0)
        return m
    return tee


def sm7_maalaus(keula):
    def tee():
        a, h = Atlas(SM7_P), SM7_P / 2
        pohjamaali(a, (236, 237, 235), 3.45, .75, (176, 178, 178))
        k = a.kylki
        # vihreä keula hajoaa vaakaraidoiksi
        for i, z in enumerate(np.arange(.75, 3.45, .18)):
            w = .18 * (.85 - .06 * (i % 3))
            if keula:
                k.laatikko(h - 12.5 + .55 * i, 20, z, z + w * .62, UUSIVIHR)
            else:
                k.laatikko(-6 + .45 * i, 6.5 + .3 * i, z, z + w * .62, UUSIVIHR)
        if keula:
            k.monikulmio([(h - 8.2, .75), (20, .75), (20, 3.45), (h - 6.2, 3.45)], UUSIVIHR)
        ovet = (h - 8.0, -h + 6.4) if keula else (-6.4, 6.4)
        for f in np.arange(-h + 1.8, h - (5.6 if keula else 1.2), 1.95):
            if min(abs(f - o) for o in ovet) > 1.45:
                k.ikkuna(f - .7, f + .7, 1.75, 2.65, True, .14)
        for o in ovet:
            ovipari(k, o, .72, 2.85, UUSIVIHR)
        if keula:
            k.ikkuna(h - 4.5, h - 3.95, 1.9, 2.8, False, .1)
            k.monikulmio([(h - 3.3, 2.1), (h - 1.55, 1.95), (h - 2.2, 2.75), (h - 3.0, 2.72)], MUSTA, karheus=.08)
            p = a.keula
            p.laatikko(-1.8, 1.8, .2, 5.4, UUSIVIHR)
            p.laatikko(-1.8, 1.8, 3.5, 5.4, (176, 178, 178))
            p.laatikko(-.8, .8, .2, 1.15, MUSTA, .1)
            tuulilasi(p, 1.85, 3.5, 1.2, .95)
            for s in (1, -1):
                p.monikulmio([(s * .95, 1.45), (s * 1.12, 1.45), (s * 1.5, 2.05), (s * 1.38, 2.1)], (235, 60, 50), karheus=.1)
        for p in (a.pera,) if keula else (a.pera, a.keula):
            valikko(p, 3.45)
        k.lika(33, .05)
        return a
    return tee


def sm7(keula):
    def tee(a, hieno):
        m, L, n = Malli(a), SM7_P, 6 if hieno else 3
        h = L / 2 - .2
        kori(m, -h, h + (.15 if keula else 0), FLIRT, FLIRT_KEULA if keula else ((0, 0),),
             kk=(1.25, .7) if keula else (.1, .12), kaari=.3 if keula else 0, n=n if keula else 2)
        for s in (-1,) if keula else (-1, 1):
            palje(m, s * h, s)
        for f in (-9.5, 9.2):
            m.teli(f, 2.6, .87, hieno)
        kattolaatikot(m, [(-9, -4), (-2, 4)], 3.95, 1.0, .34)
        if not keula:
            virroitin(m, 7, 1, 4.0)
        return m
    return tee


# ------------------------------------------------------------------ Sm4, Sm2 ja Dm12
SM4_P, SM2_P, DM12_P = 27.2, 26.5, 25.2


def vihrea_kylki(k, L, ovet, ikkunat, z0, z1):
    k.laatikko(-20, 20, 1.28, 1.62, VIHR)
    for f in ikkunat:
        if min(abs(f - o) for o in ovet) > 1.35:
            k.ikkuna(f - .62, f + .62, z0, z1, True, .1)
    for o in ovet:
        ovipari(k, o, .62, 2.95, VIHR)


def sm4_maalaus():
    a, h = Atlas(SM4_P), SM4_P / 2
    pohjamaali(a, VALK, 3.55, .95, (158, 158, 155))
    k = a.kylki
    kuvakentta(k, h - 6.0, -1, 1.62, 3.5)
    vihrea_kylki(k, SM4_P, (h - 8.4, -h + 7.2), np.arange(-h + 1.5, h - 3.6, 1.75), 1.95, 2.85)
    k.ikkuna(h - 2.1, h - 1.25, 2.1, 2.95, False, .1)
    for x in np.arange(-h + 2, h - 2, 1.2):
        k.viiva(x, 3.6, 4.3, (110, 110, 108), .03)
    k.lika(41, .07)
    p = a.keula
    p.laatikko(-1.8, 1.8, .9, 5.4, VALK)
    p.laatikko(-1.8, 1.8, 1.45, 1.72, VIHR)
    p.laatikko(-1.2, 1.2, .8, 1.35, MUSTA, .2)
    tuulilasi(p, 2.05, 3.3, 1.22, 1.14)
    p.laatikko(-.6, .6, 3.4, 3.62, (40, 36, 24), .03, valo=(255, 150, 30))
    valot(p, 1.12, 1.16, .22, .12)
    valikko(a.pera, 3.55)
    return a


def sm4(a, hieno):
    m, h, n = Malli(a), SM4_P / 2 - .2, 5 if hieno else 3
    kori(m, -h, h, profiili(1.6, .62, 3.5, 4.12), ((.62, .3), (1.0, .02), (1.9, 0), (3.4, .62), (3.8, 1.0), (4.12, 1.6)),
         kk=(.75, .5), kaari=.18, n=n)
    palje(m, -h, -1)
    for f in (-9.5, 9.5):
        m.teli(f, 2.6, .86, hieno)
    kattolaatikot(m, [(-9, -5), (-3.5, 3.5), (5, 9)], 4.08, .75, .26)
    m.laatikko(h - .1, h + .25, -.15, .15, .85, 1.1, "musta")
    virroitin(m, -11, -1, 4.1)
    return m


def sm2_maalaus():
    a, h = Atlas(SM2_P), SM2_P / 2
    vaalea, puna = (220, 220, 214), (200, 36, 38)
    pohjamaali(a, vaalea, 3.45, .95, (140, 140, 138))
    k = a.kylki
    k.laatikko(-20, 20, 1.02, 1.95, puna)
    k.laatikko(-20, 20, 1.9, 3.0, (206, 206, 202))
    ovet = (h - 6.6, -h + 6.6)
    for f in np.arange(-h + 1.6, h - 2.4, 1.72):
        if min(abs(f - o) for o in ovet) > 1.3:
            k.ikkuna(f - .62, f + .62, 2.1, 2.92, True, .08)
    for o in ovet:
        ovipari(k, o, 1.0, 3.05, (172, 24, 40))
    k.ikkuna(h - 1.6, h - .75, 2.2, 2.95, False, .08)
    k.lika(43, .09)
    p = a.keula
    p.laatikko(-1.8, 1.8, .95, 2.05, puna)
    p.laatikko(-1.8, 1.8, 2.05, 5.4, vaalea)
    p.laatikko(-1.8, 1.8, 3.45, 5.4, (170, 170, 167))
    for x0, x1 in ((-1.4, -.62), (-.5, .5), (.62, 1.4)):
        p.ikkuna(x0, x1, 2.25, 3.02, False, .08)
    valot(p, 1.0, 1.5, .2, .14)
    p.laatikko(-.28, .28, 3.3, 3.55, (240, 240, 230), .1, karheus=.1)
    p.lika(44, .08)
    valikko(a.pera, 3.45, vaalea)
    return a


def sm2(a, hieno):
    m, h, n = Malli(a), SM2_P / 2 - .25, 5 if hieno else 3
    kori(m, -h, h, profiili(1.55, .95, 3.4, 4.05), ((.95, .1), (1.4, 0), (2.1, .02), (3.1, .22), (3.6, .6), (4.05, 1.6)),
         kk=(.7, .6), kaari=.22, n=n)
    palje(m, -h, -1)
    for f in (-9.5, 9.5):
        m.teli(f, 2.6, .86, hieno)
    alusta(m, -7, 7, .45, 1.0, 1.3)
    m.laatikko(h - .3, h + .25, -.16, .16, .8, 1.06, "musta")
    kattolaatikot(m, [(h - 4.2, h - 2.4), (-2, 1.5), (-9, -6.4)], 4.0, .6, .3)
    virroitin(m, -4, -1, 4.02)
    return m


def dm12_maalaus():
    a, h = Atlas(DM12_P), DM12_P / 2
    pohjamaali(a, VALK, 3.45, .9, (190, 190, 186))
    k = a.kylki
    kuvakentta(k, 3.0, 1, 1.62, 3.4)
    vihrea_kylki(k, DM12_P, (-5.2, 5.2), np.arange(-h + 3.2, h - 2.6, 1.65), 1.95, 2.8)
    for s in (1, -1):
        k.ikkuna(*sorted((s * (h - 1.7), s * (h - .95))), 2.1, 2.9, False, .1)
    k.lika(45, .07)
    for p in (a.keula, a.pera):
        p.laatikko(-1.8, 1.8, .2, 5.4, VALK)
        p.laatikko(-1.8, 1.8, 1.3, 1.68, VIHR)
        p.laatikko(-1.8, 1.8, .2, .98, (232, 190, 24))
        p.laatikko(-.75, .75, .2, 1.0, MUSTA, .05)
        tuulilasi(p, 2.1, 3.2, 1.24, 1.16)
        p.laatikko(-.6, .6, 3.4, 3.7, MUSTA, .14, karheus=.1)
        for s in (1, -1):
            p.laatikko(*sorted((s * .15, s * .4)), 3.45, 3.65, (244, 244, 236), .1, karheus=.05)
        valot(p, 1.08, 1.5, .22, .11)
    return a


def dm12(a, hieno):
    m, h, n = Malli(a), DM12_P / 2 - .25, 5 if hieno else 3
    e = ((.45, .2), (.9, 0), (2.0, .03), (3.2, .4), (3.7, .9), (4.2, 2.0))
    kori(m, -h, h, profiili(1.43, .45, 3.4, 4.2), e, e, kk=(.6, .45), kp=(.6, .45), kaari=.12, n=n)
    for f in (-8.6, 8.6):
        m.teli(f, 1.9, .77, hieno)
    for s in (-1, 1):
        m.laatikko(*sorted((s * (h - .2), s * (h + .22))), -.15, .15, .7, .95, "musta")
    kattolaatikot(m, [(-6, -2), (1, 6)], 4.12, .62, .26, "katto")
    return m


# ------------------------------------------------------------------ veturit
SR1_P, SR2_P, DR19_P, DV12_P = 18.96, 19.02, 18.0, 14.0


def sr1_maalaus():
    a = Atlas(SR1_P)
    pohjamaali(a, (228, 228, 222), 3.62, 1.3, (120, 122, 122))
    k = a.kylki
    k.laatikko(-9.5, 9.5, 1.3, 1.72, VIHR)
    k.laatikko(-9.5, -5.2, 1.72, 2.08, VIHR)
    k.monikulmio([(-4.6, 1.72), (-1.2, 1.72), (.6, 3.25), (-2.8, 3.25)], VIHR)
    k.monikulmio([(5.2, 1.72), (9.5, 1.72), (9.5, 2.08), (5.5, 2.08)], VIHR)
    for z in np.arange(1.95, 3.3, .2):
        k.vaaka(-6.0, 6.0, z, (120, 130, 118), .02, .5)
    for f in (-4.9, 4.4):
        k.ikkuna(f - .25, f + .25, 2.4, 2.9, False, .24)
    for s in (1, -1):
        k.laatikko(*sorted((s * 6.4, s * 7.2)), 1.36, 3.2, (214, 214, 208), .04)
        k.ikkuna(*sorted((s * 6.58, s * 7.02)), 2.35, 3.0, False, .06)
        k.ikkuna(*sorted((s * 7.6, s * 8.5)), 2.35, 3.0, False, .06)
    k.lika(51, .09)
    for p in (a.keula, a.pera):
        p.laatikko(-1.8, 1.8, 1.3, 2.15, VIHR)
        for x0, x1 in ((-1.36, -.06), (.06, 1.36)):
            p.ikkuna(x0, x1, 2.35, 3.12, False, .06)
        raidat(p, .95, 1.36)
        valot(p, 1.06, 1.68, .2, .13)
        p.laatikko(-.3, .3, 3.3, 3.52, (240, 240, 230), .1, karheus=.1)
        p.lika(52, .07)
    return a


def sr1(a, hieno):
    m, n = Malli(a), 4 if hieno else 2
    e = ((.95, .05), (2.2, 0), (3.2, .32), (3.65, .5), (3.95, 1.1))
    kori(m, -8.95, 8.95, [(.95, 1.5), (3.5, 1.5), (3.75, 1.3), (3.95, .95)], e, e, (.25, .2), (.25, .2), .06, n)
    for f in (-4.5, 4.5):
        m.teli(f, 3.0, 1.25, hieno)
    alusta(m, -2.6, 2.6, .4, .98, 1.3)
    kattolaatikot(m, [(-5.2, -2.2), (-1.4, 1.4), (2.2, 5.2)], 3.92, .85, .36)
    for s in (-1, 1):
        m.puskurit(s * 8.9, s)
        virroitin(m, s * 6.8, s, 3.96, s < 0)
    return m


def sr2_maalaus():
    a = Atlas(SR2_P)
    pohjamaali(a, (232, 232, 228), 3.5, 1.05, (134, 136, 138))
    k = a.kylki
    k.laatikko(-9.6, 9.6, 1.5, 1.86, VIHR)
    for s in (1, -1):  # vino vihreä kenttä molempien ohjaamojen takana
        k.monikulmio([(s * 1.6, 1.2), (s * 4.6, 1.2), (s * 5.8, 3.42), (s * 2.8, 3.42)], VIHR)
        k.laatikko(*sorted((s * 6.3, s * 7.15)), 1.12, 3.2, (210, 211, 208), .05)
        k.ikkuna(*sorted((s * 6.52, s * 6.93)), 2.3, 3.0, False, .06)
        k.monikulmio([(s * 7.35, 2.3), (s * 8.3, 2.3), (s * 7.75, 3.0), (s * 7.35, 3.1)], LASI, karheus=.08)
    for z in np.arange(1.3, 3.4, .16):
        k.vaaka(-5.8, 5.8, z, (90, 100, 92), .018, .45)
    for x in np.arange(-5.4, 5.5, 1.2):
        k.saleikko(x - .5, x + .5, 3.62, 3.95, True)
    k.lika(53, .07)
    for p in (a.keula, a.pera):
        p.laatikko(-1.8, 1.8, 1.5, 1.86, VIHR)
        tuulilasi(p, 2.1, 3.3, 1.28, 1.08)
        valot(p, 1.02, 1.32, .24, .13)
        p.laatikko(-.16, .16, 3.42, 3.54, (240, 240, 230), .05, karheus=.1)
        p.lika(54, .06)
    return a


def sr2(a, hieno):
    m, n = Malli(a), 6 if hieno else 3
    e = ((.9, .25), (1.2, .05), (1.8, 0), (2.1, .15), (3.35, 1.35), (3.7, 2.0), (4.05, 3.2))
    kori(m, -9.05, 9.05, [(.9, 1.46), (1.2, 1.5), (3.4, 1.48), (3.75, 1.28), (4.05, .85)], e, e, (.8, .4), (.8, .4), .14, n)
    for f in (-5.5, 5.5):
        m.teli(f, 2.8, 1.1, hieno)
    alusta(m, -3.2, 3.2, .4, .95, 1.3)
    kattolaatikot(m, [(-3.6, 3.6)], 4.02, .7, .18)
    for s in (-1, 1):
        m.puskurit(s * 9.0, s)
        virroitin(m, s * 5.4, s, 4.02, s < 0)
    return m


def kaiteet(m, f, s, z0, hieno):
    """Veturin päätyaskelman kaiteet."""
    if not hieno:
        return
    for r in (-1.4, -.7, .7, 1.4):
        m.lierio((f, r, z0), (f, r, z0 + 1.05), .025, "harmaa", 5, False)
    for r in (-1.4, .7):
        m.lierio((f, r, z0 + 1.05), (f, r + .7, z0 + 1.05), .025, "harmaa", 5, False)
    for r in (-1.4, 1.4):
        m.lierio((f, r, z0 + 1.05), (f - s * 1.1, r, z0 + 1.05), .025, "harmaa", 5, False)


def dr19_maalaus():
    a = Atlas(DR19_P)
    v = (26, 150, 66)
    pohjamaali(a, v, 5.4, 1.3, v, (88, 94, 98))
    k = a.kylki
    for x in np.arange(-8.2, 8.3, .82):
        k.viiva(x, 1.35, 3.6, (16, 96, 44), .03)
    for x0, x1 in ((2.2, 5.4), (-6.8, -4.2)):
        k.saleikko(x0, x1, 2.0, 3.3, True)
    k.laatikko(-3.1, .3, 1.3, 4.5, v)
    k.ikkuna(-2.7, -1.6, 3.0, 3.9, False, .06)
    k.ikkuna(-1.4, -.2, 3.0, 3.9, False, .06)
    k.vaaka(-9, 9, 1.3, (40, 44, 46), .05)
    k.lika(55, .06)
    for p in (a.keula, a.pera):
        for s in (1, -1):
            p.saleikko(*sorted((s * .25, s * 1.0)), 1.8, 3.1)
            p.laatikko(*sorted((s * .78, s * 1.02)), 1.45, 1.69, (245, 245, 238), .12, karheus=.05)
        for x0, x1 in ((-1.25, -.1), (.1, 1.25)):  # ohjaamon ikkunat huppujen yläpuolella
            p.ikkuna(x0, x1, 3.66, 4.14, False, .06)
    return a


def dr19(a, hieno):
    m, n = Malli(a), 3 if hieno else 1
    m.laatikko(-8.6, 8.6, -1.5, 1.5, .85, 1.3, "alusta")
    hup = [(1.3, 1.2), (3.35, 1.2), (3.6, 1.0)]
    kori(m, .2, 7.7, hup, kk=(.1, .1), kp=(.02, .02), n=n, kansi="vihrea")
    kori(m, -7.9, -3.0, hup, kk=(.02, .02), kp=(.1, .1), n=n, kansi="vihrea")
    kori(m, -3.1, .3, [(1.3, 1.5), (2.9, 1.5), (4.2, 1.38), (4.3, 1.25)], n=n, kansi="alusta")
    m.laatikko(-3.5, .7, -1.45, 1.45, 4.3, 4.4, "harmaa")
    m.laatikko(-2.6, -.6, -.7, .7, 4.4, 4.75, "harmaa", .08)
    kattolaatikot(m, [(2.2, 5.4), (-6.8, -4.4)], 3.58, .75, .18, "alusta")
    for f in (-5.0, 5.0):
        m.teli(f, 2.6, 1.0, hieno)
    alusta(m, -2.4, 2.4, .3, .86, 1.3)
    for s in (-1, 1):
        m.puskurit(s * 8.55, s)
        kaiteet(m, s * 8.5, s, 1.3, hieno)
    return m


def dv12_maalaus():
    a = Atlas(DV12_P)
    r = (176, 30, 38)
    pohjamaali(a, r, 5.4, 1.3, r, (60, 58, 56))
    k = a.kylki
    k.laatikko(-7, 7, 2.72, 3.0, KERMA)
    k.laatikko(-1.75, 1.55, 2.2, 5.4, KERMA)
    for x0, x1 in ((-1.5, -.75), (-.6, .4), (.55, 1.3)):
        k.ikkuna(x0, x1, 3.2, 3.92, False, .06)
    for x0, x1 in ((2.4, 3.6), (4.2, 5.4), (-3.6, -2.4), (-5.2, -4.0)):
        k.saleikko(x0, x1, 1.6, 2.5, True)
    k.lika(57, .12)
    for p in (a.keula, a.pera):
        p.laatikko(-1.8, 1.8, 3.35, 5.4, KERMA)
        for s in (1, -1):  # kermanvärinen V-kuvio
            p.monikulmio([(0, 1.75), (0, 2.1), (s * 1.3, 3.0), (s * 1.3, 2.65)], KERMA)
            p.laatikko(*sorted((s * .85, s * 1.1)), 1.5, 1.75, (245, 245, 238), .12, karheus=.05)
            p.laatikko(*sorted((s * .05, s * .3)), 3.0, 3.25, (245, 245, 238), .12, karheus=.05)
            p.ikkuna(*sorted((s * .1, s * 1.2)), 3.45, 3.98, False, .06)
        p.lika(58, .1)
    return a


def dv12(a, hieno):
    m, n = Malli(a), 4 if hieno else 2
    m.laatikko(-6.5, 6.5, -1.55, 1.55, 1.0, 1.3, "alusta")
    hup = [(1.3, 1.3), (2.9, 1.3), (3.25, 1.1), (3.38, .8)]
    kori(m, 1.5, 5.9, hup, ((1.3, 0), (2.9, .1), (3.38, .45)), kk=(.25, .3), kp=(.02, .02), n=n, kansi="punainen")
    kori(m, -5.9, -1.7, hup, pera=((1.3, 0), (2.9, .1), (3.38, .45)), kk=(.02, .02), kp=(.25, .3), n=n, kansi="punainen")
    kori(m, -1.75, 1.55, [(1.3, 1.55), (3.0, 1.55), (4.05, 1.4), (4.35, 1.1), (4.45, .7)],
         ((3.0, 0), (4.45, .35)), ((3.0, 0), (4.45, .35)), n=n, kansi="kerma")
    for f in (-3.6, 3.6):
        m.teli(f, 2.2, 1.0, hieno)
    alusta(m, -1.8, 1.8, .4, 1.0, 1.35)
    m.laatikko(2.6, 3.4, -.3, .3, 3.3, 3.62, "alusta")
    for s in (-1, 1):
        m.puskurit(s * 6.5, s)
        kaiteet(m, s * 6.45, s, 1.3, hieno)
    return m


# ------------------------------------------------------------------ vedettävät matkustajavaunut
EIL_P, GD_P = 26.4, 31.6


def eil_maalaus():
    a, h = Atlas(EIL_P), EIL_P / 2
    pohjamaali(a, VALK, 3.42, 1.05, (152, 152, 149))
    k = a.kylki
    k.laatikko(-14, 14, 1.3, 1.66, VIHR)
    for s in (1, -1):
        kuvakentta(k, s * 7.6, -s, 1.66, 3.4)
        k.laatikko(*sorted((s * (h - 1.75), s * (h - .75))), 1.0, 3.1, (70, 74, 74), .04)
        k.laatikko(*sorted((s * (h - 1.7), s * (h - .8))), 1.04, 3.06, VIHR, .04)
        k.ikkuna(*sorted((s * (h - 1.45), s * (h - 1.05))), 2.0, 2.8, True, .08)
    for f in np.arange(-4.5, 4.6) * 2.1:
        k.ikkuna(f - .66, f + .66, 2.0, 2.85, True, .14)
    k.lika(61, .09)
    for p in (a.keula, a.pera):
        valikko(p, 3.42)
    return a


def eil(a, hieno):
    m, h = Malli(a), EIL_P / 2 - .25
    kori(m, -h, h, profiili(1.6, 1.0, 3.4, 4.2), n=3 if hieno else 1)
    for s in (-1, 1):
        palje(m, s * h, s)
        m.teli(s * 9.5, 2.5, .92, hieno)
    alusta(m, -6.5, 6.5, .5, 1.0, 1.3)
    return m


def gd_maalaus():
    a, h = Atlas(GD_P), GD_P / 2
    pohjamaali(a, (214, 216, 214), 4.75, .8, (150, 150, 148))
    k = a.kylki
    for x in np.arange(-h + .8, h, 1.25):
        k.viiva(x, .85, 4.7, (150, 154, 152), .05)
    k.laatikko(-16, 16, .95, 1.35, VIHR)
    for x in np.arange(-h + 1.5, h - 1, 2.5):
        k.saleikko(x, x + .9, 2.45, 2.75)
        k.saleikko(x, x + .9, 4.2, 4.5)
    k.lika(63, .1)
    for p in (a.keula, a.pera):
        p.laatikko(-1.35, 1.35, 1.0, 4.4, (120, 124, 124), .05)
        for z in np.arange(1.2, 4.4, .25):
            p.vaaka(-1.35, 1.35, z, (80, 84, 84), .03)
        p.lika(64, .1)
    return a


def gd(a, hieno):
    m, h = Malli(a), GD_P / 2 - .45
    kori(m, -h, h, profiili(1.55, .8, 4.7, 5.1), n=2 if hieno else 1)
    for s in (-1, 1):
        m.teli(s * 11.0, 1.8, .84, hieno)
        m.puskurit(s * h, s)
    return m


# ------------------------------------------------------------------ tavaravaunut
PUU_P, SAILIO_P, KONTTI_P, KATE_P, HAKE_P = 20.2, 14.4, 19.74, 23.0, 14.0


def tukit(p, x0, x1, z0, z1, paadyt, siemen):
    """Puupino sivulta (vaakasuorat rungot) tai päästä (ympyrät)."""
    r = np.random.default_rng(siemen)
    p.laatikko(x0, x1, z0, z1, (70, 52, 38), karheus=.95)
    if paadyt:
        for i, z in enumerate(np.arange(z0 + .12, z1, .21)):
            for x in np.arange(x0 + .12 + .12 * (i % 2), x1, .24):
                s = r.uniform(.085, .118)
                c = np.array((206, 168, 116)) * r.uniform(.78, 1.08)
                p.laatikko(x - s, x + s, z - s, z + s, c, s, karheus=.9)
    else:
        for z in np.arange(z0 + .1, z1, .19):
            d = r.uniform(-.06, .06, 2)
            c = np.array(((136, 102, 72), (168, 140, 108), (112, 84, 62))[r.integers(3)]) * r.uniform(.85, 1.15)
            p.laatikko(x0 + abs(d[0]), x1 - abs(d[1]), z - .085, z + .075, c, .03, karheus=.95)


NIPUT = [(-9.35, -3.35), (-3.0, 3.0), (3.35, 9.35)]


def puu_maalaus():
    a = Atlas(PUU_P)
    pohjamaali(a, (90, 60, 48), 5.4, 1.0, (90, 60, 48), (90, 60, 48))
    for i, (x0, x1) in enumerate(NIPUT):
        tukit(a.kylki, x0, x1, 1.3, 4.1, False, 70 + i)
    for i, p in enumerate((a.keula, a.pera)):
        tukit(p, -1.4, 1.4, 1.3, 4.1, True, 80 + i)
    return a


def puuvaunu(a, hieno):
    m, h = Malli(a), PUU_P / 2 - .45
    for r in (-.95, .95):
        m.laatikko(-h, h, r - .14, r + .14, .92, 1.24, "ruoste")
    m.laatikko(-h, h, -.8, .8, 1.02, 1.16, "ruoste")
    rng = np.random.default_rng(5)
    for x0, x1 in NIPUT:
        kori(m, x0, x1, [(1.3, 1.33), (3.6, 1.33), (3.78, 1.2)], n=1, kk=(.02, .02), kp=(.02, .02), kansi="puu")
        rs = np.arange(-1.15, 1.2, .23 if hieno else .46)  # pyöreät rungot pinon päällä
        for r in rs:
            z = 3.78 + rng.uniform(0, .1)
            m.lierio((x0 + rng.uniform(0, .2), r, z), (x1 - rng.uniform(0, .2), r, z), .12 if hieno else .24,
                     "puu" if rng.uniform() < .6 else "kerma" if rng.uniform() < .25 else "pyora", 6 if hieno else 4)
        for f in (x0 + 1.1, x1 - 1.1):
            m.laatikko(f - .09, f + .09, -1.42, 1.42, 1.16, 1.3, "sininen")
            for s in (-1, 1):
                m.laatikko(f - .06, f + .06, *sorted((s * 1.36, s * 1.48)), 1.16, 4.15, "sininen")
    for s in (-1, 1):
        m.teli(s * 7.1, 1.8, .92, hieno)
        m.puskurit(s * h, s)
    return m


def sailio_maalaus():
    a = Atlas(SAILIO_P)
    pohjamaali(a, (52, 50, 50), 5.4, .2, (52, 50, 50))
    return a


def sailiovaunu(a, hieno):
    m, h, n = Malli(a), SAILIO_P / 2 - .4, 20 if hieno else 10
    for r in (-.9, .9):
        m.laatikko(-h, h, r - .13, r + .13, .95, 1.22, "ruoste")
    for s in (-1, 1):
        m.laatikko(*sorted((s * (h - 1.6), s * h)), -1.3, 1.3, 1.0, 1.2, "ruoste")
        m.teli(s * 4.6, 1.8, .92, hieno)
        m.puskurit(s * h, s)
    Z, R, L = 2.72, 1.45, 6.0
    m.lierio((-L, 0, Z), (L, 0, Z), R, "tumma", n, False, kylki=True)
    for s in (-1, 1):  # kuperat päädyt
        edellinen = [m.piste(s * L, R * math.cos(2 * math.pi * i / n), Z + R * math.sin(2 * math.pi * i / n)) for i in range(n)]
        uv = a.uv_vari("tumma")
        for sade, d in ((.92, .2), (.7, .36), (.35, .46), (.02, .5)):
            uusi = [m.piste(s * (L + d), R * sade * math.cos(2 * math.pi * i / n), Z + R * sade * math.sin(2 * math.pi * i / n))
                    for i in range(n)]
            for i in range(n):
                j = (i + 1) % n
                q = [edellinen[i], uusi[i], uusi[j], edellinen[j]]
                m.tahko(q if s > 0 else q[::-1], [uv] * 4, True)
            edellinen = uusi
    for f in (-3.6, 0, 3.6):
        m.lierio((f - .07, 0, Z), (f + .07, 0, Z), R + .03, "harmaa" if f else "keltainen", n, True)
    m.lierio((0, 0, 4.1), (0, 0, 4.42), .34, "harmaa", 10)
    if hieno:
        m.laatikko(-3.2, 3.2, -.35, .35, 4.2, 4.24, "harmaa")
        for r in (-.22, .22):
            m.lierio((.5 + r, 1.52, 1.2), (.5 + r, 1.0, 4.2), .025, "harmaa", 5, False)
            m.lierio((.5 + r, -1.0, 4.2), (.5 + r, -1.52, 1.2), .025, "harmaa", 5, False)
    return m


KONTIT = {"a": (((-9.25, -3.2), (62, 84, 106), "sininen"), ((-3.0, 9.2), (146, 86, 58), "oranssi")),
          "b": (((-9.25, 2.95), (106, 109, 108), "harmaa"), ((3.15, 9.2), (124, 54, 50), "punainen"))}


def kontti_maalaus(laji):
    def tee():
        a = Atlas(KONTTI_P)
        pohjamaali(a, HARM, 5.4, 1.2, HARM)
        for (x0, x1), v, _ in KONTIT[laji]:
            k = a.kylki
            k.laatikko(x0, x1, 1.2, 3.85, v, karheus=.6)
            tumma = tuple(c * .72 for c in v)
            for x in np.arange(x0 + .25, x1 - .1, .28):
                k.viiva(x, 1.36, 3.7, tumma, .1, .75)
            for z in (1.27, 3.78):
                k.vaaka(x0, x1, z, tumma, .12, .9)
        for p, (_, v, _) in zip((a.pera, a.keula), KONTIT[laji]):
            p.laatikko(-1.8, 1.8, 1.2, 3.85, v, karheus=.6)
            for x in (-.9, -.35, 0, .35, .9):
                p.viiva(x, 1.3, 3.75, (70, 70, 70) if x else (30, 30, 30), .05)
        a.kylki.lika(90, .08)
        return a
    return tee


def konttivaunu(laji):
    def tee(a, hieno):
        m, h = Malli(a), KONTTI_P / 2 - .45
        for r in (-.95, .95):
            m.laatikko(-h, h, r - .12, r + .12, .8, 1.16, "ruoste")
        for f in (-h + .2, -3.1, 3.1, h - .2):
            m.laatikko(f - .2, f + .2, -1.2, 1.2, .95, 1.14, "ruoste")
        for (x0, x1), _, v in KONTIT[laji]:
            kori(m, x0, x1, [(1.2, 1.22), (3.84, 1.22)], n=1, kk=(.02, .02), kp=(.02, .02), kansi=v)
        for s in (-1, 1):
            m.teli(s * 7.1, 1.8, .92, hieno)
            m.puskurit(s * h, s)
        return m
    return tee


def kate_maalaus():
    a, h = Atlas(KATE_P), KATE_P / 2
    v = (158, 156, 146)
    pohjamaali(a, v, 3.7, 1.15, (54, 51, 49), (80, 70, 64))
    k = a.kylki
    for x in np.arange(-h + .6, h, 1.35):
        k.viiva(x, 1.2, 3.68, (146, 146, 140), .07)
    for x in (-5.6, 0, 5.6):
        k.viiva(x, 1.18, 3.75, (60, 62, 60), .06, 1)
    k.laatikko(-h, h, 1.15, 1.42, TVIHR)
    k.lika(91, .22)
    for p in (a.keula, a.pera):
        for x in (-.9, 0, .9):
            p.viiva(x, 1.2, 3.9, (140, 140, 134), .07)
        p.lika(92, .2)
    return a


def katevaunu(a, hieno):
    m, h = Malli(a), KATE_P / 2 - .45
    kori(m, -h, h, profiili(1.5, 1.12, 3.65, 4.3), n=2 if hieno else 1, kansi="tumma")
    for s in (-1, 1):
        m.teli(s * 8.3, 1.8, .92, hieno)
        m.puskurit(s * h, s)
        m.laatikko(-h, h, *sorted((s * .9, s * 1.2)), .82, 1.14, "ruoste")
    return m


def hake_maalaus():
    a, h = Atlas(HAKE_P), HAKE_P / 2
    v = (112, 62, 48)
    pohjamaali(a, v, 5.4, .2, v, v)
    k = a.kylki
    for x in np.arange(-h + .5, h, .95):
        k.viiva(x, 1.2, 3.6, (78, 42, 34), .12, .9)
    k.vaaka(-h, h, 3.5, (84, 46, 36), .16, .9)
    k.lika(93, .2)
    for p in (a.keula, a.pera):
        for x in (-1, -.35, .35, 1):
            p.viiva(x, 1.2, 3.6, (78, 42, 34), .1, .9)
        p.lika(94, .2)
    return a


def hakevaunu(a, hieno):
    m, h = Malli(a), HAKE_P / 2 - .45
    kori(m, -h, h, [(1.15, 1.45), (3.6, 1.5)], n=1, kk=(.03, .03), kp=(.03, .03), kansi="tumma")
    # Kuorma on yksi pehmeä kasa. Pinta tehdään vain kerran: kaksi pintaa samassa kohdassa näkyisi shakkiruudukkona.
    x, y = np.linspace(-h + .1, h - .1, 25 if hieno else 7), np.linspace(-1.4, 1.4, 9 if hieno else 5)

    def pinta(f, r):
        reuna = min(1, (h - .1 - abs(f)) / 1.2) * (1 - (r / 1.4) ** 2)
        return 3.62 + reuna * (.3 + .06 * math.sin(1.3 * f + 1) + .03 * math.sin(3.1 * f + 2 * r))
    i = [[m.piste(f, r, pinta(f, r)) for r in y] for f in x]
    for j in range(len(x) - 1):
        for n in range(len(y) - 1):
            q = ((j, n), (j, n + 1), (j + 1, n + 1), (j + 1, n))  # normaali ylös
            m.tahko([i[c][d] for c, d in q], [a.uv_katto("oranssi", x[c], y[d]) for c, d in q], True)
    m.laatikko(-h + .2, h - .2, -1.0, 1.0, .85, 1.15, "ruoste")
    for s in (-1, 1):
        m.teli(s * 4.5, 1.8, .92, hieno)
        m.puskurit(s * h, s)
    return m


MALLIT = {
    "juna_sm3_paa": ("Juna Sm3 päätyvaunu", sm3_maalaus(True), sm3(True)),
    "juna_sm3_vali": ("Juna Sm3 välivaunu", sm3_maalaus(False), sm3(False)),
    "juna_sm5_paa": ("Juna Sm5 päätyvaunu", sm5_maalaus(True), sm5(True)),
    "juna_sm5_vali": ("Juna Sm5 välivaunu", sm5_maalaus(False), sm5(False)),
    "juna_sm7_paa": ("Juna Sm7 päätyvaunu", sm7_maalaus(True), sm7(True)),
    "juna_sm7_vali": ("Juna Sm7 välivaunu", sm7_maalaus(False), sm7(False)),
    "juna_sm4": ("Juna Sm4 vaunu", sm4_maalaus, sm4),
    "juna_sm2": ("Juna Sm2 vaunu", sm2_maalaus, sm2),
    "juna_dm12": ("Juna Dm12 kiskobussi", dm12_maalaus, dm12),
    "juna_sr1": ("Juna Sr1 veturi", sr1_maalaus, sr1),
    "juna_sr2": ("Juna Sr2 veturi", sr2_maalaus, sr2),
    "juna_dr19": ("Juna Dr19 veturi", dr19_maalaus, dr19),
    "juna_dv12": ("Juna Dv12 veturi", dv12_maalaus, dv12),
    "juna_eil": ("Juna Eil matkustajavaunu", eil_maalaus, eil),
    "juna_gd": ("Juna Gd autovaunu", gd_maalaus, gd),
    "juna_puu": ("Juna puutavaravaunu", puu_maalaus, puuvaunu),
    "juna_sailio": ("Juna säiliövaunu", sailio_maalaus, sailiovaunu),
    "juna_kontti_a": ("Juna konttivaunu A", kontti_maalaus("a"), konttivaunu("a")),
    "juna_kontti_b": ("Juna konttivaunu B", kontti_maalaus("b"), konttivaunu("b")),
    "juna_kate": ("Juna katettu tavaravaunu", kate_maalaus, katevaunu),
    "juna_hake": ("Juna avovaunu", hake_maalaus, hakevaunu),
}
