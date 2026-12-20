"""Asentaa kaikki Kiskoilla-paketit kerralla: junat, ratapihat ja koko maan radan. Simun pitää olla kiinni.

--rata asentaa myös koko maan radan mallit, vaikka uutta laskentaa ei ole."""
import shutil
import subprocess
import sys

import kaukana
import maasto
import valtarata as V
from ratapiha import KANSIO, simu_auki


def main():
    if simu_auki():
        sys.exit("Sulje ensin Flight Simulator 2024.")
    print("kauas näkyviksi: vaunuja", kaukana.junat(), "ratapaloja", kaukana.rata())
    uusi = V.TULOS.with_suffix(".uusi")
    for juuri, paketti in ((KANSIO / "mallit", "harraste-suomi-junat"), (KANSIO / "mallit" / "radat", "harraste-suomi-radat"),
                           (KANSIO / "mallit" / "pihat", "harraste-suomi-pihat"),
                           (V.JUURI, V.PAKETTI)):
        if juuri == V.JUURI and not uusi.exists() and "--rata" not in sys.argv:
            print(f"{paketti}: ei uutta laskentaa, ohitetaan")
            continue
        if not (juuri / "PackageSources").exists():
            print(f"{paketti}: lähteitä ei ole rakennettu, ohitetaan")
            continue
        ok = maasto.asenna(juuri, paketti)
        print(f"{paketti}: {'asennettu' if ok else 'EPÄONNISTUI'}", flush=True)
        if not ok:
            sys.exit(1)
        if juuri == V.JUURI and uusi.exists():
            shutil.move(uusi, V.TULOS)
            print("kiskotiedot vaihdettu")


if __name__ == "__main__":
    main()
