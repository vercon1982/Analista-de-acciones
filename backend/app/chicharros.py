"""Chicharros: acciones pequeñas de EE. UU. con un catalizador oficial a corto plazo (1 a 20 días) y sus trampas a la vista.

Todo el cálculo es Python, sin IA. Reglas del proyecto (README, apartado Criterios): capitalización de 20 a 500 M, volumen al menos 3 veces el normal,
negociación diaria de más de 1 M y catalizador comprobable en fuente oficial (la SEC). POTENCIAL y PELIGRO van por separado,
de 1 a 10. Una trampa grave manda la empresa a "Descartadas" con su motivo. Máximo 5 resultados.
Los umbrales son puntos de partida sin probar.
"""
import json
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import yfinance as yf
from yfinance import EquityQuery
from yfinance.exceptions import YFRateLimitError

from app import indicadores as ind
from app import radar, sec
from app.precios import FalloFuente, SinCupo
from app.radar import Cancelado, FalloRadar, Ocupado, Trabajo, _comprobar, _num, fmt

RUTA = Path(__file__).resolve().parents[2] / "datos" / "chicharros.db"
MADRID = radar.MADRID
FUENTE = "Yahoo Finance (yfinance) para el buscador, precios, caja y horquilla; SEC (EDGAR) para catalizadores y trampas"

# Filtros iniciales (README, apartado Criterios): puntos de partida, no probados.
MIN_CAPITALIZACION = 20_000_000
MAX_CAPITALIZACION = 500_000_000
VOLUMEN_RELATIVO_MIN = 3.0
MIN_NEGOCIADO = 1_000_000  # dólares negociados en el día
MIN_PRECIO = 0.1
MIN_VOLUMEN_MEDIO = 50_000
MAX_UNIVERSO = 1500
CANDIDATAS = 25
MAX_RESULTADOS = 5
POTENCIAL_MIN = 5
PELIGRO_MAX = 7
HORIZONTE = "1 a 20 días"
DIAS_CATALIZADOR = 10
INDICE = "^RUT"  # Russell 2000: empresas pequeñas de EE. UU.
BOLSAS_OTC = {"PNK", "OQB", "OQX", "OEM", "OTC"}
VERSION = 1

FUERTES = {"2.02": ("resultados", "Resultados"), "1.01": ("acuerdo", "Acuerdo importante"),
           "2.01": ("compra_venta", "Compra o venta de activos"), "5.01": ("cambio_control", "Cambio de control")}
DEBILES = {"8.01": ("otros", "Otros hechos"), "7.01": ("informacion", "Información a inversores")}
OFERTAS_GRAVES = {"424B1", "424B2", "424B4", "424B5", "424B7", "424B8"}
OFERTAS_AVISO = {"424B3", "S-1", "S-1/A", "S-3", "S-3/A", "F-1", "F-1/A", "F-3", "F-3/A"}
NOMBRES_CATALIZADOR = {"resultados": "Resultados", "acuerdo": "Acuerdo importante", "compra_venta": "Compra o venta de activos",
                       "cambio_control": "Cambio de control", "otros": "Otros hechos", "informacion": "Información a inversores"}


# --- 1. Universo y primer filtro -------------------------------------------------------------------

def universo_yahoo() -> list[dict]:
    consulta = EquityQuery("and", [
        EquityQuery("eq", ["region", "us"]),
        EquityQuery("btwn", ["intradaymarketcap", MIN_CAPITALIZACION, MAX_CAPITALIZACION]),
        EquityQuery("gt", ["avgdailyvol3m", MIN_VOLUMEN_MEDIO]),
        EquityQuery("gt", ["intradayprice", MIN_PRECIO]),
    ])
    salida: list[dict] = []
    try:
        for desde in range(0, MAX_UNIVERSO, 250):
            lote = yf.screen(consulta, sortField="dayvolume", sortAsc=False, size=250, offset=desde).get("quotes") or []
            salida += lote
            if len(lote) < 250:
                break
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    return salida


def volumen_relativo(q: dict) -> float | None:
    v, medio = _num(q.get("regularMarketVolume")), _num(q.get("averageDailyVolume3Month"))
    return v / medio if v is not None and medio else None


def primer_filtro(quotes: list[dict]) -> list[dict]:
    """Las que cumplen capitalización, volumen al menos 3 veces el normal y negociación diaria. De más a menos volumen relativo."""
    pasan = []
    for q in quotes:
        simbolo, precio, cap = q.get("symbol"), _num(q.get("regularMarketPrice")), _num(q.get("marketCap"))
        rel, vol = volumen_relativo(q), _num(q.get("regularMarketVolume"))
        if (not simbolo or "." in simbolo or q.get("quoteType") != "EQUITY" or q.get("exchange") in BOLSAS_OTC
                or not precio or precio < MIN_PRECIO or cap is None or not MIN_CAPITALIZACION <= cap <= MAX_CAPITALIZACION
                or rel is None or rel < VOLUMEN_RELATIVO_MIN or vol is None or vol * precio < MIN_NEGOCIADO):
            continue
        pasan.append({**q, "volumen_relativo": rel, "negociado": vol * precio})
    pasan.sort(key=lambda q: q["volumen_relativo"], reverse=True)
    return pasan


def descargar_historias(simbolos: list[str]) -> dict[str, pd.DataFrame]:
    """Seis meses de velas diarias de todos a la vez."""
    try:
        bruto = yf.download(simbolos, period="6mo", interval="1d", auto_adjust=False, group_by="ticker",
                            threads=True, progress=False)
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    salida: dict[str, pd.DataFrame] = {}
    if bruto is None or bruto.empty:
        return salida
    columnas = ["Open", "High", "Low", "Close", "Volume"]
    for s in simbolos:
        try:
            df = bruto[s]
        except KeyError:
            continue
        if any(c not in df.columns for c in columnas):
            continue
        df = df[columnas].dropna(subset=["Open", "High", "Low", "Close"])
        if len(df) >= 25:
            df.index = pd.DatetimeIndex(df.index).tz_localize(None).normalize()
            salida[s] = df
    return salida


def datos_candidata(simbolo: str, hoy: date) -> dict:
    """Documentos de la SEC y cifras de Yahoo. Lo que no responda queda vacío, sin inventar nada."""
    limitado = False
    filings, error_sec = None, None
    try:
        filings = sec.recientes(simbolo, (hoy - timedelta(days=365)).isoformat())
    except sec.SinCorreo:
        error_sec = "falta el correo de la SEC (se pone en Ajustes)"
    except sec.FalloSEC:
        error_sec = "la SEC no ha respondido"
    t = yf.Ticker(simbolo)
    info, splits = None, []
    try:
        info = t.info
    except YFRateLimitError:
        limitado = True
    except Exception:
        pass
    try:
        for fecha, valor in t.splits.items():
            splits.append({"fecha": pd.Timestamp(fecha).date().isoformat(), "valor": float(valor)})
    except YFRateLimitError:
        limitado = True
    except Exception:
        pass
    return {"filings": filings, "error_sec": error_sec, "info": info, "splits": splits, "limitado": limitado}


# --- 2. Catalizador oficial y trampas -------------------------------------------------------------------

def _dias(fecha: str, hoy: date) -> int:
    return (hoy - date.fromisoformat(fecha)).days


def _dd_mm(fecha: str) -> str:
    return f"{fecha[8:10]}/{fecha[5:7]}"


def catalizadores(filings: list[dict], hoy: date) -> list[dict]:
    """Documentos oficiales recientes que pueden mover el precio. No se lee su contenido: se enseña el enlace."""
    salida = []
    for d in filings:
        if d["formulario"] not in ("8-K", "6-K") or _dias(d["fecha"], hoy) > DIAS_CATALIZADOR:
            continue
        fuerte = [FUERTES[a] for a in d["apartados"] if a in FUERTES]
        debil = [DEBILES[a] for a in d["apartados"] if a in DEBILES]
        if fuerte:
            tipo, nombre = fuerte[0]
            fuerza = 2
        elif debil:
            tipo, nombre = debil[0]
            fuerza = 1
        elif d["formulario"] == "6-K":
            tipo, nombre, fuerza = "otros", "Hecho relevante (empresa extranjera)", 1
        else:
            continue
        salida.append({"fecha": d["fecha"], "formulario": d["formulario"], "tipo": tipo, "texto": nombre,
                       "fuerza": fuerza, "url": d["url"]})
    salida.sort(key=lambda c: c["fecha"], reverse=True)  # más reciente primero
    salida.sort(key=lambda c: -c["fuerza"])  # y los fuertes por delante (el orden anterior se mantiene)
    return salida


def _trampa(id_: str, nombre: str, gravedad: str, texto: str, fuente: str, url: str | None = None) -> dict:
    return {"id": id_, "nombre": nombre, "gravedad": gravedad, "texto": texto, "fuente": fuente, "url": url}


def evaluar_trampas(filings: list[dict], info: dict | None, splits: list[dict], precio: float, cambio_5d: float | None,
                    hay_catalizador: bool, hoy: date) -> tuple[list[dict], list[str]]:
    """Las trampas del proyecto, cada una con su cifra y su fuente. Devuelve (trampas, datos que faltan)."""
    trampas: list[dict] = []
    faltan: list[str] = []
    info = info or {}

    # Ampliaciones de capital
    graves = [d for d in filings if d["formulario"] in OFERTAS_GRAVES and _dias(d["fecha"], hoy) <= 30]
    privadas = [d for d in filings if d["formulario"] == "8-K" and "3.02" in d["apartados"] and _dias(d["fecha"], hoy) <= 30]
    registro = [d for d in filings if d["formulario"] in OFERTAS_AVISO and _dias(d["fecha"], hoy) <= 90]
    if graves or privadas:
        d = (graves or privadas)[0]
        que = f"folleto {d['formulario']}" if graves else "8-K con venta de acciones sin registrar (apartado 3.02)"
        trampas.append(_trampa("ampliacion", "Ampliación de capital", "grave",
                               f"En los últimos 30 días la empresa ha presentado un {que} el {_dd_mm(d['fecha'])}. Emitir acciones nuevas diluye al accionista y suele frenar el precio.",
                               f"SEC, {d['formulario']} del {d['fecha']}", d["url"]))
    elif registro:
        d = registro[0]
        trampas.append(_trampa("ampliacion", "Ampliación de capital", "aviso",
                               f"Registró un {d['formulario']} el {_dd_mm(d['fecha'])}: es el paso previo habitual para emitir acciones nuevas.",
                               f"SEC, {d['formulario']} del {d['fecha']}", d["url"]))

    # Warrants o convertibles (indicio: el contenido hay que leerlo en el documento)
    veh = [d for d in filings if d["formulario"] == "8-K" and ({"3.02", "2.03"} & set(d["apartados"])) and _dias(d["fecha"], hoy) <= 90]
    if veh:
        d = veh[0]
        trampas.append(_trampa("warrants", "Posibles warrants o convertibles", "aviso",
                               f"8-K del {_dd_mm(d['fecha'])} con venta de acciones sin registrar o nueva deuda: suelen incluir warrants o bonos convertibles que diluyen. Es un indicio; el detalle está en el documento.",
                               f"SEC, 8-K del {d['fecha']}", d["url"]))

    # Caja para menos de 6 meses
    caja, flujo = _num(info.get("totalCash")), _num(info.get("operatingCashflow"))
    if caja is None or flujo is None:
        faltan.append("Caja y flujo de caja operativo (Yahoo no los da)")
    elif flujo < 0:
        meses = caja / (-flujo / 12)
        if meses < 6:
            trampas.append(_trampa("caja", "Caja para menos de 6 meses", "grave" if meses < 3 else "aviso",
                                   f"Caja de {fmt(caja / 1e6, 1)} M y un consumo operativo de {fmt(-flujo / 1e6, 1)} M al año: le alcanza para unos {fmt(meses, 1)} meses. Si no cambia, tendrá que ampliar capital.",
                                   "Yahoo Finance (cifras de las cuentas)"))

    # Contrasplits
    for s in splits:
        if s["valor"] < 1 and _dias(s["fecha"], hoy) <= 365:
            trampas.append(_trampa("contrasplit", "Contrasplit reciente", "grave" if _dias(s["fecha"], hoy) <= 180 else "aviso",
                                   f"Agrupó sus acciones (1 por cada {fmt(1 / s['valor'], 0)}) el {_dd_mm(s['fecha'])}. Suele hacerse para evitar la exclusión de bolsa y muchas empresas siguen cayendo después.",
                                   "Yahoo Finance (historial de splits)"))
            break

    # Riesgo de exclusión
    aviso_ex = [d for d in filings if d["formulario"] == "8-K" and "3.01" in d["apartados"] and _dias(d["fecha"], hoy) <= 180]
    if aviso_ex:
        d = aviso_ex[0]
        trampas.append(_trampa("exclusion", "Riesgo de exclusión de bolsa", "grave",
                               f"8-K del {_dd_mm(d['fecha'])} con aviso de exclusión de bolsa o incumplimiento de requisitos de cotización.",
                               f"SEC, 8-K del {d['fecha']}", d["url"]))
    elif precio < 1:
        trampas.append(_trampa("exclusion", "Riesgo de exclusión de bolsa", "aviso",
                               f"Cotiza a {fmt(precio, 2)} $, por debajo de 1 $: las bolsas piden normalmente más de 1 $ y avisan a las que lo incumplen durante semanas.",
                               "Yahoo Finance (precio)"))

    # Promoción sin noticia oficial
    if not hay_catalizador and cambio_5d is not None and cambio_5d >= 30:
        trampas.append(_trampa("promocion", "Promoción sin noticia oficial", "grave",
                               f"Sube un {fmt(cambio_5d, 1)} % en 5 sesiones y no hay ningún documento oficial reciente que lo explique. Es un indicio, no una prueba, de promoción en redes o foros.",
                               "SEC (sin documentos) y Yahoo Finance (precio)"))

    # Horquilla
    bid, ask = _num(info.get("bid")), _num(info.get("ask"))
    if bid and ask and bid > 0 and ask >= bid and not (precio * 0.5 <= bid <= precio * 1.25 and precio * 0.8 <= ask <= precio * 2):
        faltan.append("Horquilla de compra y venta (Yahoo da una cotización que no encaja con el precio actual, así que no es fiable)")
    elif bid and ask and bid > 0 and ask >= bid:
        horquilla = (ask - bid) / ((ask + bid) / 2) * 100
        if horquilla > 3:
            trampas.append(_trampa("horquilla", "Horquilla ancha", "grave" if horquilla > 10 else "aviso",
                                   f"Entre el precio de compra ({fmt(bid, 3)}) y el de venta ({fmt(ask, 3)}) hay un {fmt(horquilla, 1)} %: entrar y salir cuesta ese porcentaje. Fuera de horario Yahoo puede dar cifras desfasadas.",
                                   "Yahoo Finance (compra y venta)"))
    else:
        faltan.append("Horquilla de compra y venta (Yahoo no la da)")

    # Dudas de auditoría
    cuentas = [d for d in filings if d["formulario"] == "8-K" and "4.02" in d["apartados"]]
    cambio = [d for d in filings if d["formulario"] == "8-K" and "4.01" in d["apartados"]]
    riesgo = _num(info.get("auditRisk"))
    if cuentas:
        d = cuentas[0]
        trampas.append(_trampa("auditoria", "Dudas de auditoría", "grave",
                               f"8-K del {_dd_mm(d['fecha'])} avisando de que unas cuentas anteriores ya no son fiables.", f"SEC, 8-K del {d['fecha']}", d["url"]))
    elif cambio:
        d = cambio[0]
        trampas.append(_trampa("auditoria", "Dudas de auditoría", "aviso",
                               f"Cambió de auditor (8-K del {_dd_mm(d['fecha'])}). No es malo por sí solo, pero conviene leer el motivo.", f"SEC, 8-K del {d['fecha']}", d["url"]))
    elif riesgo is not None and riesgo >= 8:
        trampas.append(_trampa("auditoria", "Dudas de auditoría", "aviso", f"Yahoo puntúa con {fmt(riesgo, 0)} sobre 10 su riesgo de auditoría.", "Yahoo Finance"))

    # Pocas acciones libres
    libres, total = _num(info.get("floatShares")), _num(info.get("sharesOutstanding"))
    if libres and total and (libres / total < 0.15 or libres < 2_000_000):
        trampas.append(_trampa("poco_flotante", "Pocas acciones libres", "aviso",
                               f"Solo {fmt(libres / 1e6, 2)} M de acciones están en manos del público ({fmt(libres / total * 100, 0)} % del total): con poco dinero el precio se mueve mucho y es más fácil de manipular.",
                               "Yahoo Finance"))
    return trampas, faltan


# --- 3. Potencial y peligro ---------------------------------------------------------------------------------

def _punto(etiqueta: str, puntos: float, maximo: float, texto: str) -> dict:
    return {"etiqueta": etiqueta, "puntos": puntos, "maximo": maximo, "texto": texto}


def potencial(cat: list[dict], rel: float, negociado: float, df: pd.DataFrame, cambio_5d: float | None) -> dict:
    detalle = []
    mejor = max((c["fuerza"] for c in cat), default=0)
    p = (3.0 if mejor == 2 else 1.5 if mejor == 1 else 0.0) + (1.0 if len(cat) >= 2 else 0.0)
    nombres = ", ".join(sorted({NOMBRES_CATALIZADOR[c["tipo"]].lower() for c in cat}))
    detalle.append(_punto("Catalizador", p, 4, f"{len(cat)} documento(s) oficial(es) en {DIAS_CATALIZADOR} días: {nombres}."))
    p = 3.0 if rel >= 10 else 2.0 if rel >= 5 else 1.0
    detalle.append(_punto("Volumen", p, 3, f"Se negocia {fmt(rel, 1)} veces el volumen normal."))
    cierre = df["Close"]
    m20 = float(ind.media(cierre, 20).iloc[-1])
    p = 0.0
    partes = []
    if cierre.iloc[-1] > m20:
        p += 1
        partes.append(f"el precio está sobre su media de 20 sesiones ({fmt(m20)})")
    if cambio_5d is not None and 0 <= cambio_5d < 25:
        p += 1
        partes.append(f"sube un {fmt(cambio_5d, 1)} % en 5 sesiones, sin estar desbocada")
    detalle.append(_punto("Momento", p, 2, (partes and "; ".join(partes).capitalize() + ".") or "Sin impulso a favor ahora mismo."))
    p = 1.0 if negociado >= 5_000_000 else 0.0
    detalle.append(_punto("Liquidez", p, 1, f"Se negocian {fmt(negociado / 1e6, 1)} M$ en el día" + ("." if p else ", poco para entrar y salir con comodidad.")))
    total = sum(d["puntos"] for d in detalle)
    if mejor == 1 and total > 6:
        detalle.append(_punto("Límite", 6 - total, 0, "Con solo un hecho relevante genérico (sin resultados, acuerdo, compra o cambio de control) el potencial no pasa de 6: hay que leer el documento para saber si es una noticia de verdad."))
        total = 6
    return {"puntos": max(1, min(10, round(total))), "detalle": detalle}


def peligro(trampas: list[dict], cap: float, atr_pct: float | None, cambio_5d: float | None) -> dict:
    detalle = [_punto("Base", 1, 1, "Una acción de este tamaño ya es arriesgada: puede perder la mitad de su valor en un día.")]
    graves = [t for t in trampas if t["gravedad"] == "grave"]
    avisos = [t for t in trampas if t["gravedad"] == "aviso"]
    if graves:
        detalle.append(_punto("Trampas graves", 3 * len(graves), 9, ", ".join(t["nombre"] for t in graves) + "."))
    if avisos:
        detalle.append(_punto("Avisos", 1.5 * len(avisos), 6, ", ".join(t["nombre"] for t in avisos) + "."))
    if cap < 50_000_000:
        detalle.append(_punto("Tamaño", 1, 1, f"Capitalización de solo {fmt(cap / 1e6, 0)} M."))
    if atr_pct is not None and atr_pct > 12:
        detalle.append(_punto("Volatilidad", 1, 1, f"Se mueve de media un {fmt(atr_pct, 1)} % al día."))
    if cambio_5d is not None and cambio_5d > 25:
        detalle.append(_punto("Subida reciente", 1, 1, f"Ya ha subido un {fmt(cambio_5d, 1)} % en 5 sesiones."))
    total = sum(d["puntos"] for d in detalle)
    return {"puntos": max(1, min(10, round(total))), "detalle": detalle}


def nivel_que_invalida(df: pd.DataFrame, precio: float) -> dict:
    atr = float(ind.atr(df["High"], df["Low"], df["Close"]).iloc[-1])
    minimo5 = float(df["Low"].iloc[-5:].min())
    por_atr = precio - atr
    if minimo5 < por_atr and minimo5 < precio * 0.995:
        return {"nivel": minimo5, "motivo": "mínimo de las últimas 5 sesiones"}
    return {"nivel": por_atr if por_atr < precio * 0.995 else precio - 1.5 * atr, "motivo": "1 ATR (rango diario medio) por debajo del precio"}


# --- 4. Evaluar una candidata ------------------------------------------------------------------------------

def evaluar(q: dict, datos: dict, df: pd.DataFrame | None, hoy: date) -> dict:
    """Devuelve {'destino': buena|trampa|sin_catalizador|sin_datos|bajo_minimo, ...}. Las descartadas llevan sus motivos."""
    info = datos.get("info") or {}
    base = {"simbolo": q["symbol"], "nombre": q.get("longName") or q.get("shortName") or q["symbol"],
            "precio": float(q["regularMarketPrice"]), "moneda": q.get("currency") or "USD"}
    if datos.get("filings") is None:
        motivo = (f"No se ha podido comprobar la fuente oficial: {datos['error_sec']}." if datos.get("error_sec")
                  else "La SEC no tiene esta empresa con ese código (por ejemplo, una extranjera sin presencia en EE. UU.), así que no hay catalizador oficial que comprobar.")
        return {**base, "destino": "sin_datos", "motivos": [motivo]}
    if df is None:
        return {**base, "destino": "sin_datos", "motivos": ["Yahoo no da el historial de precios necesario."]}

    precio = base["precio"]
    cierre = df["Close"]
    cambio_5d = float((cierre.iloc[-1] / cierre.iloc[-6] - 1) * 100) if len(cierre) > 5 and cierre.iloc[-6] > 0 else None
    cat = catalizadores(datos["filings"], hoy)
    trampas, faltan = evaluar_trampas(datos["filings"], info, datos.get("splits") or [], precio, cambio_5d, bool(cat), hoy)
    graves = [t for t in trampas if t["gravedad"] == "grave"]
    if graves:
        return {**base, "destino": "trampa", "motivos": [f"{t['nombre']}: {t['texto']}" for t in graves], "trampas": trampas}
    if not cat:
        return {**base, "destino": "sin_catalizador", "trampas": trampas,
                "motivos": [f"Sin catalizador oficial: ningún 8-K ni 6-K relevante en los últimos {DIAS_CATALIZADOR} días. Mucho volumen sin noticia comprobable puede ser solo ruido o promoción."]}

    cap = _num(q.get("marketCap")) or 0
    atr = float(ind.atr(df["High"], df["Low"], cierre).iloc[-1])
    pot = potencial(cat, q["volumen_relativo"], q["negociado"], df, cambio_5d)
    pel = peligro(trampas, cap, atr / precio * 100 if precio else None, cambio_5d)
    if pot["puntos"] < POTENCIAL_MIN or pel["puntos"] > PELIGRO_MAX:
        return {**base, "destino": "bajo_minimo", "potencial": pot["puntos"], "peligro": pel["puntos"]}
    return {**base, "destino": "buena", "sector": radar.SECTORES_ES.get(info.get("sector"), info.get("sector")),
            "capitalizacion": cap, "volumen_relativo": q["volumen_relativo"], "negociado": q["negociado"], "cambio_5d": cambio_5d,
            "potencial": pot, "peligro": pel, "catalizadores": cat, "trampas": trampas, "invalida": nivel_que_invalida(df, precio),
            "horizonte": HORIZONTE, "datos_que_faltan": faltan,
            "senales": [{"tipo": t, "texto": NOMBRES_CATALIZADOR[t]} for t in sorted({c["tipo"] for c in cat})]}


# --- 5. Guardado: cada búsqueda se guarda y no se edita --------------------------------------------------------

def _abrir() -> sqlite3.Connection:
    RUTA.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(RUTA)
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE IF NOT EXISTS busquedas (
            id INTEGER PRIMARY KEY AUTOINCREMENT, creado TEXT NOT NULL, version INTEGER NOT NULL, resumen TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS senales (
            id INTEGER PRIMARY KEY AUTOINCREMENT, busqueda INTEGER NOT NULL REFERENCES busquedas(id),
            simbolo TEXT NOT NULL, nombre TEXT, creado TEXT NOT NULL, precio REAL NOT NULL, moneda TEXT,
            nota INTEGER NOT NULL, horizonte TEXT NOT NULL, contenido TEXT NOT NULL);
        CREATE TRIGGER IF NOT EXISTS senales_no_se_editan BEFORE UPDATE ON senales
            BEGIN SELECT RAISE(ABORT, 'Las señales guardadas no se editan'); END;
        CREATE TRIGGER IF NOT EXISTS senales_no_se_borran BEFORE DELETE ON senales
            BEGIN SELECT RAISE(ABORT, 'Las señales guardadas no se borran'); END;
        CREATE TRIGGER IF NOT EXISTS busquedas_no_se_editan BEFORE UPDATE ON busquedas
            BEGIN SELECT RAISE(ABORT, 'Las búsquedas guardadas no se editan'); END;
        CREATE TRIGGER IF NOT EXISTS busquedas_no_se_borran BEFORE DELETE ON busquedas
            BEGIN SELECT RAISE(ABORT, 'Las búsquedas guardadas no se borran'); END;
    """)
    return c


def guardar(resumen: dict, resultados: list[dict], ahora: datetime) -> int:
    creado = ahora.isoformat()
    with closing(_abrir()) as c, c:
        id_ = c.execute("INSERT INTO busquedas (creado, version, resumen) VALUES (?, ?, ?)",
                        (creado, VERSION, json.dumps(resumen, ensure_ascii=False))).lastrowid
        for r in resultados:
            c.execute("INSERT INTO senales (busqueda, simbolo, nombre, creado, precio, moneda, nota, horizonte, contenido) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (id_, r["simbolo"], r["nombre"], creado, r["precio"], r["moneda"], r["potencial"]["puntos"], r["horizonte"],
                       json.dumps(r, ensure_ascii=False)))
    return id_


def ultima() -> dict | None:
    with closing(_abrir()) as c:
        b = c.execute("SELECT * FROM busquedas ORDER BY id DESC LIMIT 1").fetchone()
        if b is None:
            return None
        filas = c.execute("SELECT contenido FROM senales WHERE busqueda = ? ORDER BY nota DESC, id", (b["id"],)).fetchall()
    resultados = sorted((json.loads(f["contenido"]) for f in filas),
                        key=lambda r: r["potencial"]["puntos"] - r["peligro"]["puntos"] / 2, reverse=True)
    return {"id": b["id"], "creado": b["creado"], **json.loads(b["resumen"]), "resultados": resultados}


def senales_guardadas() -> list[dict]:
    """Con la misma forma que las del Radar, para que el Historial las mida con el mismo código."""
    with closing(_abrir()) as c:
        filas = c.execute("SELECT id, busqueda, simbolo, nombre, creado, precio, moneda, nota, contenido FROM senales ORDER BY id").fetchall()
    salida = []
    for f in filas:
        cont = json.loads(f["contenido"])
        salida.append({"id": f["id"], "busqueda": f["busqueda"], "simbolo": f["simbolo"], "nombre": f["nombre"], "creado": f["creado"],
                       "precio": f["precio"], "moneda": f["moneda"], "nota": f["nota"],
                       "tipos": sorted({s["tipo"] for s in cont.get("senales", [])}), "invalida": cont.get("invalida")})
    return salida


# --- 6. La búsqueda completa, como trabajo que se puede cancelar ------------------------------------------

def buscar(t: Trabajo, universo=universo_yahoo, historias=descargar_historias, candidata=datos_candidata,
           ahora: datetime | None = None) -> None:
    try:
        ahora = ahora or datetime.now(MADRID)
        hoy = ahora.date()
        t.fase = "universo"
        quotes = universo()
        _comprobar(t)
        pasan = primer_filtro(quotes)
        if not pasan:
            raise FalloRadar("Ninguna acción pequeña cumple ahora los filtros (volumen al menos 3 veces el normal y más de 1 M$ negociado). "
                             "Es normal fuera del horario de mercado o en días tranquilos.")
        elegidas = pasan[:CANDIDATAS]

        t.fase, t.total = "historiales", len(elegidas)
        hist = historias([q["symbol"] for q in elegidas])
        _comprobar(t)

        t.fase, t.total, t.hechas = "analisis", len(elegidas), 0
        limitado = False

        def una(q):
            nonlocal limitado
            _comprobar(t)
            datos = candidata(q["symbol"], hoy)
            limitado = limitado or bool(datos.get("limitado"))
            t.hechas += 1
            return evaluar(q, datos, hist.get(q["symbol"]), hoy), datos

        with ThreadPoolExecutor(max_workers=4) as pool:
            evaluadas = list(pool.map(una, elegidas))
        _comprobar(t)

        if all(d.get("error_sec") for _, d in evaluadas):
            raise FalloRadar("No se ha podido consultar la SEC, que es la fuente oficial de los catalizadores. Comprueba el correo de la SEC en Ajustes y vuelve a intentarlo.")

        res = [e for e, _ in evaluadas]
        buenas = sorted((e for e in res if e["destino"] == "buena"),
                        key=lambda e: e["potencial"]["puntos"] - e["peligro"]["puntos"] / 2, reverse=True)[:MAX_RESULTADOS]
        descartadas = [{"simbolo": e["simbolo"], "nombre": e["nombre"], "precio": e["precio"], "moneda": e["moneda"],
                        "tipo": e["destino"], "motivos": e["motivos"]} for e in res if e["destino"] in ("trampa", "sin_catalizador", "sin_datos")]
        orden = {"trampa": 0, "sin_datos": 1, "sin_catalizador": 2}
        descartadas.sort(key=lambda d: orden[d["tipo"]])
        resumen = {"universo": len(quotes), "pasan_filtro": len(pasan), "candidatas": len(elegidas),
                   "con_catalizador": sum(1 for e in res if e["destino"] in ("buena", "bajo_minimo")),
                   "bajo_minimo": sum(1 for e in res if e["destino"] == "bajo_minimo"), "descartadas": descartadas,
                   "minimos": {"potencial": POTENCIAL_MIN, "peligro": PELIGRO_MAX}, "fuente": FUENTE,
                   "aviso": "Yahoo ha limitado algunas consultas: puede faltar algún dato." if limitado else None}
        t.busqueda = guardar(resumen, buenas, ahora)
        t.fase = "listo"
    except Cancelado:
        t.fase = "cancelado"
    except SinCupo:
        t.fase, t.motivo = "error", "cupo"
        t.mensaje = "Yahoo Finance ha limitado las consultas por un rato. Espera unos minutos y vuelve a intentarlo."
    except FalloFuente:
        t.fase = "error"
        t.mensaje = "No se ha podido consultar Yahoo Finance (su buscador de empresas no es oficial y puede fallar). Prueba dentro de un momento."
    except FalloRadar as e:
        t.fase, t.mensaje = "error", str(e)
    except Exception:
        t.fase, t.mensaje = "error", "Ha fallado algo inesperado en la búsqueda. Vuelve a intentarlo."


_trabajos: dict[str, Trabajo] = {}
_candado = threading.Lock()


def lanzar() -> Trabajo:
    with _candado:
        for t in _trabajos.values():
            if t.fase in ("universo", "historiales", "analisis") and not t.cancelar.is_set():
                raise Ocupado
        _trabajos.clear()
        t = Trabajo()
        _trabajos[t.id] = t
    threading.Thread(target=buscar, args=(t,), daemon=True).start()
    return t


def trabajo(id_: str) -> Trabajo | None:
    return _trabajos.get(id_)


def cancelar(t: Trabajo) -> None:
    t.cancelar.set()
