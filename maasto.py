"""Maanmuokkaus radan kohdalla: leikkaukset ja penkereet simun maastoon omana pakettina (harraste-suomi-maa).

Maa nostetaan tai lasketaan radan korkeuslinjalle kaltevilla kaistaleilla (SDK:n <Rectangle>). Siltojen kohdalla maa
jätetään ennalleen. Koekentällä (maakoe.py) todettu 19.12.2026: simu ohittaa kaistaleen, jolla ei ole pintamateriaalia
(surface), ja korkeus on merenpinnasta, vaikka SDK:n ohje sanoo ellipsoidi.
"""
import html
import json
import math
import re
import shutil
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path

KANSIO = Path(__file__).parent
PAKETTI = "harraste-suomi-maa"
LEVEYS = 5.4        # m: tasainen kaistale yhden raiteen alla
LUISKA = 14.0       # m: penkereen tai leikkauksen reuna
MAA = -.35          # m: muokattu maa tasoitetusta radan alustasta. Kivikkoinen maa piirtyy noin .4 m korkeutta ylemmäs; sepelin pinta on .28 m alustan yläpuolella
SILTALUISKA = 1.5   # m: luiska sillan vieressä, jottei penger valu alikulkuun
YLITYSLUISKA = 4.0  # m: luiska radan ylittävän sillan alla
SILLAN_VIERI = LUISKA + 2
PISIN = 120.0
TOIMII = True
PINTA = "{47D48287-3ADE-4FC5-8BEC-B6B36901E612}"  # SDK:n esimerkin materiaali; ei näy maassa


# ------------------------------------------------------------------ geoidi
def geoidi(lat, lon):
    """EGM2008-geoidin korkeus ellipsoidista (m). Vastaus säilyy levyllä, koska palvelin vastaa välillä virheellä."""
    tied = KANSIO / "data" / "geoidi.json"
    muisti = json.loads(tied.read_text(encoding="utf8")) if tied.exists() else {}
    avain = f"{lat:.4f} {lon:.4f}"
    for yritys in range(6):
        if avain in muisti:
            break
        try:
            muisti[avain] = _hae_geoidi(lat, lon)
            tied.write_text(json.dumps(muisti), encoding="utf8")
        except OSError:
            if yritys == 5:
                raise
            time.sleep(2 + 3 * yritys)
    return muisti[avain]


def _hae_geoidi(lat, lon):
    """GeographicLibin laskuri."""
    u = f"https://geographiclib.sourceforge.io/cgi-bin/GeoidEval?input={lat:.4f}+{lon:.4f}"
    with urllib.request.urlopen(u, timeout=30) as r:
        t = html.unescape(re.sub(r"<[^>]+>", " ", r.read().decode("utf8", "replace")))
    m = re.search(r"EGM2008\s*=\s*(-?\d+\.\d+)", t)
    if not m or not 5 < float(m[1]) < 40:
        raise OSError("Geoidin korkeutta ei saatu")
    return float(m[1])


# ------------------------------------------------------------------ kaistaleet
def osiin(p, raja_xy=.25, raja_h=.06):
    """Jakaa [(s, x, y, h, ...)] suoriin ja tasakalteviin paloihin: [(alku, loppu)]."""
    ulos, a = [], 0
    while a < len(p) - 1:
        b = a + 1
        while b + 1 < len(p) and p[b + 1][0] - p[a][0] <= PISIN:
            A, B = p[a], p[b + 1]
            L = math.hypot(B[1] - A[1], B[2] - A[2]) or 1
            if any(abs((q[1] - A[1]) * (B[2] - A[2]) - (q[2] - A[2]) * (B[1] - A[1])) / L > raja_xy
                   or abs(q[3] - A[3] - (B[3] - A[3]) * (q[0] - A[0]) / (B[0] - A[0])) > raja_h for q in p[a + 1:b + 1]):
                break
            b += 1
        ulos.append((p[a], p[b]))
        a = b
    return ulos


PUUTON = 8.0  # m: puut poistetaan näin leveältä raiteen molemmin puolin
PUUT = ('<Attribute name="VegetationScale" guid="{6A043F59-E6F2-4117-A2E4-D510E7317C29}" type="UINT32" value="0"/>'
        '<Attribute name="VegetationDensity" guid="{41EFF715-C392-4B31-A457-50A504353A90}" type="UINT32" value="0"/>')


def puuttomat(piha, pisin=400.0):
    """Alueet, joilta simun istuttamat puut poistetaan radan päältä. Maan korkeuteen ne eivät vaikuta."""
    rivit = []
    for avain, r in piha.raiteet.items():
        peitetyt = piha.peitetyt(avain)
        jaksot = [[]]
        for p in r:
            if any(a < p[0] < b for a, b in peitetyt):
                jaksot.append([])
            else:
                jaksot[-1].append(p)
        for l in jaksot:
            i = 0
            while i < len(l) - 1:
                j = i + 1
                while j + 1 < len(l) and l[j + 1][0] - l[i][0] <= pisin:
                    j += 1
                q = [l[i]]
                for k in range(i + 1, j):  # suoralla riittää päätepisteet
                    if abs((l[k][4] - q[-1][4] + math.pi) % (2 * math.pi) - math.pi) > .02 or l[k][0] - q[-1][0] > 200:
                        q.append(l[k])
                q.append(l[j])
                reuna = [[(x + s * PUUTON * math.cos(h), y - s * PUUTON * math.sin(h)) for _, x, y, _, h in q] for s in (-1, 1)]
                k = "".join(f'<Vertex lat="{piha.q[0] + y / piha.ky:.7f}" lon="{piha.q[1] + x / piha.kx:.7f}"/>' for x, y in reuna[0] + reuna[1][::-1])
                tunnus = str(uuid.uuid5(uuid.NAMESPACE_URL, f"puut {avain} {l[i][0]:.1f}")).upper()
                rivit.append(f'  <Polygon><Attribute name="UniqueGUID" guid="{{359C73E8-06BE-4FB2-ABCB-EC942F7761D0}}" type="GUID" value="{{{tunnus}}}"/>{PUUT}{k}</Polygon>')
                i = j
    return rivit


def kaistaleet(piha):
    """Yhden alueen kaistaleet ja tarkistuspisteet."""
    rivit, tarkistus = [], []

    def kaistale(a, b, luiska, jarj):
        sijainnit = []
        for q in (a, b):
            la, lo = piha.q[0] + q[2] / piha.ky, piha.q[1] + q[1] / piha.kx
            sijainnit.append((la, lo, q[3] + MAA))
        (a1, o1, h1), (a2, o2, h2) = sijainnit
        rivit.append(f'  <Rectangle width="{LEVEYS}" falloff="{luiska}" latitude="{a1:.8f}" longitude="{o1:.8f}" altitude="{h1:.3f}" '
                     f'latitude2="{a2:.8f}" longitude2="{o2:.8f}" altitude2="{h2:.3f}" priority="{jarj}" surface="{PINTA}" precision="TRUE"/>')

    for avain, r in piha.raiteet.items():
        sillat, peitetyt = piha.sillat(avain), piha.peitetyt(avain)
        ylitykset = [(x, y) for t, x, y in piha.verkko.rakenteet(avain) if t == "ylikulku"]
        s0, s1 = r[0][0], r[-1][0]
        rajat = {s0, s1, *(v[0] for v in r)}
        for a, b in sillat:
            rajat |= {a, b, a - SILLAN_VIERI, b + SILLAN_VIERI}
        for a, b in peitetyt:
            rajat |= {a, b}
        for a, b in ylitykset:
            rajat |= {a - 10, b + 10}
        ss = sorted(s for s in rajat if s0 <= s <= s1)
        ss = [s for i, s in enumerate(ss) if i == 0 or s - ss[i - 1] > .01]
        jaksot = []  # (luiska, [pisteet])
        for a, b in zip(ss, ss[1:]):
            m = (a + b) / 2
            if any(x <= m <= y for x, y in sillat + peitetyt):
                jaksot.append((None, []))
                continue
            luiska = LUISKA
            if any(x - 10 <= m <= y + 10 for x, y in ylitykset):
                luiska = YLITYSLUISKA
            if any(x - SILLAN_VIERI <= m <= y + SILLAN_VIERI for x, y in sillat):
                luiska = SILTALUISKA
            pa, pb = (a, *piha.kohta(avain, a)), (b, *piha.kohta(avain, b))
            if jaksot and jaksot[-1][0] == luiska:
                jaksot[-1][1].append(pb)
            else:
                jaksot.append((luiska, [pa, pb]))
        for luiska, p in jaksot:
            if luiska is None:
                continue
            for a, b in osiin(p):
                kaistale(a, b, luiska, 0)   # leveä luiska kaikkien raiteiden ympärille
                if not getattr(piha, "harva", False) or piha.vieressa(avain, a[0], b[0]):
                    kaistale(a, b, .5, 1)   # tasainen kaistale viereisen raiteen luiskan päälle
                if luiska == LUISKA and b[0] - a[0] > 15:
                    q = [(u + v) / 2 for u, v in zip(a[:4], b[:4])]
                    tarkistus.append([piha.q[0] + q[2] / piha.ky, piha.q[1] + q[1] / piha.kx, q[3] + MAA])
    return rajaa_rakennukset(rivit), tarkistus


# ------------------------------------------------------------------ rakennukset radan päällä
RAKENNUKSET = KANSIO / "data" / "rakennukset.json"  # hallit ja asemat, joiden läpi raiteet kulkevat
RAKENNUSVARA = 1.0   # m: muokattu maa päättyy näin kauas seinästä
KAISTALE = re.compile(r'(<Rectangle width=")([\d.]+)(" falloff=")([\d.]+)(" latitude=")([\d.]+)(" longitude=")([\d.]+)(" altitude=")(-?[\d.]+)'
                      r'(" latitude2=")([\d.]+)(" longitude2=")([\d.]+)(" altitude2=")(-?[\d.]+)')


def seinaan(p, k):
    """Etäisyys (m) monikulmion reunaan; negatiivinen sisällä. p ja k ovat (x, y)."""
    d, sisalla = 1e9, False
    for (ax, ay), (bx, by) in zip(k, k[1:] + k[:1]):
        dx, dy = bx - ax, by - ay
        L = dx * dx + dy * dy
        u = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L)) if L else 0.0
        d = min(d, math.hypot(ax + u * dx - p[0], ay + u * dy - p[1]))
        if (ay > p[1]) != (by > p[1]) and p[0] < dx * (p[1] - ay) / dy + ax:
            sisalla = not sisalla
    return -d if sisalla else d


def rajaa_rakennukset(rivit, alueet=None):
    """Poistaa kaistaleet rakennusten kohdalta ja kaventaa luiskat niiden vierellä.

    Fotogrammetriassa rakennus on osa maastoa, joten sen alle ulottuva maanmuokkaus leikkaisi katon auki.
    """
    if alueet is None:
        alueet = [k for _, k in json.loads(RAKENNUKSET.read_text(encoding="utf8"))["alueet"]] if RAKENNUKSET.exists() else []
    if not alueet:
        return rivit
    la0, lo0 = alueet[0][0]
    ky, kx = 111412.0, 111412.0 * math.cos(math.radians(la0))
    kuviot = []
    for k in alueet:
        p = [((lo - lo0) * kx, (la - la0) * ky) for la, lo in k]
        kuviot.append((min(x for x, _ in p) - 40, max(x for x, _ in p) + 40, min(y for _, y in p) - 40, max(y for _, y in p) + 40, p))
    ulos = []
    for rivi in rivit:
        m = KAISTALE.search(rivi)
        if not m:
            ulos.append(rivi)
            continue
        leveys, luiska = float(m[2]), float(m[4])
        a, b = [((float(m[i + 2]) - lo0) * kx, (float(m[i]) - la0) * ky) for i in (6, 12)]
        lahella = [p for x0, x1, y0, y1, p in kuviot
                   if max(a[0], b[0]) > x0 and min(a[0], b[0]) < x1 and max(a[1], b[1]) > y0 and min(a[1], b[1]) < y1]
        if not lahella:
            ulos.append(rivi)
            continue
        n = max(1, math.ceil(math.dist(a, b) / 4))
        luokat = []
        for i in range(n):
            d = min(seinaan((a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u), p) for p in lahella for u in (i / n, (i + 1) / n))
            tila = d - leveys / 2 - RAKENNUSVARA
            luokat.append(None if tila < .5 else max(x for x in (.5, 1.5, 4.0, 8.0, luiska) if x <= min(tila, luiska)))
        i = 0
        while i < n:
            j = i
            while j < n and luokat[j] == luokat[i]:
                j += 1
            if luokat[i] is not None:
                arvo = lambda k, u: float(m[k]) + (float(m[k + 6]) - float(m[k])) * u
                p, q = i / n, j / n
                uusi = (f"{m[1]}{m[2]}{m[3]}{luokat[i]}{m[5]}{arvo(6, p):.8f}{m[7]}{arvo(8, p):.8f}{m[9]}{arvo(10, p):.3f}"
                        f"{m[11]}{arvo(6, q):.8f}{m[13]}{arvo(8, q):.8f}{m[15]}{arvo(10, q):.3f}")
                ulos.append(rivi if (i, j) == (0, n) and luokat[i] == luiska else rivi[:m.start()] + uusi + rivi[m.end():])
            i = j
    return ulos


# ------------------------------------------------------------------ paketti
def kirjoita(polku, t):
    polku.parent.mkdir(parents=True, exist_ok=True)
    polku.write_text(t, encoding="utf8")


def tee_lahteet(alueet, juuri=KANSIO / "mallit" / "maa", paketti=PAKETTI):
    """alueet: {tunnus: [rivit]}. Kirjoittaa pakettilähteet."""
    scene = juuri / "PackageSources" / "scene"
    if scene.exists():
        shutil.rmtree(scene)
    for tunnus, rivit in alueet.items():
        kirjoita(scene / f"maa_{tunnus}.xml", '<?xml version="1.0" encoding="utf-8"?>\n<FSData version="9.0">\n' + "\n".join(rivit) + "\n</FSData>\n")
    ryhma = ("        <AssetGroup Name=\"{0}\">\n            <Type>{1}</Type>\n            <Flags>\n"
             "                <FSXCompatibility>false</FSXCompatibility>\n            </Flags>\n"
             "            <AssetDir>{2}</AssetDir>\n            <OutputDir>{3}</OutputDir>\n        </AssetGroup>\n")
    kirjoita(juuri / "PackageDefinitions" / f"{paketti}.xml",
             '<?xml version="1.0" encoding="utf-8"?>\n<AssetPackage Version="0.1.0">\n'
             "    <PackageOrderHint>CUSTOM_LOCAL_SCENERY</PackageOrderHint>\n    <ItemSettings>\n"
             "        <ContentType>SCENERY</ContentType>\n        <Title>Suomen radat: maanmuokkaus</Title>\n"
             "        <Manufacturer></Manufacturer>\n        <Creator>Harrasteprojekti</Creator>\n    </ItemSettings>\n"
             "    <Flags>\n        <VisibleInStore>false</VisibleInStore>\n        <CanBeReferenced>false</CanBeReferenced>\n    </Flags>\n"
             "    <AssetGroups>\n"
             + ryhma.format("ContentInfo", "ContentInfo", f"PackageDefinitions\\{paketti}\\ContentInfo\\", f"ContentInfo\\{paketti}\\")
             + ryhma.format("rata-maa", "BGL", "PackageSources\\scene\\", "scenery\\rata\\")
             + "    </AssetGroups>\n</AssetPackage>\n")
    kirjoita(juuri / "junat-project.xml",
             f'<?xml version="1.0" encoding="utf-8"?>\n<Project Version="2" Name="{paketti}" FolderName="Packages" MetadataFolderName="PackagesMetadata">\n'
             "    <OutputDirectory>.</OutputDirectory>\n    <TemporaryOutputDirectory>_PackageInt</TemporaryOutputDirectory>\n"
             f"    <Packages>\n        <Package>PackageDefinitions\\{paketti}.xml</Package>\n    </Packages>\n</Project>\n")
    info = juuri / "PackageDefinitions" / paketti / "ContentInfo"
    info.mkdir(parents=True, exist_ok=True)
    shutil.copy(KANSIO / "mallit" / "PackageDefinitions" / "harraste-suomi-junat" / "ContentInfo" / "Thumbnail.jpg", info)
    return juuri


def asenna(juuri, paketti=PAKETTI):
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(KANSIO / "mallit" / "asenna.ps1"),
                           "-nimi", paketti, "-juuri", str(juuri)]).returncode == 0
