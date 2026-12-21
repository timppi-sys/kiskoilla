# Kiskoilla

**Suomen junat reaaliajassa Microsoft Flight Simulator 2024:ään.** Lennä radan varrella ja katso, kuinka oikeat junat
kulkevat allasi juuri silloin, kun ne kulkevat oikeastikin.

*Real Finnish trains at their live positions in Microsoft Flight Simulator 2024. [English summary below](#english).*

![Pendolino pöllyttää lunta](kuvat/pendolino.jpg)

[Katso traileri YouTubessa](https://www.youtube.com/watch?v=Slj1hF2KKGg)

| | |
|---|---|
| ![Tavarajuna talvisessa metsässä](kuvat/tavarajuna.jpg) | ![Kouvolan ratapiha](kuvat/ratapiha.jpg) |
| ![Säiliöjuna Keravalla EFHK 22L:n lähestymislinjan alla](kuvat/kerava.jpg) | ![Valokaari virroittimessa yöllä](kuvat/valokaari.jpg) |

## Mitä se tekee

- Junat kulkevat Fintrafficin avoimen datan mukaan koko Suomessa, noin 18 sekuntia todellisuutta jäljessä.
- Omat mallit: Sm2, Sm3 (Pendolino), Sm4, Sm5, Sm7, Dm12, Sr1, Sr2, Sr3, Dr19, Dv12, matkustajavaunut ja tavaravaunuja.
- Kiskot, sillat, sähköpylväät ja ajolangat koko maassa sekä ratapihat raiteineen.
- Lumipölly, ajovalot, ikkunavalot pimeällä, valokaari virroittimessa ja junien äänet.

## Uutta versiossa 0.1.1

- GPS-tiedon katketessa juna jatkaa matkaansa rataosuuksien ja aikataulun mukaan eikä enää jää paikalleen, hyppää tai katoa yhtä helposti.
- Siirtoajot Helsingin ja Ilmalan välillä näkyvät oikeina junina eivätkä yksinäisinä vetureina.
- Tavaravaunut seisovat aikataulun mukaisilla lähtö- ja tuloraiteilla.
- Katettujen vaunujen ja avovaunujen katoilla ja kuormissa ei enää ole ruudukkoa.
- Ilmalan hallit ja Helsingin radan ylittävät sillat pysyvät ehjinä, kun fotogrammetria on päällä.

## Mitä se ei tee

- **Tavarajunien vaunut on arvottu**, koska niistä ei ole avointa tietoa. Sijainti ja aikataulu ovat oikeat.
- **Säiliöjunat välillä Kerava–Sköldvik ovat osin keksittyjä.** Ne saa pois valinnalla `--sailiojunat ei`.
- Ratapihoilla seisova kalusto on pääosin arvottu. Tavaravaunujen raiteet tulevat aikataulusta, jos ne ovat tiedossa.
- Tasoristeyksissä ei vielä ole puomeja tai valoja.
- **Pasila näyttää keskeneräiseltä ilman fotogrammetriaa:** maa peittää osan aseman raiteista. Pidä fotogrammetria päällä, jos lennät Helsingissä.
  Pasilasta on tarkoitus tehdä myöhemmin erikseen ladattava 3D-malli niille, jotka lentävät ilman fotogrammetriaa.
- Rata voi paikoin jäädä maan sisään tai leijua, koska simun maasto poikkeaa todellisesta.

## Asennus

Tarvitset vain Windowsin, MSFS 2024:n ja verkkoyhteyden. Ohjelma, Python ja SimConnect ovat valmiissa paketissa.

1. Lataa **Kiskoilla-0.1.1-flightsim.zip** sivulta [Releases](../../releases/latest) ja pura sen koko sisältö simun `Community`-kansioon.
   Kansioita tulee kuusi: `kiskoilla` ja viisi, joiden nimi alkaa `harraste-suomi-`.
2. Käynnistä simu ja lataa lento Suomeen.
3. Kaksoisnapsauta `Community\kiskoilla\Kiskoilla.bat`. Ctrl+C ikkunassa lopettaa ja poistaa junat.

**Junat aina simun mukana:** kaksoisnapsauta kerran `Community\kiskoilla\Autostart.bat` ja vastaa K. Sama tiedosto poistaa automaattikäynnistyksen.

Ensimmäisellä kerralla uudella alueella junien ilmestyminen kestää hetken, koska raiteet haetaan verkosta.

### Lähdekoodista

Asenna [Python 3.12](https://www.python.org/downloads/) tai uudempi ja MSFS 2024 SDK (simussa *Options → General → Developers → Developer Mode*,
sitten valikosta *Help → SDK Installer*). Pura `harraste-suomi-`-kansiot samasta zipistä Communityyn, lataa tämä repo ja aja `junat.bat`.
Automaattikäynnistys: `python autostart.py`.

### Jos jokin ei löydy

`python asetukset.py` näyttää, mistä ohjelma etsii Community-kansiota, SDK:ta ja Blenderiä. Polut voi asettaa itse
ympäristömuuttujilla `KISKOILLA_COMMUNITY`, `MSFS2024_SDK` ja `BLENDER`.

### Tavallisimmat valinnat

| Valinta | Merkitys | Oletus |
|---|---|---|
| `--junia 20` | junia kerralla enintään | 10 |
| `--sade 15` | näkyvyys kilometreinä | 12 |
| `--aanet 0`–`100` | äänten voimakkuus | 60 |
| `--seisovia 0` | seisovien vaunujen enimmäismäärä | 200 |
| `--lumi on` / `ei` | lumipölly aina / ei koskaan | auto |
| `--sailiojunat ei` | keksityt säiliöjunat pois | mukana |

Kaikki valinnat: `python junat.py --help`. Tarkemmat ohjeet, myös ratojen mittaamiseen: [OHJE.md](OHJE.md).

### Poistaminen

Ota automaattikäynnistys ensin pois `Autostart.bat`-tiedostolla, jos se on käytössä. Poista sitten `Community`-kansiosta `kiskoilla` ja
kansiot, joiden nimi alkaa `harraste-suomi-`.

## Mallien rakentaminen itse

Tavalliseen käyttöön tätä ei tarvita. Mallit ja radat tehdään skripteillä, ja lisäksi tarvitaan [Blender](https://www.blender.org/).
Simun pitää olla kiinni asennuksen ajan. Junamallit:

```
blender -b --factory-startup --python mallit/rakenna_mallit.py
python asenna_kaikki.py
```

Koko maan radat lasketaan ja asennetaan komennolla `python valtarata.py`. Se hakee verkosta satoja megatavuja korkeusdataa.
Ratapihat vaativat mittauksen simussa, katso [OHJE.md](OHJE.md).

## Testit

```
python testit.py
python testit_junat.py
```

Testit toimivat ilman simua ja verkkoa.

## Lähteet ja lisenssit

Koodi ja mallit: [MIT](LICENSE).

`data`-kansion ja valmiiden pakettien sijainti- ja korkeustiedot on johdettu näistä aineistoista, ja niitä on muokattu:

- Junien sijainnit, kokoonpanot ja rataverkko: Fintraffic / [digitraffic.fi](https://www.digitraffic.fi/), CC BY 4.0
- Korkeudet: Maanmittauslaitos, Korkeusmalli 10 m (2019), CC BY 4.0
- Lumensyvyys: Ilmatieteen laitoksen avoin data, CC BY 4.0
- Rakennusten ja siltojen ääriviivat Helsingissä: © [OpenStreetMapin](https://www.openstreetmap.org/copyright) tekijät, ODbL 1.0
- Mittaamattomat koealueet: [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/) (Mapzen), sisältää EU-DEM-aineistoa, joka on tuotettu Copernicus-tiedoista

Valmiissa paketissa ovat mukana myös Python (Python Software Foundation, lisenssi paketissa) ja muuttamaton SimConnect.dll (Microsoft, MSFS 2024 SDK).

Kiskoilla on epävirallinen harrasteprojekti. Microsoft, Asobo, VR ja Fintraffic eivät ole tehneet eivätkä hyväksyneet sitä.
Junien ulkoasu on arvioitu valokuvista, eikä malleissa ole yhtiöiden logoja. Tuotenimet kuuluvat omistajilleen.

Ohjelma on tarkoitettu vain simulaattoriin. Älä käytä sen tietoja oikeaan liikkumiseen tai lentämiseen.

## English

Kiskoilla shows real Finnish trains at their live positions in Microsoft Flight Simulator 2024, using Fintraffic open data.
It adds its own train models, plus rails, bridges, catenary and rail yards for the whole country.

1. Download **Kiskoilla-0.1.1-flightsim.zip** from [Releases](../../releases/latest) and extract everything into your `Community` folder.
2. Start a flight in Finland and double-click `Community\kiskoilla\Kiskoilla.bat`. Press Ctrl+C in its window to stop.
3. Optional: run `Autostart.bat` in the same folder once to start the trains with the simulator.

Nothing else has to be installed.

Trains run about 18 seconds behind reality. Freight consists are randomised because no open data exists for them, and some tank
trains between Kerava and Sköldvik are invented (`--sailiojunat ei` turns them off). The program, code and documentation are in Finnish.

**Helsinki without photogrammetry:** the ground covers some of the tracks at Pasila station, so keep photogrammetry on there.
A separate downloadable 3D model of Pasila for flying without photogrammetry is planned for a later date.

This is an unofficial hobby project, not made or endorsed by Microsoft, Asobo, VR or Fintraffic. For simulation use only.
