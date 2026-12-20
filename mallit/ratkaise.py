"""Ratkaisee raiteiden korkeudet painotettuna pienimmän neliösumman tehtävänä. Ajetaan Blenderillä (numpy).

Syöte: {"n", "h0", "yhtalot": {laji: {"i": [[...]], "c": [[...]], "b": [...], "w": [...], "raja": r, "puoli": p}}}
puoli: "kaksi" = suuri virhe menettää painonsa (kummut), "alas" = yhtälö vaikuttaa vain, kun sum(c*h) < b (epäyhtälö),
"nelio" = tavallinen.
"""
import json
import sys

import numpy as np

tied = sys.argv[-1]
with open(tied, encoding="utf8") as t:
    d = json.load(t)
n, h = d["n"], np.array(d["h0"], float)
ryhmat = []
for nimi, y in d["yhtalot"].items():
    if y["b"]:
        ryhmat.append((nimi, np.array(y["i"]), np.array(y["c"], float), np.array(y["b"], float), np.array(y["w"], float),
                       y["raja"], y["puoli"]))


def ratkaise(h, painot, kierroksia=6000):
    """Liittogradientti normaaliyhtälöille, diagonaalilla skaalattuna."""
    D, rhs = np.zeros(n), np.zeros(n)
    for (_, i, c, b, *_), w in zip(ryhmat, painot):
        np.add.at(D, i, c * c * w[:, None])
        np.add.at(rhs, i, c * (b * w)[:, None])
    D += 1e-9

    def A(x):
        u = 1e-9 * x
        for (_, i, c, *_), w in zip(ryhmat, painot):
            u += np.bincount(i.ravel(), (c * ((c * x[i]).sum(1) * w)[:, None]).ravel(), n)
        return u
    x = h.copy()
    r = rhs - A(x)
    z = r / D
    p, rz = z.copy(), r @ z
    for k in range(kierroksia):
        q = A(p)
        a = rz / (p @ q)
        x += a * p
        r -= a * q
        if np.abs(r / D).max() < 1e-5:
            break
        z = r / D
        uusi = r @ z
        p, rz = z + uusi / rz * p, uusi
    return x, k


for kierros in range(30):
    painot = []
    for nimi, i, c, b, w, raja, puoli in ryhmat:
        e = (c * h[i]).sum(1) - b
        if puoli == "kaksi":  # raja pienenee vähitellen, jottei ratkaisu jää kummun päälle
            q = raja * max(1.0, 6.0 * .75 ** kierros)
            # maa on kummussa liian korkealla paljon useammin kuin kuopassa liian matalalla
            v = w / (1 + (e / np.where(e < 0, .5 * q, q)) ** 2) ** 2
        elif puoli == "alas":
            v = np.where(e < 0, w, 0.0)
        else:
            v = w
        painot.append(v)
    uusi, k = ratkaise(h, painot)
    muutos = np.abs(uusi - h).max()
    h = uusi
    if kierros > 16 and muutos < .005:
        break
print("RATKAISTU", kierros, k, round(float(muutos), 4))
with open(tied + ".tulos", "w", encoding="utf8") as t:
    json.dump([round(float(x), 4) for x in h], t)
