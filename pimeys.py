"""Auringon korkeus ja siitä pääteltävä pimeys: 0 päivä, 1 hämärä, 2 yö."""
import math

RAJAT = (1.0, -5.0)  # astetta: hämärä alkaa, yö alkaa


def aurinko(lat, lon, paiva, sekunnit):
    """Auringon korkeus asteina. paiva = vuoden päivä (1...), sekunnit = UTC-kellonaika sekunteina."""
    g = 2 * math.pi / 365 * (paiva - 1 + (sekunnit / 3600 - 12) / 24)
    yhtalo = 229.18 * (.000075 + .001868 * math.cos(g) - .032077 * math.sin(g) - .014615 * math.cos(2 * g) - .040849 * math.sin(2 * g))
    dek = (.006918 - .399912 * math.cos(g) + .070257 * math.sin(g) - .006758 * math.cos(2 * g) + .000907 * math.sin(2 * g)
           - .002697 * math.cos(3 * g) + .00148 * math.sin(3 * g))
    tunti = math.radians((sekunnit / 60 + yhtalo + 4 * lon) / 4 - 180)
    la = math.radians(lat)
    return math.degrees(math.asin(math.sin(la) * math.sin(dek) + math.cos(la) * math.cos(dek) * math.cos(tunti)))


def pimeys(korkeus, nyt=0):
    """nyt = nykyinen arvo; siitä poistutaan vasta puolen asteen päässä rajasta, jottei tila vaihtele edestakaisin."""
    return sum(korkeus < raja + (.5 if nyt > i else 0) for i, raja in enumerate(RAJAT))
