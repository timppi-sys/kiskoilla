"""Koneen omat polut: Community-kansio, MSFS 2024 SDK ja Blender. Katso löydetyt: python asetukset.py

Polut etsitään itse. Jos jokin ei löydy, aseta ympäristömuuttuja KISKOILLA_COMMUNITY, MSFS2024_SDK tai BLENDER.
"""
import os
import re
import shutil
from pathlib import Path


def sdk():
    return Path(os.environ.get("MSFS2024_SDK") or r"C:\MSFS 2024 SDK")


def community():
    """Community-kansio simun omasta asetustiedostosta (Steam ja Microsoft Store), tai None."""
    if os.environ.get("KISKOILLA_COMMUNITY"):
        return Path(os.environ["KISKOILLA_COMMUNITY"])
    ehdokkaat = [Path(os.environ.get("APPDATA", "")) / "Microsoft Flight Simulator 2024" / "UserCfg.opt",
                 *(Path(os.environ.get("LOCALAPPDATA", "")) / "Packages").glob("Microsoft.Limitless_*/LocalCache/UserCfg.opt")]
    for tied in ehdokkaat:
        if tied.is_file():
            m = re.search(r'InstalledPackagesPath\s+"([^"]+)"', tied.read_text(encoding="utf8", errors="replace"))
            if m and (Path(m[1]) / "Community").is_dir():
                return Path(m[1]) / "Community"
    return None


def _steam_kirjastot():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as a:
            steam = Path(winreg.QueryValueEx(a, "SteamPath")[0])
        vdf = (steam / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf8", errors="replace")
    except (ImportError, OSError):
        return []
    return [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', vdf)]


def blender():
    """Blenderin polku. Jos sitä ei löydy, palauttaa "blender", jolloin käynnistys kertoo puutteesta."""
    if os.environ.get("BLENDER"):
        return os.environ["BLENDER"]
    ehdokkaat = [k / "steamapps" / "common" / "Blender" / "blender.exe" for k in _steam_kirjastot()]
    ehdokkaat += sorted((Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Blender Foundation").glob("Blender */blender.exe"), reverse=True)
    return shutil.which("blender") or next((str(p) for p in ehdokkaat if p.is_file()), "blender")


if __name__ == "__main__":
    for nimi, polku in (("Community", community()), ("MSFS 2024 SDK", sdk()), ("Blender", blender())):
        print(f"{nimi:14} {polku}  {'löytyi' if polku and Path(polku).exists() else 'EI LÖYDY'}")
