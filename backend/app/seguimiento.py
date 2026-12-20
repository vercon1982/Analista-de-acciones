"""Lista de seguimiento del usuario: importación del archivo de TWS, guardado local y tabla con precio y medias.

Solo se LEE el archivo que el usuario arrastra: la app no se conecta a ningún bróker. La lista se guarda en
`datos/seguimiento.db` (fuera de git) y, a diferencia de las señales del Radar, el usuario puede editarla.
Una fila por empresa: si cotiza en varias bolsas, se elige una principal y las demás quedan anotadas.
"""
import csv
import io
import json
import re
import sqlite3
import threading
import time
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from app import indicadores as ind
from app.precios import PATRON_TICKER, FalloFuente, NoEncontrada, SinCupo

RUTA = Path(__file__).resolve().parents[2] / "datos" / "seguimiento.db"
MADRID = ZoneInfo("Europe/Madrid")
FUENTE = "Yahoo Finance (yfinance, no oficial); los precios pueden ir con retraso"
MAX_TEXTO = 300_000
VIGENCIA_PRECIOS = 300  # segundos que se recuerda una tabla ya calculada
VIGENCIA_RESULTADOS = 6 * 3600

# Sufijo de Yahoo según la bolsa que indica el archivo de TWS.
SUFIJOS = {"TSE": ".TO", "TSEJ": ".T", "SEHK": ".HK", "BM": ".MC", "FWB": ".F", "FWB2": ".F", "AEB": ".AS",
           "LSEETF": ".L", "SFB": ".ST", "BVME": ".MI"}
SIN_SUFIJO = {"AMEX", "ARCAEDGE", "OTCLNKECN", "VALUE"}  # cotizaciones de EE. UU. (o sin sufijo en Yahoo)
# Cuando el código del bróker no existe en Yahoo con el sufijo de arriba, estas son las cotizaciones de la
# misma empresa que sí existen. Están comprobadas una a una; si no hay precio tampoco ahí, la línea queda sin resolver.
ALTERNATIVAS = {"AI": "AI.PA", "MC": "MC.PA", "SU": "SU.PA", "TTE": "TTE.PA", "SAN1": "SAN.PA",
                "SXRV": "SXRV.DE", "QUTM": "QUTM.DE", "DI6": "DIA.MC", "UNI1": "UNI.MC"}
PATRON_CODIGO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .\-]{0,19}$")

# Bolsas de Yahoo por orden de preferencia para la cotización principal: EE. UU., Madrid, otras, alemanas
# secundarias, mercados OTC (cotización extrabursátil, con poca liquidez).
EE_UU = {"NMS", "NYQ", "NGM", "NCM", "ASE", "PCX", "BTS", "NYS", "NAS"}
ALEMANAS = {"FRA", "GER", "STU", "BER", "DUS", "MUN", "HAM", "HAN"}
OTC = {"PNK", "OQB", "OQX", "OEM", "OTC"}


class ListaNoValida(ValueError):
    pass


# ---------------------------------------------------------------- lectura del archivo

def traducir(codigo: str, tipo: str, bolsa: str) -> tuple[str | None, str | None]:
    """Código de TWS → símbolo de Yahoo. Devuelve (símbolo, None) o (None, motivo de que no se pueda)."""
    if tipo == "FUND":
        return None, "Fondo de inversión con código ISIN: Yahoo no lo tiene."
    if tipo != "STK":
        return None, f"Tipo de valor «{tipo}» que la app no sabe leer."
    if bolsa in SIN_SUFIJO:
        sufijo = ""
    elif bolsa in SUFIJOS:
        sufijo = SUFIJOS[bolsa]
    else:
        return None, f"Bolsa «{bolsa}» que la app no sabe traducir a Yahoo."
    base = codigo.strip().upper().replace(" ", "-")
    if sufijo == ".HK":
        base = base.zfill(4)
    simbolo = base + sufijo
    if not PATRON_TICKER.fullmatch(simbolo):
        return None, "El código no tiene un formato válido."
    return simbolo, None


def leer_archivo(texto: str) -> list[dict]:
    """Líneas `DES,código,tipo,bolsa,...` del archivo de TWS. El resto (cabeceras COLUMN) se ignora."""
    if len(texto) > MAX_TEXTO:
        raise ListaNoValida("El archivo es demasiado grande para ser una lista de seguimiento.")
    lineas = []
    for campos in csv.reader(io.StringIO(texto)):
        if len(campos) < 4 or campos[0].strip() != "DES":
            continue
        codigo, tipo, bolsa = campos[1].strip(), campos[2].strip(), campos[3].strip().split("/")[-1]
        if not PATRON_CODIGO.fullmatch(codigo):
            lineas.append({"codigo": codigo[:20], "tipo": tipo, "bolsa": bolsa, "simbolo": None,
                           "motivo": "El código tiene caracteres que la app no acepta."})
            continue
        simbolo, motivo = traducir(codigo, tipo, bolsa)
        lineas.append({"codigo": codigo, "tipo": tipo, "bolsa": bolsa, "simbolo": simbolo, "motivo": motivo})
    if not lineas:
        raise ListaNoValida("No he encontrado ninguna línea de valores («DES,…») en el archivo. "
                            "¿Es la lista exportada desde Trader Workstation?")
    return lineas


# ---------------------------------------------------------------- agrupar por empresa

PALABRAS_SOBRANTES = {"inc", "incorporated", "corp", "corporation", "co", "ltd", "limited", "plc", "sa", "ag", "se",
                      "nv", "spa", "sab", "ab", "adr", "ads", "sponsored", "unsponsored", "class", "cl", "a", "b",
                      "ordinary", "shares", "the", "de", "lp", "llc", "ord", "reg", "registered"}


def clave_nombre(nombre: str | None) -> str | None:
    """Nombre sin mayúsculas, acentos, formas jurídicas ni «ADR»: dos cotizaciones de la misma empresa coinciden."""
    if not nombre:
        return None
    s = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(l|d)'", "", s)  # «L'Air Liquide» → «Air Liquide»
    palabras = [p for p in re.findall(r"[a-z0-9]+", s) if p not in PALABRAS_SOBRANTES]
    return " ".join(palabras) or None


def _prioridad(bolsa_yahoo: str | None) -> float:
    if bolsa_yahoo in EE_UU:
        return 0
    if bolsa_yahoo == "MCE":
        return 1
    if bolsa_yahoo in OTC:
        return 3
    if bolsa_yahoo in ALEMANAS:
        return 2.5
    return 2


def agrupar(cotizaciones: list[dict]) -> list[dict]:
    """Una entrada por empresa. `cotizaciones` son las resueltas: simbolo, nombre, tipo, moneda, bolsa (de Yahoo).

    Elige la principal por bolsa (EE. UU., Madrid, otras, alemanas, OTC) y, a igualdad, la primera del archivo.
    """
    grupos: dict[str, list[dict]] = {}
    for c in cotizaciones:
        grupos.setdefault(clave_nombre(c["nombre"]) or c["simbolo"], []).append(c)
    entradas = []
    for miembros in grupos.values():
        orden = sorted(range(len(miembros)), key=lambda i: (_prioridad(miembros[i]["bolsa"]), i))
        principal = miembros[orden[0]]
        otros = [{"simbolo": m["simbolo"], "bolsa": m["bolsa"]} for i, m in enumerate(miembros) if i != orden[0]]
        entradas.append({**principal, "tambien": otros})
    # Se mantiene el orden del archivo según la primera aparición de cada empresa.
    posicion = {c["simbolo"]: i for i, c in enumerate(cotizaciones)}
    entradas.sort(key=lambda e: min([posicion[e["simbolo"]]] + [posicion[o["simbolo"]] for o in e["tambien"]]))
    return entradas


# ---------------------------------------------------------------- consultas a Yahoo (se pueden sustituir en las pruebas)

def _cierres_de(df: pd.DataFrame, simbolo: str) -> pd.Series | None:
    """Columna de cierres de un símbolo, tanto si la descarga trae varios como si trae uno solo."""
    for acceso in (lambda: df[simbolo]["Close"], lambda: df["Close"]):
        try:
            col = acceso()
        except (KeyError, AttributeError):
            continue
        if isinstance(col, pd.DataFrame):
            col = col.iloc[:, 0]
        return col.dropna()
    return None


def con_precio(simbolos: list[str]) -> set[str]:
    """Símbolos para los que Yahoo da algún cierre reciente (una sola descarga conjunta)."""
    if not simbolos:
        return set()
    try:
        df = yf.download(simbolos, period="1mo", interval="1d", group_by="ticker", auto_adjust=False,
                         progress=False, threads=True)
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    existen = set()
    for s in simbolos:
        col = _cierres_de(df, s)
        if col is not None and col.size:
            existen.add(s)
    return existen


def datos_empresa(simbolo: str) -> dict:
    t = yf.Ticker(simbolo)
    try:
        info = t.info or {}
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    if not info.get("quoteType"):
        raise NoEncontrada(simbolo)
    nombre = info.get("longName") or info.get("shortName")
    # Algunos productos cotizados (ETC de oro, ETN) llegan de Yahoo como acciones: el nombre los delata.
    es_fondo = info.get("quoteType") in ("ETF", "MUTUALFUND", "INDEX") or bool(re.search(r"\b(ETF|ETC|ETN)\b", nombre or ""))
    tipo = "fondo" if es_fondo else "accion"
    return {"simbolo": simbolo, "nombre": nombre, "tipo": tipo,
            "moneda": info.get("currency"), "bolsa": info.get("exchange")}


# ---------------------------------------------------------------- importación con vista previa

class Cancelado(Exception):
    pass


@dataclass
class Trabajo:
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    fase: str = "traduciendo"  # traduciendo, nombres, listo, guardado, error, cancelado
    hechas: int = 0
    total: int = 0
    mensaje: str | None = None
    motivo: str | None = None
    vista: dict | None = None
    inicio: float = field(default_factory=time.monotonic)
    cancelar: threading.Event = field(default_factory=threading.Event)

    def publico(self) -> dict:
        return {"id": self.id, "fase": self.fase, "hechas": self.hechas, "total": self.total, "mensaje": self.mensaje,
                "motivo": self.motivo, "vista": self.vista, "segundos": round(time.monotonic() - self.inicio)}


def _comprobar(t: Trabajo) -> None:
    if t.cancelar.is_set():
        raise Cancelado


def preparar(t: Trabajo, texto: str, existen=None, empresa=None) -> None:
    """Interpreta el archivo y deja en t.vista lo que se guardaría, sin guardar nada todavía."""
    existen, empresa = existen or con_precio, empresa or datos_empresa
    try:
        lineas = leer_archivo(texto)
        t.fase = "traduciendo"
        sin_resolver = [{"codigo": l["codigo"], "bolsa": l["bolsa"], "motivo": l["motivo"]} for l in lineas if not l["simbolo"]]
        candidatas = list(dict.fromkeys(l["simbolo"] for l in lineas if l["simbolo"]))
        hay = existen(candidatas)
        _comprobar(t)

        elegidas: list[tuple[dict, str]] = []  # (línea, símbolo que sí tiene precio)
        for l in lineas:
            if not l["simbolo"]:
                continue
            if l["simbolo"] in hay:
                elegidas.append((l, l["simbolo"]))
                continue
            alt = ALTERNATIVAS.get(l["codigo"].upper())
            if alt:
                if alt not in hay and alt in existen([alt]):
                    hay.add(alt)
                if alt in hay:
                    elegidas.append((l, alt))
                    continue
            sin_resolver.append({"codigo": l["codigo"], "bolsa": l["bolsa"],
                                 "motivo": f"Yahoo no da precio para {l['simbolo']} (puede haber dejado de cotizar)."})

        t.fase, t.total, t.hechas = "nombres", len(dict.fromkeys(s for _, s in elegidas)), 0
        unicos = list(dict.fromkeys(s for _, s in elegidas))
        datos: dict[str, dict | None] = {}
        limitado = False

        def una(s: str):
            nonlocal limitado
            _comprobar(t)
            try:
                datos[s] = empresa(s)
            except SinCupo:
                limitado = True
                datos[s] = None
            except (NoEncontrada, FalloFuente):
                datos[s] = None
            t.hechas += 1

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(una, unicos))
        _comprobar(t)

        resueltas = []
        for s in unicos:
            d = datos.get(s)
            if d is None:
                sin_resolver.append({"codigo": s, "bolsa": "", "motivo": "Yahoo da precio pero no los datos de la empresa"
                                     + (" (ha limitado las consultas)." if limitado else ".")})
            else:
                resueltas.append(d)
        entradas = agrupar(resueltas)
        t.vista = {"lineas": len(lineas), "entradas": entradas, "sin_resolver": sin_resolver,
                   "repetidas": sum(len(e["tambien"]) for e in entradas),
                   "aviso": "Yahoo ha limitado las consultas: algunas líneas han quedado sin resolver. Vuelve a probar en unos minutos."
                   if limitado else None}
        t.fase = "listo"
    except Cancelado:
        t.fase = "cancelado"
    except ListaNoValida as e:
        t.fase, t.mensaje = "error", str(e)
    except SinCupo:
        t.fase, t.motivo = "error", "cupo"
        t.mensaje = "Yahoo Finance ha limitado las consultas por un rato. Espera unos minutos y vuelve a intentarlo."
    except FalloFuente:
        t.fase, t.mensaje = "error", "No se ha podido consultar Yahoo Finance. Prueba dentro de un momento."
    except Exception:
        t.fase, t.mensaje = "error", "Ha fallado algo inesperado al leer el archivo. Vuelve a intentarlo."


class Ocupado(Exception):
    pass


_trabajos: dict[str, Trabajo] = {}
_candado = threading.Lock()


def lanzar(texto: str) -> Trabajo:
    with _candado:
        for t in _trabajos.values():
            if t.fase in ("traduciendo", "nombres") and not t.cancelar.is_set():
                raise Ocupado
        _trabajos.clear()
        t = Trabajo()
        _trabajos[t.id] = t
    threading.Thread(target=preparar, args=(t, texto), daemon=True).start()
    return t


def trabajo(id_: str) -> Trabajo | None:
    return _trabajos.get(id_)


def cancelar(t: Trabajo) -> None:
    t.cancelar.set()


def confirmar(t: Trabajo, excluir: list[str]) -> dict:
    """Guarda lo que mostró la vista previa, menos lo que el usuario ha desmarcado."""
    if t.fase != "listo" or t.vista is None:
        raise ListaNoValida("Esta importación ya no se puede guardar. Vuelve a arrastrar el archivo.")
    fuera = {str(x).upper() for x in excluir}
    nuevas = ya = 0
    for e in t.vista["entradas"]:
        if e["simbolo"] in fuera:
            continue
        if agregar({**e, "origen": "importado"}):
            nuevas += 1
        else:
            ya += 1
    t.fase = "guardado"
    return {"guardadas": nuevas, "ya_estaban": ya, "excluidas": len(fuera)}


# ---------------------------------------------------------------- la lista guardada

def _abrir() -> sqlite3.Connection:
    RUTA.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(RUTA)
    c.execute("""CREATE TABLE IF NOT EXISTS valores (
        orden INTEGER PRIMARY KEY AUTOINCREMENT, simbolo TEXT NOT NULL UNIQUE, nombre TEXT, tipo TEXT NOT NULL,
        moneda TEXT, bolsa TEXT, tambien TEXT NOT NULL, origen TEXT NOT NULL, anadido TEXT NOT NULL)""")
    return c


def _fila(r: tuple) -> dict:
    return {"simbolo": r[0], "nombre": r[1], "tipo": r[2], "moneda": r[3], "bolsa": r[4],
            "tambien": json.loads(r[5]), "origen": r[6], "anadido": r[7]}


def listar() -> list[dict]:
    with closing(_abrir()) as c:
        return [_fila(r) for r in c.execute(
            "SELECT simbolo, nombre, tipo, moneda, bolsa, tambien, origen, anadido FROM valores ORDER BY orden")]


def principal_de(simbolo: str) -> str | None:
    """Símbolo de la fila donde está este código, ya sea como principal o como «también cotiza en»."""
    for v in listar():
        if v["simbolo"] == simbolo or any(o["simbolo"] == simbolo for o in v["tambien"]):
            return v["simbolo"]
    return None


def codigos() -> dict[str, str]:
    """Todos los códigos de la lista (principales y secundarios) y la fila a la que pertenecen."""
    mapa: dict[str, str] = {}
    for v in listar():
        mapa[v["simbolo"]] = v["simbolo"]
        for o in v["tambien"]:
            mapa.setdefault(o["simbolo"], v["simbolo"])
    return mapa


def agregar(e: dict) -> bool:
    """True si se ha guardado, False si ya estaba (como principal o como secundario)."""
    if not PATRON_TICKER.fullmatch(e["simbolo"]):
        raise ListaNoValida("Ese código no es válido.")
    if principal_de(e["simbolo"]):
        return False
    tambien = [o for o in e.get("tambien", []) if PATRON_TICKER.fullmatch(o.get("simbolo", ""))]
    with closing(_abrir()) as c, c:
        c.execute("INSERT OR IGNORE INTO valores (simbolo, nombre, tipo, moneda, bolsa, tambien, origen, anadido) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                  (e["simbolo"], e.get("nombre"), e["tipo"], e.get("moneda"), e.get("bolsa"), json.dumps(tambien),
                   e.get("origen", "manual"), datetime.now(MADRID).isoformat()))
    return True


def agregar_manual(simbolo: str, empresa=None) -> dict:
    empresa = empresa or datos_empresa
    if principal_de(simbolo):
        return {"en_lista": True, "principal": principal_de(simbolo), "nuevo": False}
    d = empresa(simbolo)
    agregar({**d, "tambien": [], "origen": "manual"})
    return {"en_lista": True, "principal": simbolo, "nuevo": True}


def quitar(simbolo: str) -> bool:
    principal = principal_de(simbolo)
    if principal is None:
        return False
    with closing(_abrir()) as c, c:
        c.execute("DELETE FROM valores WHERE simbolo = ?", (principal,))
    return True


# ---------------------------------------------------------------- la tabla

def descargar_cierres(simbolos: list[str]) -> dict[str, pd.Series]:
    """Cierres diarios del último año de todos los símbolos, en una sola descarga."""
    if not simbolos:
        return {}
    try:
        df = yf.download(simbolos, period="1y", interval="1d", group_by="ticker", auto_adjust=False,
                         progress=False, threads=True)
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    salida: dict[str, pd.Series] = {}
    for s in simbolos:
        col = _cierres_de(df, s)
        if col is not None and len(col):
            col.index = col.index.tz_localize(None).normalize() if col.index.tz is not None else col.index.normalize()
            salida[s] = col
    return salida


def _pct(a: float, b: float) -> float | None:
    return round((a / b - 1) * 100, 2) if b else None


def fila_tabla(valor: dict, cierres: pd.Series | None) -> dict:
    base = {"simbolo": valor["simbolo"], "nombre": valor["nombre"], "tipo": valor["tipo"], "moneda": valor["moneda"],
            "bolsa": valor["bolsa"], "tambien": valor["tambien"], "origen": valor["origen"],
            "precio": None, "cambio_pct": None, "vs_media_50": None, "vs_media_200": None, "rsi": None, "fecha": None}
    if cierres is None or len(cierres) == 0:
        return base
    precio = float(cierres.iloc[-1])
    base["precio"] = round(precio, 4)
    base["fecha"] = cierres.index[-1].strftime("%Y-%m-%d")
    if len(cierres) >= 2:
        base["cambio_pct"] = _pct(precio, float(cierres.iloc[-2]))
    if len(cierres) >= 50:
        base["vs_media_50"] = _pct(precio, float(ind.media(cierres, 50).iloc[-1]))
    if len(cierres) >= 200:
        base["vs_media_200"] = _pct(precio, float(ind.media(cierres, 200).iloc[-1]))
    if len(cierres) >= 15:
        r = ind.rsi(cierres).iloc[-1]
        base["rsi"] = None if pd.isna(r) else round(float(r), 1)
    return base


_tabla: tuple[float, tuple, dict[str, pd.Series]] | None = None
_candado_tabla = threading.Lock()


def tabla(bajar=None, ahora: datetime | None = None) -> dict:
    global _tabla
    bajar = bajar or descargar_cierres
    valores = listar()
    simbolos = tuple(v["simbolo"] for v in valores)
    with _candado_tabla:
        if not simbolos:
            cierres = {}
        elif _tabla and _tabla[1] == simbolos and time.monotonic() - _tabla[0] < VIGENCIA_PRECIOS:
            cierres = _tabla[2]
        else:
            cierres = bajar(list(simbolos))
            _tabla = (time.monotonic(), simbolos, cierres)
    filas = [fila_tabla(v, cierres.get(v["simbolo"])) for v in valores]
    return {"filas": filas, "total": len(filas), "sin_dato": sum(1 for f in filas if f["precio"] is None),
            "consultado": (ahora or datetime.now(MADRID)).isoformat(), "fuente": FUENTE}


def olvidar_tabla() -> None:
    global _tabla
    with _candado_tabla:
        _tabla = None


# ---------------------------------------------------------------- próximas fechas de resultados

_resultados: dict[str, tuple[float, str | None]] = {}


def _fecha_resultados(simbolo: str) -> str | None:
    info = yf.Ticker(simbolo).info or {}
    for clave in ("earningsTimestampStart", "earningsTimestamp"):
        ts = info.get(clave)
        if isinstance(ts, (int, float)) and ts > 0:
            dia = datetime.fromtimestamp(ts, MADRID).date()
            if dia >= datetime.now(MADRID).date():
                return dia.isoformat()
    return None


def resultados(consultar=None) -> dict:
    consultar = consultar or _fecha_resultados
    """Próxima fecha de resultados de cada acción de la lista (los fondos no presentan resultados)."""
    acciones = [v["simbolo"] for v in listar() if v["tipo"] == "accion"]
    fechas: dict[str, str | None] = {}
    incompleto = False
    pendientes = []
    for s in acciones:
        visto = _resultados.get(s)
        if visto and time.monotonic() - visto[0] < VIGENCIA_RESULTADOS:
            fechas[s] = visto[1]
        else:
            pendientes.append(s)

    def una(s: str):
        nonlocal incompleto
        if incompleto:
            return
        try:
            f = consultar(s)
        except YFRateLimitError:
            incompleto = True
            return
        except Exception:
            f = None
        _resultados[s] = (time.monotonic(), f)
        fechas[s] = f

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(una, pendientes))
    return {"fechas": fechas, "incompleto": incompleto, "fuente": FUENTE}
