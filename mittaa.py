"""Mittaa simulaattorin maanpinnan radan varrelta ja piirtää korkeusprofiilin.

Käyttö: python mittaa.py [osuus ...]      (oletus: maaria kupittaa)
"""
import argparse
import json
import math
import random
import statistics
import sys
import time
from pathlib import Path

import raportti
from mittaus import Keskeytys, Mittaaja
from rata import OSUUDET, etaisyys, rakenna
from simconnect import Sim, SimVirhe
from tasoitus import rakenteella, tasoita, tunnusluvut

TULOKSET = Path(__file__).parent / "tulokset"
TAPA = "uusi objekti"  # muulla tavalla mitatut vanhat tulokset hylätään
SALLITTU_ERO = 0.3     # m: tarkistusmittauksen mediaaniero


def yhdista():
    ilmoitettu = False
    while True:
        try:
            return Sim()
        except ConnectionError:
            if not ilmoitettu:
                print("Simulaattori ei ole käynnissä. Odotan... (Ctrl+C lopettaa)")
                ilmoitettu = True
            time.sleep(3)


def tallenna(polku, tulos):
    vali = polku.with_suffix(".tmp")
    vali.write_text(json.dumps(tulos, ensure_ascii=False, indent=1), encoding="utf8")
    vali.replace(polku)


def lataa(osuus, vali, alusta):
    polku = TULOKSET / f"{osuus['avain']}_{vali:g}m.json"
    n = len(osuus["pisteet"])
    if polku.exists() and not alusta:
        t = json.loads(polku.read_text(encoding="utf8"))
        if t.get("tapa") == TAPA and len(t["maa"]) == n and abs(t["pituus"] - osuus["pituus"]) < 1:
            return polku, t
        print(f"{osuus['nimi']}: vanha mittaus ei kelpaa, aloitetaan alusta")
    return polku, {"tapa": TAPA, "luotettava": None, "pituus": osuus["pituus"], "maa": [None] * n, "etaisyys": [None] * n}


def edistyminen(valmis, kaikki):
    print(f"\r  {valmis}/{kaikki} pistettä", end="", flush=True)


def vertaa(nimi, parit):
    erot = [abs(a - b) for a, b in parit]
    if not erot:
        print(f"  {nimi}: ei vertailupisteitä")
        return None
    print(f"  {nimi}: {len(erot)} pistettä, ero mediaani {statistics.median(erot):.2f} m, suurin {max(erot):.2f} m")
    return statistics.median(erot)


def mittaa_simusta(osuudet, arg):
    sim = yhdista()
    m = Mittaaja(sim)
    try:
        lat, lon, alt, maa = m.paikanna()
        print(f"Koneen paikka {lat:.4f}, {lon:.4f}. Maanpinta koneen alla {maa:.1f} m")
        kohteita = {}
        for o in osuudet:
            polku, t = lataa(o, arg.vali, arg.alusta)
            o["polku"], o["tulos"] = polku, t
            d = [etaisyys((lat, lon), (p["lat"], p["lon"])) for p in o["pisteet"]]
            kohteita[o["avain"]] = [i for i in range(len(d)) if t["maa"][i] is None and d[i] <= arg.sade * 1000]
            puuttuu = sum(v is None for v in t["maa"])
            print(f"{o['nimi']}: {puuttuu} mittaamatta, {len(kohteita[o['avain']])} niistä alle "
                  f"{arg.sade:g} km päässä (lähin {min(d)/1000:.1f} km)")
        if not any(kohteita.values()):
            print("Ei mitattavaa näin lähellä. Siirrä kone lähemmäs rataa, esimerkiksi EFTU:hun.")
            return
        eka = next(o["pisteet"][v[0]] for o in osuudet if (v := kohteita[o["avain"]]))
        malli, obj = m.valitse_malli(arg.malli, eka["lat"], eka["lon"], maa + 30)
        m.poista(obj)
        for o in osuudet:
            idx = kohteita[o["avain"]]
            if not idx:
                continue
            print(o["nimi"])
            t = o["tulos"]
            pist = [o["pisteet"][i] for i in idx]
            tulos = {}
            try:
                hylatyt = m.mittaa(malli, pist, tulos, arg.objektit, edistyminen=edistyminen)
            finally:  # myös keskeytyksessä talteen
                for j, (korkeus, d) in tulos.items():
                    t["maa"][idx[j]], t["etaisyys"][idx[j]] = round(korkeus, 3), round(d)
                tallenna(o["polku"], t)
            print()
            if any(hylatyt.values()):
                print(f"  Hylätty: {hylatyt}")
            if not tulos:
                continue
            # Luotettavuus: samat kohdat eri järjestyksessä, objekti luodaan suoraan maahan
            otos = random.sample(sorted(tulos), min(40, len(tulos)))
            uud = {}
            m.mittaa(malli, [pist[j] for j in otos], uud, arg.objektit, maassa=True)
            ero = vertaa("Tarkistus", [(tulos[otos[k]][0], v[0]) for k, v in uud.items()])
            hyva = ero is not None and len(uud) >= len(otos) / 2 and ero <= SALLITTU_ERO
            t["luotettava"] = hyva and t["luotettava"] is not False
            tallenna(o["polku"], t)
            if not hyva:
                print("  VAROITUS: tarkistus ei täsmää. Tuloksiin ei voi luottaa.")
    finally:
        time.sleep(0.2)
        sim.sulje()


def demo(osuudet, arg):
    """Keksitty maasto raportin ja tasoituksen kokeiluun ilman simulaattoria."""
    r = random.Random(1)
    for o in osuudet:
        maa = []
        for p in o["pisteet"]:
            s = p["s"]
            v = 20 + 8 * math.sin(s / 1500) + r.gauss(0, .25)
            k = rakenteella(s, o["rakenteet"])
            if k:
                v += 12 if k["tyyppi"] == "tunneli" else -6
            maa.append(round(v, 3) if r.random() > .02 else None)
        o["polku"], o["tulos"] = None, {"maa": maa, "etaisyys": [None] * len(maa)}


def raportoi(osuudet, arg):
    kuvat = []
    for o in osuudet:
        t = o.get("tulos")
        if t is None:
            polku, t = lataa(o, arg.vali, False)
        s = [p["s"] for p in o["pisteet"]]
        try:
            kisko = tasoita(s, t["maa"], o["rakenteet"], arg.aallonpituus)
            luvut = tunnusluvut(s, t["maa"], kisko, o["rakenteet"])
        except ValueError as e:
            print(f"{o['nimi']}: {e}")
            continue
        print(f"{o['nimi']}: mitattu {luvut['mitattu']}/{luvut['pisteita']}, ero mediaani {luvut['ero_mediaani']:.2f} m, "
              f"95 % alle {luvut['ero_p95']:.2f} m, jyrkin {luvut['kaltevuus_max']:.1f} promillea")
        kuvat.append({"nimi": o["nimi"], "s": s, "maa": t["maa"], "kisko": [round(v, 3) for v in kisko],
                      "etaisyys": t["etaisyys"], "epaluotettava": not arg.demo and not t["luotettava"],
                      "rakenteet": o["rakenteet"], "luvut": luvut})
        profiili = TULOKSET / f"{o['avain']}_profiili.json"
        if not arg.demo and not t["luotettava"]:
            profiili.unlink(missing_ok=True)
        elif not arg.demo:
            profiili.write_text(json.dumps(
                {"raide": OSUUDET[o["avain"]][1], "pisteet": [
                    {**p, "korkeus": round(k, 3)} for p, k in zip(o["pisteet"], kisko)]}), encoding="utf8")
    if kuvat:
        tied = TULOKSET / ("demo.html" if arg.demo else "profiili.html")
        raportti.kirjoita(tied, kuvat, time.strftime("%d.%m.%Y %H:%M"), arg.demo)
        print(f"Raportti: {tied}")


def main():
    for virta in (sys.stdout, sys.stderr):
        virta.reconfigure(encoding="utf8", errors="replace")
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("osuus", nargs="*", help=", ".join(OSUUDET))
    a.add_argument("--vali", type=float, default=20, help="pisteväli metreinä (20)")
    a.add_argument("--sade", type=float, default=8, help="mittaa enintään näin kaukaa koneesta, km (8)")
    a.add_argument("--objektit", type=int, default=8, help="apuobjekteja yhtä aikaa (8)")
    a.add_argument("--malli", help="ajoneuvomallin tarkka nimi, jos automaattinen valinta ei toimi")
    a.add_argument("--aallonpituus", type=float, default=400, help="tasoituksen voimakkuus metreinä (400)")
    a.add_argument("--alusta", action="store_true", help="unohda aiemmat mittaukset")
    a.add_argument("--raportti", action="store_true", help="vain raportti aiemmista mittauksista")
    a.add_argument("--demo", action="store_true", help="keksitty maasto ilman simulaattoria")
    arg = a.parse_args()
    nimet = arg.osuus or ["maaria", "kupittaa"]
    for n in nimet:
        if n not in OSUUDET:
            a.error(f"tuntematon osuus {n}; vaihtoehdot: {', '.join(OSUUDET)}")
    TULOKSET.mkdir(exist_ok=True)
    osuudet = [rakenna(n, arg.vali) for n in nimet]
    for o in osuudet:
        print(f"{o['nimi']}: {o['pituus']/1000:.2f} km, {len(o['pisteet'])} pistettä, rakenteita {len(o['rakenteet'])}")
    try:
        if arg.demo:
            demo(osuudet, arg)
        elif not arg.raportti:
            mittaa_simusta(osuudet, arg)
        raportoi(osuudet, arg)
    except KeyboardInterrupt:
        print("\nKeskeytetty")
    except (Keskeytys, SimVirhe) as e:
        sys.exit(f"Virhe: {e}")


if __name__ == "__main__":
    main()
