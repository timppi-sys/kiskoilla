"""Mitatun maanpinnan tasoitus junaradan profiiliksi."""
import math
import statistics

RAKENNE_VARA = 40.0  # m: rantaluiskat sillan ja tunnelin ympärillä jätetään pois
KALTEVUUS_MAX = 0.0125  # 12,5 promillea


def ratkaise(paino, y, lam):
    """Whittaker-tasoitus: min sum w(y-z)^2 + lam*sum(toinen erotus)^2. Viisidiagonaalinen LDL."""
    n = len(y)
    if n < 3:
        return list(y)
    a, b, c = list(paino), [0.0] * n, [0.0] * n
    for i in range(n - 2):  # D'D, kun D:n rivi on (1, -2, 1)
        a[i] += lam
        a[i + 1] += 4 * lam
        a[i + 2] += lam
        b[i] -= 2 * lam
        b[i + 1] -= 2 * lam
        c[i] += lam
    d, l1, l2, z = [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n
    for i in range(n):
        e1 = l1[i - 1] if i >= 1 else 0.0
        e2 = l2[i - 2] if i >= 2 else 0.0
        d[i] = a[i] - (e1 * e1 * d[i - 1] if i >= 1 else 0) - (e2 * e2 * d[i - 2] if i >= 2 else 0)
        if i + 1 < n:
            l1[i] = (b[i] - (l2[i - 1] * d[i - 1] * e1 if i >= 1 else 0)) / d[i]
        if i + 2 < n:
            l2[i] = c[i] / d[i]
        z[i] = paino[i] * y[i] - e1 * (z[i - 1] if i >= 1 else 0) - e2 * (z[i - 2] if i >= 2 else 0)
    z = [v / q for v, q in zip(z, d)]
    for i in range(n - 1, -1, -1):
        if i + 1 < n:
            z[i] -= l1[i] * z[i + 1]
        if i + 2 < n:
            z[i] -= l2[i] * z[i + 2]
    return z


def rakenteella(s, rakenteet, vara=0.0, ylikulut=False):
    for r in rakenteet:
        if (ylikulut or r["tyyppi"] != "ylikulku") and r["alku"] - vara <= s <= r["loppu"] + vara:
            return r
    return None


def tasoita(s, maa, rakenteet, aallonpituus=400.0):
    """s = etäisyydet (tasavälein), maa = korkeudet tai None. Palauttaa profiilin."""
    n = len(s)
    tiedossa = [i for i in range(n) if maa[i] is not None]
    if len(tiedossa) < 3:
        raise ValueError("Liian vähän mitattuja pisteitä tasoitukseen")
    vali = (s[-1] - s[0]) / (n - 1)
    # Vaimennus on puolet valitulla aallonpituudella
    lam = 1 / (2 * math.sin(math.pi * min(0.5, vali / aallonpituus))) ** 4
    pohja = [0.0 if maa[i] is None or rakenteella(s[i], rakenteet, RAKENNE_VARA, True) else 1.0
             for i in range(n)]
    if sum(pohja) < 3:
        raise ValueError("Rakenteiden ulkopuolella on liian vähän mittauksia")
    y = [0.0 if v is None else v for v in maa]
    paino = pohja
    z = ratkaise(paino, y, lam)
    for _ in range(8):  # piikkien paino pienenee (Cauchy)
        jaannos = [abs(y[i] - z[i]) for i in range(n) if pohja[i]]
        raja = max(0.15, 3 * 1.4826 * statistics.median(jaannos))
        paino = [p and p / (1 + ((y[i] - z[i]) / raja) ** 2) for i, p in enumerate(pohja)]
        z = ratkaise(paino, y, lam)
    return loivenna(s, z, lam)


def loivenna(s, z, lam):
    """Rajaa kaltevuuden. Ylä- ja alaverhokäyrän keskiarvo poikkeaa profiilista mahdollisimman vähän."""
    n, g = len(s), KALTEVUUS_MAX
    yla, ala = list(z), list(z)
    for jarj in (range(1, n), range(n - 2, -1, -1)):
        for i in jarj:
            j = i - 1 if jarj.step > 0 else i + 1
            d = g * abs(s[i] - s[j])
            yla[i] = min(yla[i], yla[j] + d)
            ala[i] = max(ala[i], ala[j] - d)
    raja = [(a + b) / 2 for a, b in zip(yla, ala)]
    if max(abs(a - b) for a, b in zip(raja, z)) < 0.01:
        return z
    return ratkaise([1.0] * n, raja, lam / 16)  # pyöristää taitteet


def tunnusluvut(s, maa, kisko, rakenteet):
    ero = sorted(abs(kisko[i] - maa[i]) for i in range(len(s))
                 if maa[i] is not None and not rakenteella(s[i], rakenteet, RAKENNE_VARA, True))
    kalt = [abs(kisko[i + 1] - kisko[i]) / (s[i + 1] - s[i]) * 1000 for i in range(len(s) - 1)]
    return {"mitattu": sum(m is not None for m in maa), "pisteita": len(s),
            "ero_mediaani": ero[len(ero) // 2], "ero_p95": ero[int(len(ero) * .95)], "ero_max": ero[-1],
            "osuus_alle_05": sum(e < .5 for e in ero) / len(ero), "kaltevuus_max": max(kalt)}
