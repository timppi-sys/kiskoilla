"""Pieni SimConnect-sidonta (ctypes), vain mittauksen tarvitsemat kutsut."""
import ctypes as C
from pathlib import Path

import asetukset

ID_EXCEPTION, ID_OPEN, ID_QUIT = 1, 2, 3
ID_FRAME, ID_SIMOBJECT_DATA, ID_ASSIGNED, ID_SIMOBJECT_LIST = 7, 8, 12, 38
TYPE_GROUND = 5
PERIOD_NEVER, PERIOD_ONCE, PERIOD_VISUAL_FRAME = 0, 1, 2
OBJ_USER = 0
FLOAT64 = 4
UNUSED = 0xFFFFFFFF

DEF_LUE, DEF_ASETA, DEF_KONE, DEF_SAA = 1, 2, 3, 4
REQ_KAYTTAJA, REQ_LISTA, REQ_VAPAUTA, REQ_POISTA, REQ_KONE, REQ_SAA = 1, 2, 3, 4, 5, 6
REQ_LUO, REQ_LUE = 1000, 100000  # + juokseva numero
JAADYTYS = ("FREEZE_LATITUDE_LONGITUDE_SET", "FREEZE_ALTITUDE_SET", "FREEZE_ATTITUDE_SET")


class InitPos(C.Structure):
    _pack_ = 1
    _fields_ = [("lat", C.c_double), ("lon", C.c_double), ("alt", C.c_double),
                ("pitch", C.c_double), ("bank", C.c_double), ("hdg", C.c_double),
                ("maassa", C.c_uint32), ("nopeus", C.c_uint32)]


class SimVirhe(RuntimeError):
    pass


def etsi_dll():
    mukana = Path(__file__).parent / "SimConnect.dll"  # valmiissa paketissa ohjelman vieressä
    dll = mukana if mukana.exists() else asetukset.sdk() / "SimConnect SDK" / "lib" / "SimConnect.dll"
    if not dll.exists():
        raise SimVirhe(f"SimConnect.dll puuttuu: {dll}. Asenna MSFS 2024 SDK tai aseta MSFS2024_SDK.")
    return str(dll)


class Sim:
    """Yhteys simulaattoriin. tapahtumat() palauttaa puretut viestit."""

    def __init__(self):
        self.d = C.WinDLL(etsi_dll())
        self._maarittele()
        self.h = C.c_void_p()
        if self.d.SimConnect_Open(C.byref(self.h), b"Juna-mittaus", None, 0, None, 0) != 0:
            raise ConnectionError("Simulaattori ei ole käynnissä")
        self.lahetetyt = {}
        for nimi in ("PLANE LATITUDE", "PLANE LONGITUDE"):
            self._var(DEF_LUE, nimi, "degrees")
        for nimi in ("PLANE ALTITUDE", "GROUND ALTITUDE"):
            self._var(DEF_LUE, nimi, "meters")
        self._var(DEF_ASETA, "PLANE LATITUDE", "degrees")
        self._var(DEF_ASETA, "PLANE LONGITUDE", "degrees")
        self._var(DEF_ASETA, "PLANE ALTITUDE", "meters")
        for nimi in ("PLANE PITCH DEGREES", "PLANE BANK DEGREES", "PLANE HEADING DEGREES TRUE"):
            self._var(DEF_ASETA, nimi, "degrees")
            self._var(DEF_KONE, nimi, "degrees")
        self._var(DEF_KONE, "GROUND VELOCITY", "knots")
        for nimi, yks in (("AMBIENT PRECIP STATE", "mask"), ("SURFACE CONDITION", "enum"),
                          ("ZULU MONTH OF YEAR", "number"), ("ZULU DAY OF MONTH", "number"),
                          ("ZULU DAY OF YEAR", "number"), ("ZULU TIME", "seconds")):
            self._var(DEF_SAA, nimi, yks)
        for i, nimi in enumerate(JAADYTYS):
            self._kutsu("MapClientEventToSimEvent", i + 1, nimi.encode())

    def _maarittele(self):
        u, p, s, d = C.c_uint32, C.c_void_p, C.c_char_p, self.d
        maarat = {
            "Open": [p, s, p, u, p, u],
            "Close": [p],
            "GetNextDispatch": [p, p, p],
            "GetLastSentPacketID": [p, p],
            "AddToDataDefinition": [p, u, s, s, u, C.c_float, u],
            "RequestDataOnSimObject": [p, u, u, u, u, u, u, u, u],
            "SetDataOnSimObject": [p, u, u, u, u, u, p],
            "MapClientEventToSimEvent": [p, u, s],
            "SubscribeToSystemEvent": [p, u, s],
            "TransmitClientEvent": [p, u, u, u, u, u],
            "AICreateSimulatedObject_EX1": [p, s, s, InitPos, u],
            "AIReleaseControl": [p, u, u],
            "AIRemoveObject": [p, u, u],
            "EnumerateSimObjectsAndLiveries": [p, u, u],
        }
        for nimi, arg in maarat.items():
            f = getattr(d, "SimConnect_" + nimi)
            f.argtypes, f.restype = arg, C.c_long

    def _kutsu(self, nimi, *arg, selite=None):
        hr = getattr(self.d, "SimConnect_" + nimi)(self.h, *arg)
        if hr != 0:
            raise SimVirhe(f"SimConnect_{nimi} epäonnistui (0x{hr & 0xFFFFFFFF:08X})")
        pid = C.c_uint32()
        self.d.SimConnect_GetLastSentPacketID(self.h, C.byref(pid))
        self.lahetetyt[pid.value] = selite or nimi
        if len(self.lahetetyt) > 5000:
            for k in list(self.lahetetyt)[:2500]:
                del self.lahetetyt[k]

    def _var(self, maar, nimi, yks):
        self._kutsu("AddToDataDefinition", maar, nimi.encode(), yks.encode(), FLOAT64, 0.0, UNUSED,
                    selite=f"AddToDataDefinition {nimi}")

    def listaa_ajoneuvot(self):
        self._kutsu("EnumerateSimObjectsAndLiveries", REQ_LISTA, TYPE_GROUND)

    def luo(self, nro, malli, livery, lat, lon, alt, maassa):
        ip = InitPos(lat, lon, alt / 0.3048, 0, 0, 0, 1 if maassa else 0, 0)
        self._kutsu("AICreateSimulatedObject_EX1", malli.encode(), livery.encode(), ip,
                    REQ_LUO + nro, selite=("luo", nro))

    def ota_haltuun(self, obj):
        self._kutsu("AIReleaseControl", obj, REQ_VAPAUTA)
        self.jaadyta(obj)

    def lue_kone(self):
        """Pyytää käyttäjän koneen asennon ja nopeuden: ("kone", (pitch, bank, suunta, solmut))."""
        self._kutsu("RequestDataOnSimObject", REQ_KONE, DEF_KONE, OBJ_USER, PERIOD_ONCE, 0, 0, 0, 0)

    def lue_saa(self):
        """Pyytää sään ja ajan: ("saa", (sateen tila, pinnan kunto, kuukausi, päivä, vuoden päivä, sekunnit))."""
        self._kutsu("RequestDataOnSimObject", REQ_SAA, DEF_SAA, OBJ_USER, PERIOD_ONCE, 0, 0, 0, 0)

    def jaadyta(self, obj, paalla=True):
        """Staattisilla objekteilla ei ole ohjausta, joten niille riittää tämä."""
        for i in range(len(JAADYTYS)):
            self._kutsu("TransmitClientEvent", obj, i + 1, int(paalla), 1, 0x10)

    def tilaa_ruudut(self):
        self._kutsu("SubscribeToSystemEvent", 100, b"Frame")

    def aseta(self, obj, lat, lon, alt, pitch, bank, hdg):
        a = (C.c_double * 6)(lat, lon, alt, pitch, bank, hdg)
        self._kutsu("SetDataOnSimObject", DEF_ASETA, obj, 0, 0, C.sizeof(a), a)

    def seuraa(self, obj, paalla=True):
        req = REQ_KAYTTAJA if obj == OBJ_USER else REQ_LUE + obj
        self._kutsu("RequestDataOnSimObject", req, DEF_LUE, obj,
                    PERIOD_VISUAL_FRAME if paalla else PERIOD_NEVER, 0, 0, 0, 0)

    def poista(self, obj):
        self._kutsu("AIRemoveObject", obj, REQ_POISTA)

    def tapahtumat(self):
        ulos = []
        p, n = C.c_void_p(), C.c_uint32()
        while self.d.SimConnect_GetNextDispatch(self.h, C.byref(p), C.byref(n)) == 0 and p.value:
            t = pura(C.string_at(p.value, n.value))
            if t and t[0] == "virhe":
                t = ("virhe", t[1], self.lahetetyt.get(t[2], "?"))
            if t:
                ulos.append(t)
        return ulos

    def sulje(self):
        if self.h:
            self.d.SimConnect_Close(self.h)
            self.h = None


def _u32(b, i):
    return int.from_bytes(b[i:i + 4], "little")


def pura(b):
    """Purkaa yhden SimConnect-viestin tavuista."""
    tunnus = _u32(b, 8)
    if tunnus == ID_SIMOBJECT_DATA:
        arvot = (C.c_double * (6 if _u32(b, 12) == REQ_SAA else 4)).from_buffer_copy(b, 40)
        if _u32(b, 12) == REQ_KONE:
            return ("kone", tuple(arvot))
        if _u32(b, 12) == REQ_SAA:
            return ("saa", tuple(arvot))
        # simu palauttaa käyttäjän koneelle sen oikean numeron eikä nollaa, joten se tunnistetaan pyynnöstä
        obj = OBJ_USER if _u32(b, 12) == REQ_KAYTTAJA else _u32(b, 16)
        return ("data", obj, tuple(arvot))
    if tunnus == ID_FRAME:
        return ("ruutu",)
    if tunnus == ID_ASSIGNED:
        return ("luotu", _u32(b, 12) - REQ_LUO, _u32(b, 16))
    if tunnus == ID_EXCEPTION:
        return ("virhe", _u32(b, 12), _u32(b, 16))
    if tunnus == ID_SIMOBJECT_LIST:
        maara, osa, osia = _u32(b, 16), _u32(b, 20), _u32(b, 24)
        mallit = []
        for i in range(maara):
            r = b[28 + i * 512: 28 + (i + 1) * 512]
            mallit.append(tuple(x.split(b"\0")[0].decode("utf8", "replace") for x in (r[:256], r[256:])))
        return ("lista", mallit, osa, osia)
    if tunnus == ID_OPEN:
        return ("auki", b[12:268].split(b"\0")[0].decode("utf8", "replace"),
                ".".join(str(_u32(b, 268 + 4 * i)) for i in range(4)))
    if tunnus == ID_QUIT:
        return ("sulkeutui",)
    return None
