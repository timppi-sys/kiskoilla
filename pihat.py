"""Ratapihojen raiteet osaksi simun maisemaa (paketti harraste-suomi-pihat).

Siirtää rakenna_radat.py:n tekemät pihamallit mallikirjastoon ja sijoittaa ne karttaan. Silloin niihin tulee lumi, ne näkyvät
myös ilman junat.py:tä ja kaikilla on yhteinen pintakuva. Pakettiin harraste-suomi-radat jäävät vain irralliset siltapalat.
Ajo simun ollessa kiinni: python pihat.py   (--laske: vain lähteet)
"""
import json
import re
import shutil
import sys
import uuid

import maasto
from ratapiha import KANSIO, RADAT, simu_auki

PAKETTI = "harraste-suomi-pihat"
JUURI = KANSIO / "mallit" / "pihat"
KIRJASTO = JUURI / "PackageSources" / "modelLib"
VANHA = KANSIO / "mallit" / "radat"
OBJEKTIT = VANHA / "PackageSources" / "SimObjects" / "GroundVehicles"
PINNAT = KANSIO / "mallit" / "valtarata" / "PackageSources" / "modelLib" / "texture"
NS = uuid.UUID("0c6f3a52-7f0b-4d0e-8a5e-2f1f4f7c9d31")


def guid(nimi):
    return "{" + str(uuid.uuid5(NS, nimi)) + "}"


def siirra():
    """SimObject-mallit mallikirjastoon. Jo siirretyt jäävät, ellei rakenna_radat.py ole tehnyt uusia."""
    uudet = [d for d in sorted(OBJEKTIT.iterdir()) if d.is_dir() and d.name.startswith("rata_")]
    if not uudet:
        return
    if KIRJASTO.exists():
        shutil.rmtree(KIRJASTO)
    (KIRJASTO / "texture").mkdir(parents=True)
    for p in ("albedo", "comp"):
        shutil.copy(PINNAT / f"suomi_rata_{p}.png", KIRJASTO / "texture" / f"suomi_piha_{p}.png")
    for d in uudet:
        g = json.loads((d / "model" / f"{d.name}_LOD0.gltf").read_text(encoding="utf8"))
        for im in g["images"]:
            im["name"] = "suomi_piha_" + im["uri"].rsplit("_", 1)[1].split(".")[0]
            im["uri"] = im["name"] + ".png"
        for m in g["materials"]:
            m["name"] = "suomi_piha"
        assert len(g["buffers"]) == 1
        g["buffers"][0]["uri"] = f"{d.name}.bin"
        shutil.copy(d / "model" / f"{d.name}_LOD0.bin", KIRJASTO / f"{d.name}.bin")
        (KIRJASTO / f"{d.name}.gltf").write_text(json.dumps(g), encoding="utf8")
        maasto.kirjoita(KIRJASTO / f"{d.name}.xml",
                        f'<?xml version="1.0" encoding="utf-8"?>\n<ModelInfo version="1.1" guid="{guid(d.name)}" name="{d.name}">\n'
                        f'  <LODS>\n    <LOD minSize="0" ModelFile="{d.name}.gltf"/>\n  </LODS>\n</ModelInfo>\n')
    maar = VANHA / "PackageDefinitions" / "harraste-suomi-radat.xml"
    t = re.sub(r'        <AssetGroup Name="rata_[^"]*">.*?</AssetGroup>\r?\n', "", maar.read_text(encoding="utf8"), flags=re.S)
    maar.write_text(t, encoding="utf8")
    for d in uudet:
        shutil.rmtree(d)


def lahteet(palat):
    siirra()
    rivit = []
    for p in palat:
        nimi = p["malli"].lower().replace(" ", "_")  # "Rata lahti 003" -> "rata_lahti_003"
        if not (KIRJASTO / f"{nimi}.gltf").exists():
            raise FileNotFoundError(f"Pihan malli puuttuu: {nimi}")
        rivit.append(f'  <SceneryObject lat="{p["lat"]:.8f}" lon="{p["lon"]:.8f}" alt="{p["alt"]:.3f}" pitch="0.0" bank="0.0" heading="0.0" '
                     f'imageComplexity="VERY_SPARSE" altitudeIsAgl="FALSE" snapToGround="FALSE" snapToNormal="FALSE">'
                     f'<LibraryObject name="{guid(nimi)}" scale="1.0"/></SceneryObject>')
    maasto.tee_lahteet({"pihat": rivit}, JUURI, PAKETTI)
    maar = JUURI / "PackageDefinitions" / f"{PAKETTI}.xml"
    t = maar.read_text(encoding="utf8").replace("Suomen radat: maanmuokkaus", "Suomen ratapihat").replace('"rata-maa"', '"piha-paikat"')
    t = t.replace("scenery\\rata\\", "scenery\\pihat\\")  # sama polku kuin valtaradalla syrjäyttäisi toisen modelLib.BGL:n
    kirjasto = ("        <AssetGroup Name=\"piha-kirjasto\">\n            <Type>ModelLib</Type>\n            <Flags>\n"
                "                <FSXCompatibility>false</FSXCompatibility>\n            </Flags>\n"
                "            <AssetDir>PackageSources\\modelLib\\</AssetDir>\n            <OutputDir>scenery\\pihat\\</OutputDir>\n        </AssetGroup>\n")
    maar.write_text(t.replace("    </AssetGroups>", kirjasto + "    </AssetGroups>"), encoding="utf8")
    return rivit


def asenna(sisalto):
    """Kääntää ja asentaa pihat ja siltapalat. Vasta sen jälkeen junat.py lakkaa luomasta pihoja itse."""
    n = len(lahteet(sisalto["palat"]))
    print(f"Ratapihojen malleja {n}")
    for juuri, paketti in ((JUURI, PAKETTI), (VANHA, "harraste-suomi-radat")):
        if not maasto.asenna(juuri, paketti):
            sys.exit(f"{paketti}: asennus ei onnistunut.")
    sisalto["maisemassa"] = True
    RADAT.write_text(json.dumps(sisalto), encoding="utf8")


def main():
    sys.stdout.reconfigure(encoding="utf8", errors="replace", line_buffering=True)
    sisalto = json.loads(RADAT.read_text(encoding="utf8"))
    if "--laske" in sys.argv:
        print(f"Lähteet valmiina: {len(lahteet(sisalto['palat']))} mallia")
    elif simu_auki():
        sys.exit("Sulje ensin simu.")
    else:
        asenna(sisalto)
        print("Valmis.")


if __name__ == "__main__":
    main()
