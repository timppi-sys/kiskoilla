# Kiskoilla: tarkemmat ohjeet

Tavallinen käyttö alkaa kohdasta [Oikeat junat reaaliajassa](#oikeat-junat-reaaliajassa).

## Radan korkeusmittaus

Mittaa simulaattorin maanpinnan radan varrelta, tasoittaa siitä junalle sopivan profiilin ja piirtää sen.
Tarvitsee vain Pythonin ja MSFS 2024 SDK:n, ei lisäpaketteja.

### Käyttö

1. Käynnistä MSFS 2024 ja lataa lento EFTU:hun. Pysy paikallasi, äläkä pidä simua tauolla.
2. Aja `mittaa.bat`.
3. Raportti avautuu: `tulokset/profiili.html`.

Työkalu luo radan varteen ajoneuvoja, enintään kahdeksan kerrallaan, lukee niiden alta korkeuden ja poistaa ne.
Uusi ajo jatkaa siitä, mihin edellinen jäi. Kaukaiset pisteet mitataan, kun kone on lähempänä.

### Valinnat

- `mittaa.bat maaria kupittaa raisio piikkio`: mitattavat osuudet (oletus maaria ja kupittaa)
- `--sade 8`: mittaa enintään näin monen kilometrin päästä koneesta
- `--alusta`: unohda aiemmat mittaukset
- `--malli "nimi"`: apuobjektin malli, jos automaattinen valinta ei onnistu
- `--raportti`: piirrä raportti uudelleen mittaamatta
- `--demo`: kokeile keksityllä maastolla ilman simulaattoria

### Tulosten luotettavuus

- **Tarkistus**: 40 pistettä mitataan toiseen kertaan eri tavalla. Jos mediaaniero on yli 0,3 m, työkalu varoittaa
  eikä tee junille tarkoitettua profiilitiedostoa.
- Ajoneuvoa ei siirretä pisteestä toiseen, koska simu jättää sen korkeuslukeman vanhaksi (todettu 18.12.2026).

## Oikeat junat reaaliajassa

`junat.bat` tuo simuun junat, jotka kulkevat oikeasti koneesi ympärillä. Toimii koko Suomessa.

1. Asenna junamallit kerran komennolla `mallit\asenna.bat` (simu suljettuna).
2. Lataa lento ja aja `junat.bat`. Ctrl+C lopettaa ja poistaa junat.

- Junat näkyvät noin 18 sekuntia myöhässä, jotta liike pysyy sulavana (`--viive`).
- Junia on kerralla enintään 10 (`--junia`) ja ne näkyvät 12 km päästä (`--sade`).
- Rata mitataan taustalla junien kohdalta. Juna ilmestyy, kun rata sen alla on mitattu. Mittaukset
  säilyvät tiedostossa `data/korkeudet.sqlite`, joten sama paikka mitataan vain kerran.
- Omat mallit: Sm2, Sm3 (Pendolino), Sm4, Sm5, Sm7, Dm12, Sr1, Sr2, Sr3, Dr19, Dv12, kaksikerros- ja
  yksikerrosvaunut, autovaunu ja kuusi tavaravaunua. Muut tyypit näytetään lähimmällä mallilla.
- Tavarajunien vaunuista ei ole avointa tietoa, joten veturi, 20–30 vaunua ja lasti arvotaan. Raakapuujunassa
  on tyypillisesti 25 vaunua (23–26). Sama juna saa samana päivänä aina saman arvonnan (`TAVARAVAUNUJA`, `PUUVAUNUJA` ja `tavarajuna` tiedostossa `liikenne.py`).
- Mallit tehdään tiedostoissa `mallit/rakenna_mallit.py` ja `mallit/kalusto.py`; kuvat ovat kansiossa
  `mallit/esikatselu`. Mitat ovat Wikipediasta ja ulkoasu arvioitu Wikimedia Commonsin valokuvista.
- `python koeajo.py 60.456 22.27 120` kokeilee samaa oikealla junadatalla ilman simua.

| Tiedosto | Tehtävä |
|---|---|
| `verkko.py` | raiteet, vaihteet ja reitinhaku |
| `seuranta.py` | junan sovitus raiteille, liike ja korkeusprofiili |
| `katkot.py` | Junan paikka GPS-katkon aikana: raideosuuksien varautumiset ja aikataulu |
| `aikataulut.py` | Siirtoajojen oikea kokoonpano ja tavarajunien lähtö- ja tuloraiteet |
| `liikenne.py` | Digitraffic-haut, kokoonpanot ja korkeusvarasto taustasäikeessä |
| `junat.py` | simun objektit, korkeusmittaus ja pääsilmukka |
| `testit_junat.py` | testit ilman simua ja verkkoa |

## Valot ja äänet

- Ajovalot ja takavalot palavat aina. Pimeällä niillä on hohto, ja ajovalo valaisee rataa (`--valo c`, oletus).
  Ikkunoiden valot syttyvät pimeällä. Seisovissa junissa on vain ikkunoiden valot.
- Sähköjunan virroittimesta välähtää ajoittain valokaari, talvella useammin. Pendolinon mallissa ei ole virroitinta.
- Junien äänet soittaa `junat.bat`, ei simu. Ne kuuluvat Windowsin oletuslaitteesta noin 1,8 km päähän ja lasketaan oman koneen paikasta,
  joten ulkokameran siirtäminen ei muuta niitä.
- Voimakkuus on `--aanet 0`–`100` (60, 0 = ei ääniä).

## Sillat

- Rata saa omat sillat teiden ja vesien yli. Siltojen paikat tulevat Väylän ratadatasta; alle 4 metrin rummut jätetään pois.
- Ratapihojen sillat ovat valmiina kiskojen mallissa. Muualla `junat.bat` kokoaa sillat paloista 5 km:n säteellä koneesta,
  kun maan korkeus sillan ympäriltä on mitattu.
- Palojen enimmäismäärä on `--sillat 0`–`1000` (250, 0 = ei siltoja). Ratapihojen siltoja valinta ei poista.
- Jos simussa on jo oma silta samassa kohdassa, sillat menevät päällekkäin.

## Kiskojen korkeus ja maanmuokkaus

Valinnalla `--linja` mitatuilla alueilla (Turku sekä Helsinki-Pasila-Käpylä) kaikille raiteille lasketaan yhteinen tasainen
korkeus (`linjaus.py`). Rata ei seuraa simun maaston kumpuja siltojen, asemakansien ja hallien kohdalla, vaan kulkee niiden ali.
Alle 1,2 m:n kohoumat rata vielä väistää loivasti, jotta kiskot näkyvät.

- Uusi alue: simu auki `ratapiha.bat --linja --sade 3000` (kone siirtyy ja palautetaan), sitten simu kiinni `ratapiha.bat`.
- Mittaamaton koealue: `data/ratapihat/piikkio_linja.json` (`"arvio": true`). Korkeudet tulevat avoimesta korkeusmallista
  (`korkeusmalli.py`). `N` on mallin ja simun tasoero metreinä, ja se vaihtelee paikkakunnittain.
- Maanmuokkaus (`maasto.py`, paketti `harraste-suomi-maa`) nostaa tai laskee maan radan korkeudelle. Koekenttä
  osoitti, että simu ohittaa kaistaleen, jolla ei ole pintamateriaalia, ja että korkeus on merenpinnasta.
  Tarkistus simu auki: `ratapiha.bat --tarkista`.

## Tunnelit

Alle 250 m:n tunneleissa (katetut asemat ja lyhyet kalliotunnelit) juna pysyy näkyvissä tai mäki peittää sen.
Pidemmissä tunneleissa juna piilotetaan maan alle.

## Lumipölly

Vähintään 70 km/h kulkevat junat nostattavat lumipöllyn peräänsä ja vaunujen sivuille, kun maassa on lunta. Lumi päätellään
simun lumisateesta tai lumisesta pinnasta ja muuten Ilmatieteen laitoksen lumensyvyydestä (vähintään 2 cm, vain jos simun
päivä on sama kuin oikea). Valinta: `--lumi auto`, `--lumi on` (aina) tai `--lumi ei`.
Hämärässä ja yöllä käytetään tummempia lumimalleja, koska simu muuten saisi pölyn hohtamaan.

## Keksityt säiliöjunat Kerava-Sköldvik
Avoimessa datassa Sköldvikin radalla näkyy vain 1-5 junaa päivässä. Siksi radalla kulkee myös keksittyjä säiliöjunia
(20-30 vaunua, 60-75 km/h), viisi vuorokaudessa ja vuorotellen kumpaankin suuntaan. Kellonajat on arvottu ja vaihtuvat päivittäin.
Jos radalla on lähtöhetkellä oikea juna, keksitty juna jää lähtemättä. Pois päältä: `--sailiojunat ei`.

## Ratapihoilla seisovat junat

- `junat.bat` täyttää ratapihojen sivuraiteita seisovilla vaunuilla enintään 8 km päässä koneesta. Tämä toimii koko Suomessa.
- Vaunuja on enintään 200 (`--seisovia`, 0 = ei yhtään). Kalusto arvotaan, ja se vaihtuu päivittäin.
- Pääraiteille, laitureille ja vaihteiden kohdalle ei jätetä vaunuja. Kun oikea juna tulee raiteelle, seisova kalusto poistuu siltä.
- Ilmalaan ja Helsinkiin tulee matkustajakalustoa, muualle tavaravaunuja.

## Kiskot ja ajolangat ratapihalle (kokeilu)

1. Sulje `junat.bat` ja pidä simu auki lennolla. Aja `ratapiha.bat` (lähin ratapiha, alle 6 km) tai `kaikki_ratapihat.bat`
   (34 Suomen isointa, arviolta reilu tunti). Ohjelma siirtää koneen raiteiden ylle, mittaa maanpinnan ja palauttaa koneen lähtöpaikkaan.
   Ctrl+C keskeyttää ja palauttaa koneen, ja sama komento jatkaa siitä, mihin jäi.
2. Sulje simu ja aja `ratapiha.bat` uudelleen. Se rakentaa mallit ja asentaa ne pakettina `harraste-suomi-radat`.
3. Käynnistä simu ja `junat.bat`. Kiskot näkyvät vain, kun `junat.bat` on käynnissä.

- Kaukaa mitattu korkeus ei kelpaa: 100 km päästä virhe oli tyypillisesti 3,5 m ja 2 km päästäkin Ilmalassa 0,75 m.
- `--sade 2000` on ratapihan suurin säde metreinä ja `--nimi` sen nimi.
- Sähköistys on Väylän tiedoista, mutta pylväiden paikat on arvioitu noin 60 m välein.
- Poisto: poista Community-kansiosta `harraste-suomi-radat` sekä tiedostot `data/radat.json` ja `data/ratapihat`.

## Radat koko Suomeen
`python valtarata.py` laskee ja asentaa kiskot, sillat, pylväät ja ajolangat koko maahan (simu kiinni; `--laske` vain laskee,
`--alue LAT LON KM` rajaa kokeilun). Korkeus tulee Maanmittauslaitoksen korkeusmallista, joka on lähes sama kuin simun maasto.
`python mittaa_suomi.py` (simu päällä) mittaa tarkistuspaikkoja radan varrelta; lähellä olevat mittaukset tarkentavat korkeutta.

Radan vierestä poistetaan simun puut 8 metrin leveydeltä (`maasto.puuttomat`). Kiskoissa, sepelissä ja junissa on ruostetta,
likaa ja haalistumista pelkkinä pintakuvina, joten kolmioita ei tule lisää. Kulumisen määrä on taulukossa `KULUMA`
(`mallit/rakenna_mallit.py`). Kaikki kolme pakettia asennetaan simun ollessa kiinni: `python asenna_kaikki.py`.

Ratapihojen raiteet ovat osa simun maisemaa (`pihat.py`, paketti harraste-suomi-pihat), joten niihin tulee lumi ja ne näkyvät
ilman `junat.py`:tä. Asennus simun ollessa kiinni: `python pihat.py`. Kun pihat on asennettu, `data/radat.json` sisältää tiedon
`maisemassa`, eikä `junat.py` luo pihoja itse.

## Tehtävälista (ei vielä toteutettu)

- Tasoristeysten toimivat puomit, valot ja liikennemerkit. Vain koneen lähellä olevat risteykset luotaisiin, ja raskaus
  mitataan ensin yhdellä risteyksellä. OpenStreetMapissa on noin 4150 tasoristeystä (20.12.2026): puomit merkitty noin 680:een,
  valot noin 720:een, ja puomitieto puuttuu noin 1600:lta.
- Lappeenrannan ratapihan sivuraiteiden osittain maan alle jäävät pätkät.

## Testijuna

Juna on Sr3-veturi, neljä kaksikerrosvaunua ja ohjausvaunu, yhteensä noin 151 m.

1. Sulje simu ja aja `mallit\asenna.bat`. Se kääntää mallit ja kopioi paketin Community-kansioon.
2. Käynnistä simu, lataa lento Turun lähelle ja aja `testijuna.bat`. Ctrl+C lopettaa ja poistaa junan.

Valintoja:

- `--vaunuja 2`: kerrosvaunujen määrä
- `--nopeus 80`
- `--nosto 0.5`: kiskon pinnan korkeus maasta metreinä (oletus 0.15)
- `--malli "nimi"`: ajaa junan sijasta jonoa jotakin simun omaa ajoneuvoa
- `testijuna.bat maaria`: toinen mitattu osuus

Kupittaan tunnelissa juna lasketaan 15 m alas, jotta se ei näy.

Mallit tehdään skriptillä `mallit/rakenna_mallit.py` (Blender). Mitat ja maalaus on arvioitu valokuvista, eikä
malleissa ole VR:n logoa.

## Lähteet

Rakennusten ääriviivat (`data/rakennukset.json`): © OpenStreetMapin tekijät, lisenssi ODbL.

Ratageometria: Fintraffic / digitraffic.fi, lisenssi CC BY 4.0.

Korkeudet: Maanmittauslaitos, Korkeusmalli 10 m (2019), lisenssi CC BY 4.0. Haettu Funetin palvelimelta, muokattu radan mukaan.

## Näkyvyysetäisyys

- `kaukana.py` suurentaa vaunujen ja ratapalojen rajoja, jotta simu piirtää ne kaukaa (säiliöjuna nähty 7 km:n päästä). `asenna_kaikki.py` kutsuu sitä;
  valitsin `--rata` asentaa myös valtaradat ilman uutta laskentaa. Pylväisiin ja johtimiin se ei koske.
- `junat.py --sailiosiirto S` siirtää keksityn Sköldvikin säiliöjunan aikataulua S sekuntia.
