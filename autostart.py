"""Kiskoillan käynnistys simun mukana: lisää rivin simun exe.xml-tiedostoon tai poistaa sen.

Muut ohjelmat käyttävät samaa tiedostoa, joten sen muuhun sisältöön ei kosketa ja vanhasta jää varmuuskopio.
"""
import os
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

NIMI = "Kiskoilla"
POHJA = """<?xml version="1.0" encoding="utf-8"?>
<SimBase.Document Type="SimConnect" version="1,0">
    <Descr>Launch</Descr>
    <Filename>EXE.xml</Filename>
    <Disabled>False</Disabled>
    <Launch.ManualLoad>False</Launch.ManualLoad>
</SimBase.Document>
"""
OMA = re.compile(r"[ \t]*<Launch\.Addon>(?:(?!</Launch\.Addon>).)*?<Name>\s*" + NIMI + r"\s*</Name>.*?</Launch\.Addon>[ \t]*\r?\n?", re.S)


def kansiot():
    """Simun asetuskansiot: Steam ja Microsoft Store."""
    ehdokkaat = [Path(os.environ.get("APPDATA", "")) / "Microsoft Flight Simulator 2024",
                 *(Path(os.environ.get("LOCALAPPDATA", "")) / "Packages").glob("Microsoft.Limitless_*/LocalCache")]
    return [k for k in ehdokkaat if (k / "UserCfg.opt").is_file()]


def lue(tied):
    """(teksti, merkistö). Simun tiedosto voi olla utf-8 tai Windows-1252."""
    b = tied.read_bytes()
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16"), "utf-16"
    if b[:3] == b"\xef\xbb\xbf":
        return b.decode("utf-8-sig"), "utf-8-sig"
    m = re.match(rb"<\?xml[^>]*encoding=[\"']([\w-]+)", b)
    merkisto = m[1].decode() if m else "utf-8"
    return b.decode(merkisto), merkisto


def komento(python):
    """Valmiin paketin Python löytää ohjelman itse, koneelle asennettu tarvitsee polun."""
    ohjelma = Path(__file__).with_name("junat.py")
    return ("-m junat" if Path(python).parent.parent == ohjelma.parent.parent else f'"{ohjelma}"') + " --odota"


def muuta(teksti, paalla, python):
    """Palauttaa tiedoston uuden sisällön. Muut ohjelmat säilyvät merkilleen ennallaan."""
    ET.fromstring(re.sub(r"^\s*<\?xml.*?\?>", "", teksti, flags=re.S))  # rikkinäiseen tiedostoon ei kosketa
    teksti = OMA.sub("", teksti)
    if paalla:
        rivi = "\r\n" if "\r\n" in teksti else "\n"
        lisa = ["    <Launch.Addon>", f"        <Name>{NIMI}</Name>", "        <Disabled>False</Disabled>", "        <ManualLoad>False</ManualLoad>",
                f"        <Path>{escape(str(python))}</Path>", f"        <CommandLine>{escape(komento(python))}</CommandLine>",
                "        <NewConsole>True</NewConsole>", "    </Launch.Addon>", ""]
        alku, loppu = teksti.rsplit("</SimBase.Document>", 1)
        teksti = alku + ("" if alku.endswith("\n") else rivi) + rivi.join(lisa) + "</SimBase.Document>" + loppu
    ET.fromstring(re.sub(r"^\s*<\?xml.*?\?>", "", teksti, flags=re.S))
    return teksti


def aseta(tied, paalla, python):
    if tied.exists():
        teksti, merkisto = lue(tied)
        shutil.copyfile(tied, tied.with_name("exe.xml.kiskoilla.bak"))
    elif paalla:
        teksti, merkisto = POHJA, "utf-8"
    else:
        return
    uusi = muuta(teksti, paalla, python).encode(merkisto, "xmlcharrefreplace")
    vali = tied.with_name("exe.xml.kiskoilla.tmp")
    vali.write_bytes(uusi)
    os.replace(vali, tied)


def kaytossa(tied):
    return tied.exists() and bool(OMA.search(lue(tied)[0]))


def main():
    for virta in (sys.stdout, sys.stderr):
        virta.reconfigure(encoding="utf8", errors="replace")
    K = kansiot()
    if not K:
        sys.exit("Microsoft Flight Simulator 2024:n asetuksia ei löydy. / MSFS 2024 settings were not found.")
    try:
        nyt = any(kaytossa(k / "exe.xml") for k in K)
        if len(sys.argv) > 1:
            paalla = sys.argv[1] == "on"
        else:
            print(f"Automaattikäynnistys on nyt {'PÄÄLLÄ' if nyt else 'POIS'}. / Autostart is now {'ON' if nyt else 'OFF'}.")
            print("Otetaanko se pois käytöstä? / Turn it off?" if nyt else "Käynnistetäänkö junat aina simun mukana? / Start the trains with the simulator?")
            if input("K/Y = kyllä/yes, muu/other = peruuta/cancel: ").strip().lower() not in ("k", "y"):
                return
            paalla = not nyt
        for k in K:
            aseta(k / "exe.xml", paalla, Path(sys.executable))
    except ET.ParseError:
        sys.exit("Simun exe.xml on viallinen, joten siihen ei koskettu. / exe.xml is damaged, nothing was changed.")
    except (OSError, UnicodeError, LookupError, ValueError) as e:
        sys.exit(f"Muutos ei onnistunut / The change failed: {e}")
    print("Valmis: junat käynnistyvät simun mukana seuraavasta kerrasta alkaen. / Done: trains start with the simulator from the next launch."
          if paalla else "Valmis: automaattikäynnistys on pois. / Done: autostart is off.")


if __name__ == "__main__":
    main()
