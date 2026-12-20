"""Radar: empresas líquidas de EE. UU. con señales a favor de subida a 2-12 semanas.

Todo se calcula aquí, sin IA. Los filtros y los pesos son puntos de partida sin probar (ver el apartado Criterios del README):
el Historial dirá con el tiempo si aciertan. Cada búsqueda se guarda sin poder editarse después.
"""
import json
import math
import re
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf
from yfinance import EquityQuery
from yfinance.exceptions import YFRateLimitError

from app import indicadores as ind
from app import sec
from app.precios import PATRON_TICKER, FalloFuente, SinCupo

RUTA = Path(__file__).resolve().parents[2] / "datos" / "radar.db"
RUTA_ES = Path(__file__).resolve().parents[2] / "datos" / "radar_es.db"
MADRID = ZoneInfo("Europe/Madrid")
FUENTE = "Yahoo Finance (yfinance) para precios, buscador de empresas, resultados y estimaciones; SEC para compras de directivos"

# Filtros iniciales (README, apartado Criterios): puntos de partida, no probados.
MIN_CAPITALIZACION = 1_000_000_000
MIN_VOLUMEN_MEDIO = 500_000
MIN_PRECIO = 5
DIAS_RESULTADOS = 5
MAX_UNIVERSO = 2500
PRESELECCION = 40
FINALISTAS = 12
MAX_RESULTADOS = 5
NOTA_MINIMA = 60
HORIZONTE = "2 a 12 semanas"
PESOS = {"tecnico": 35, "catalizador": 25, "fundamental": 25, "sector_mercado": 15, "version": 1}

SESIONES_3M = 63
SESIONES_HISTORIA = 210  # lo mínimo para la media de 200 sesiones y su pendiente

SECTORES = {"Technology": "XLK", "Healthcare": "XLV", "Financial Services": "XLF", "Consumer Cyclical": "XLY",
            "Communication Services": "XLC", "Consumer Defensive": "XLP", "Industrials": "XLI", "Energy": "XLE",
            "Utilities": "XLU", "Real Estate": "XLRE", "Basic Materials": "XLB"}
SECTORES_ES = {"Technology": "Tecnología", "Healthcare": "Salud", "Financial Services": "Servicios financieros",
               "Consumer Cyclical": "Consumo cíclico", "Communication Services": "Comunicaciones",
               "Consumer Defensive": "Consumo básico", "Industrials": "Industriales", "Energy": "Energía",
               "Utilities": "Servicios públicos", "Real Estate": "Inmobiliario", "Basic Materials": "Materiales básicos"}
INDICE = "^GSPC"
REFERENCIAS = [INDICE, *SECTORES.values()]

# Bolsa de Madrid: sin fondos sectoriales, así que el sector se compara con la mediana de sus compañeras de la lista.
INDICE_ES = "^IBEX"
MIN_NEGOCIADO_ES = 2_000_000  # euros negociados al día de media (en vez de acciones y precio mínimo)
MIN_COMPANERAS = 2
PATRON_ES = re.compile(r"^[A-Z0-9]{1,6}\.MC$")
FUENTE_ES = ("Yahoo Finance (yfinance) para precios, buscador de empresas, resultados y estimaciones. "
             "En España no hay fuente de compras de directivos: esa parte queda sin dato")
MERCADOS = {"us": {"nombre": "EE. UU.", "indice": INDICE, "nombre_indice": "S&P 500"},
            "es": {"nombre": "España (Bolsa de Madrid)", "indice": INDICE_ES, "nombre_indice": "IBEX 35"}}


class FalloRadar(Exception):
    """El mensaje está escrito para enseñárselo al usuario."""


class Cancelado(Exception):
    pass


def _num(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def fmt(x, dec: int = 2, sufijo: str = "", signo: bool = False) -> str:
    """Formato español: 1.234,56."""
    if x is None:
        return "Sin dato"
    t = f"{x:+,.{dec}f}" if signo else f"{x:,.{dec}f}"
    return t.replace(",", "_").replace(".", ",").replace("_", ".").replace("-", "−") + sufijo


def _cambio(c: pd.Series, sesiones: int) -> float | None:
    if len(c) <= sesiones or c.iloc[-1 - sesiones] <= 0:
        return None
    return float((c.iloc[-1] / c.iloc[-1 - sesiones] - 1) * 100)


# --- 1. Universo y primer filtro -------------------------------------------------------------------

def universo_yahoo() -> list[dict]:
    consulta = EquityQuery("and", [
        EquityQuery("eq", ["region", "us"]),
        EquityQuery("gt", ["intradaymarketcap", MIN_CAPITALIZACION]),
        EquityQuery("gt", ["avgdailyvol3m", MIN_VOLUMEN_MEDIO]),
        EquityQuery("gt", ["intradayprice", MIN_PRECIO]),
    ])
    salida: list[dict] = []
    try:
        for desde in range(0, MAX_UNIVERSO, 250):
            lote = yf.screen(consulta, sortField="intradaymarketcap", sortAsc=False, size=250, offset=desde).get("quotes") or []
            salida += lote
            if len(lote) < 250:
                break
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    return salida


def universo_es() -> list[dict]:
    """Empresas de la Bolsa de Madrid de más de 1.000 M, cada una con su sector (una consulta por sector)."""
    def por_sector(sector: str) -> list[dict]:
        consulta = EquityQuery("and", [EquityQuery("eq", ["exchange", "MCE"]),
                                       EquityQuery("gt", ["intradaymarketcap", MIN_CAPITALIZACION]),
                                       EquityQuery("eq", ["sector", sector])])
        lote = yf.screen(consulta, sortField="intradaymarketcap", sortAsc=False, size=250).get("quotes") or []
        return [{**q, "sector": sector} for q in lote]
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            return [q for lote in pool.map(por_sector, SECTORES) for q in lote]
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e


def _fecha_resultados(q: dict) -> tuple[datetime | None, bool | None]:
    ts = _num(q.get("earningsTimestampStart") or q.get("earningsTimestamp"))
    if ts is None:
        return None, None
    return datetime.fromtimestamp(ts, MADRID), q.get("isEarningsDateEstimate")


def primer_filtro(quotes: list[dict], ahora: datetime, mercado: str = "us") -> tuple[list[dict], list[dict]]:
    """Capitalización, liquidez y precio sobre las medias de 50 y 200. Aparta las que presentan resultados en menos de 5 días.

    En Madrid solo entran códigos .MC (sin los de Latibex, que empiezan por X) y la liquidez se mide en euros al día.
    """
    pasan, apartadas = [], []
    limite = ahora + timedelta(days=DIAS_RESULTADOS)
    es = mercado == "es"
    for q in quotes:
        simbolo = str(q.get("symbol") or "")
        if q.get("quoteType") != "EQUITY":
            continue
        if es:
            if not PATRON_ES.fullmatch(simbolo) or simbolo.startswith("X"):
                continue
        elif "." in simbolo or not PATRON_TICKER.fullmatch(simbolo):
            continue
        precio, m50, m200 = (_num(q.get(k)) for k in ("regularMarketPrice", "fiftyDayAverage", "twoHundredDayAverage"))
        cap, vol = _num(q.get("marketCap")), _num(q.get("averageDailyVolume3Month"))
        if None in (precio, m50, m200, cap, vol) or not (precio > m50 > 0 and precio > m200 > 0):
            continue
        if es:
            if cap < MIN_CAPITALIZACION or vol * precio < MIN_NEGOCIADO_ES:
                continue
        elif cap < MIN_CAPITALIZACION or vol < MIN_VOLUMEN_MEDIO or precio < MIN_PRECIO:
            continue
        fecha, _ = _fecha_resultados(q)
        if fecha is not None and ahora <= fecha <= limite:
            apartadas.append({"simbolo": simbolo, "nombre": q.get("longName") or q.get("shortName"),
                              "fecha_resultados": fecha.date().isoformat()})
            continue
        pasan.append(q)
    return pasan, apartadas


def preseleccionar(pasan: list[dict]) -> list[dict]:
    """Unas 40 para mirar con detalle: las más cerca de máximos con volumen y las que retroceden a su media de 50."""
    def cercania(q):
        maximo = _num(q.get("fiftyTwoWeekHigh"))
        return q["regularMarketPrice"] / maximo if maximo else 0.0

    def volumen_relativo(q):
        base, hoy = _num(q.get("averageDailyVolume3Month")), _num(q.get("regularMarketVolume"))
        return min(hoy / base, 3.0) if base and hoy else 0.0

    en_maximos = sorted(pasan, key=lambda q: cercania(q) + 0.1 * volumen_relativo(q), reverse=True)[:PRESELECCION * 5 // 8]
    retroceden = sorted((q for q in pasan if 0 <= q["regularMarketPrice"] / q["fiftyDayAverage"] - 1 <= 0.04
                         and q["regularMarketPrice"] / q["twoHundredDayAverage"] - 1 >= 0.03),
                        key=lambda q: q["regularMarketPrice"] / q["fiftyDayAverage"])[:PRESELECCION * 3 // 8]
    vistas, salida = set(), []
    for q in en_maximos + retroceden:
        if q["symbol"] not in vistas:
            vistas.add(q["symbol"])
            salida.append(q)
    return salida[:PRESELECCION]


# --- 2. Historial de precios -----------------------------------------------------------------------

def _limpiar(df: pd.DataFrame) -> pd.DataFrame | None:
    columnas = ["Open", "High", "Low", "Close", "Volume"]
    if df is None or any(c not in df.columns for c in columnas):
        return None
    df = df[columnas].dropna(subset=["Open", "High", "Low", "Close"])
    if len(df) < SESIONES_HISTORIA:
        return None
    df.index = pd.DatetimeIndex(df.index).tz_localize(None).normalize()
    return df


def descargar_historias(simbolos: list[str]) -> dict[str, pd.DataFrame]:
    """Un año de velas diarias de todos a la vez (una sola petición, no una por empresa)."""
    try:
        bruto = yf.download(simbolos, period="1y", interval="1d", auto_adjust=False, group_by="ticker",
                            threads=True, progress=False)
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    salida: dict[str, pd.DataFrame] = {}
    if bruto is None or bruto.empty:
        return salida
    for s in simbolos:
        try:
            df = _limpiar(bruto[s])
        except KeyError:
            continue
        if df is not None:
            salida[s] = df
    return salida


# --- 3. Puntuación ---------------------------------------------------------------------------------

def _ruptura(df: pd.DataFrame, precio: float) -> dict | None:
    """Cierre por encima del máximo de las 60 sesiones anteriores con volumen al menos 1,5 veces el normal, en las últimas 3 sesiones."""
    c, h, v = df["Close"], df["High"], df["Volume"]
    n = len(df)
    for k in (0, 1, 2):
        i = n - 1 - k
        nivel = float(h.iloc[i - 60:i].max())
        base = float(v.iloc[i - 20:i].mean())
        if base <= 0:
            continue
        relativo = float(v.iloc[i]) / base
        if c.iloc[i] > nivel and relativo >= 1.5 and precio > nivel:
            return {"nivel": nivel, "volumen_relativo": relativo, "hace": k}
    return None


def _retroceso(precio: float, soportes: list[float], m50: float, m200: float, rsi: float, atr: float) -> dict | None:
    """Precio a menos de 1 ATR por encima de un soporte o de su media de 50, con tendencia alcista y sin estar sobrecomprado."""
    if not m50 > m200 or not 35 <= rsi <= 60:
        return None
    niveles = [(s, "soporte") for s in soportes]
    if m50 < precio:
        niveles.append((m50, "media de 50 sesiones"))
    cercanos = [(precio - x, x, nombre) for x, nombre in niveles if 0 < precio - x <= atr]
    if not cercanos:
        return None
    distancia, nivel, nombre = min(cercanos)
    return {"nivel": nivel, "tipo": nombre, "distancia_pct": distancia / precio * 100}


def evaluar_tecnico(df: pd.DataFrame, cierre_indice: pd.Series, nombre_indice: str = "S&P 500") -> dict | None:
    """Máximo 35 puntos: tendencia 10, fuerza relativa 8, señal de entrada 12 y RSI sano 5."""
    if df is None or len(df) < SESIONES_HISTORIA:
        return None
    c, h, l = df["Close"], df["High"], df["Low"]
    precio = float(c.iloc[-1])
    m50s, m200s = ind.media(c, 50), ind.media(c, 200)
    m50, m200 = _num(m50s.iloc[-1]), _num(m200s.iloc[-1])
    atr, rsi = _num(ind.atr(h, l, c).iloc[-1]), _num(ind.rsi(c).iloc[-1])
    if None in (m50, m200, atr, rsi) or atr <= 0 or not (precio > m50 and precio > m200):
        return None
    fuerza = ind.fuerza_relativa(c, cierre_indice, 3)
    soportes, _ = ind.soportes_resistencias(h, l, precio, tolerancia=atr)

    sube50 = bool(m50 > m50s.iloc[-21])
    p_tendencia = 4 + (3 if m50 > m200 else 0) + (3 if sube50 else 0)
    p_fuerza = round(min(8.0, max(0.0, fuerza or 0.0) * 0.5), 1)
    ruptura, retroceso = _ruptura(df, precio), _retroceso(precio, soportes, m50, m200, rsi, atr)
    p_entrada = 12 if ruptura else 9 if retroceso else 0
    p_rsi = 5 if 45 <= rsi <= 70 else 2 if 70 < rsi <= 78 or 35 <= rsi < 45 else 0

    senales = []
    if ruptura:
        cuando = ("en la última sesión" if ruptura["hace"] == 0 else "hace 1 sesión" if ruptura["hace"] == 1
                  else f"hace {ruptura['hace']} sesiones")
        senales.append({"tipo": "ruptura", "texto": f"Ruptura con volumen: cerró por encima de {fmt(ruptura['nivel'])} "
                        f"(máximo de las 60 sesiones anteriores) {cuando}, con un volumen de {fmt(ruptura['volumen_relativo'], 1)} veces el normal."})
    if retroceso:
        senales.append({"tipo": "retroceso", "texto": f"Retroceso a {retroceso['tipo']}: el precio está un "
                        f"{fmt(retroceso['distancia_pct'], 1, ' %')} por encima de {fmt(retroceso['nivel'])}, con tendencia alcista y RSI de {fmt(rsi, 0)}."})

    # El nivel que invalida la idea debe estar al menos a 1 ATR del precio: más cerca, el ruido diario lo rompería sin querer.
    niveles = [*[(s, "soporte") for s in soportes], (m50, "media de 50 sesiones"), (m200, "media de 200 sesiones")]
    lejos = [(precio - x, x, n) for x, n in niveles if precio - x >= atr]
    _, nivel_inval, motivo_inval = min(lejos) if lejos else (0, precio - 2 * atr, "2 veces el rango diario medio (ATR) bajo el precio")
    detalle = [
        {"etiqueta": "Tendencia", "puntos": p_tendencia, "maximo": 10,
         "texto": f"Precio sobre las medias de 50 y 200 sesiones; la de 50 {'está' if m50 > m200 else 'no está'} sobre la de 200 y {'sube' if sube50 else 'no sube'}."},
        {"etiqueta": "Fuerza relativa", "puntos": p_fuerza, "maximo": 8,
         "texto": f"{fmt(fuerza, 1, ' puntos', signo=True)} frente al {nombre_indice} en 3 meses."},
        {"etiqueta": "Señal de entrada", "puntos": p_entrada, "maximo": 12,
         "texto": "Ruptura con volumen." if ruptura else "Retroceso a un nivel de apoyo." if retroceso else "Ni ruptura con volumen ni retroceso a soporte."},
        {"etiqueta": "RSI", "puntos": p_rsi, "maximo": 5, "texto": f"RSI de {fmt(rsi, 0)}."},
    ]
    return {"puntos": round(p_tendencia + p_fuerza + p_entrada + p_rsi, 1), "maximo": PESOS["tecnico"], "detalle": detalle,
            "senales": senales, "precio": precio, "fuerza_relativa_3m": fuerza,
            "invalida": {"nivel": float(nivel_inval), "motivo": motivo_inval}}


def evaluar_catalizador(extra: dict, directivos_disponibles: bool = True) -> dict:
    """Máximo 25 puntos: sorpresa en resultados 10, estimaciones al alza 8 y compras de directivos 7.

    Donde no hay fuente de compras de directivos (España), esa parte no cuenta y la nota se reescala sobre lo medible.
    """
    detalle, senales, puntos = [], [], 0.0

    s = extra.get("sorpresa")
    if s is None:
        detalle.append({"etiqueta": "Resultados", "puntos": 0, "maximo": 10, "texto": "Sin dato de la sorpresa del último trimestre."})
    else:
        p = 10 if s >= 0.10 else 7 if s >= 0.05 else 0
        puntos += p
        detalle.append({"etiqueta": "Resultados", "puntos": p, "maximo": 10,
                        "texto": f"Beneficio por acción del último trimestre {fmt(s * 100, 1, ' %', signo=True)} sobre lo previsto."})
        if p:
            senales.append({"tipo": "resultados", "texto": f"Sorpresa en resultados: el beneficio por acción superó lo previsto en un {fmt(s * 100, 1, ' %')}."})

    r = extra.get("revisiones")
    if r is None:
        detalle.append({"etiqueta": "Estimaciones", "puntos": 0, "maximo": 8, "texto": "Sin dato de revisiones de estimaciones."})
    else:
        neto = r["suben"] - r["bajan"]
        p = 8 if neto >= 6 else 5 if neto >= 3 else 0
        puntos += p
        detalle.append({"etiqueta": "Estimaciones", "puntos": p, "maximo": 8,
                        "texto": f"Revisiones de beneficio en 30 días: {r['suben']} al alza y {r['bajan']} a la baja."})
        if p:
            senales.append({"tipo": "estimaciones", "texto": f"Estimaciones al alza: en 30 días, {r['suben']} revisiones al alza y {r['bajan']} a la baja."})

    d = extra.get("directivos")
    if not directivos_disponibles:
        puntos = puntos * PESOS["catalizador"] / 18
        detalle.append({"etiqueta": "Directivos", "puntos": 0, "maximo": 0,
                        "texto": "Sin dato: no hay fuente de compras de directivos en España. Esta parte no cuenta y la nota del catalizador se reescala sobre lo que sí se mide."})
    elif d is None:
        detalle.append({"etiqueta": "Directivos", "puntos": 0, "maximo": 7, "texto": "Sin dato de compras de directivos."})
    else:
        p = 0 if not d else 7 if len(d) >= 2 else 4
        puntos += p
        importe = sum(x["acciones"] * x["precio"] for x in d if x["precio"])
        detalle.append({"etiqueta": "Directivos", "puntos": p, "maximo": 7,
                        "texto": (f"{len(d)} compra(s) en bolsa en 90 días" + (f", por unos {fmt(importe, 0, ' $')}" if importe else "") + ".")
                        if d else "Ninguna compra en bolsa en 90 días."})
        if p:
            quien = ", ".join(sorted({x["cargo"] or "directivo" for x in d}))
            senales.append({"tipo": "directivos", "texto": f"Compras de directivos: {len(d)} compra(s) en bolsa en 90 días ({quien})."})
    return {"puntos": round(puntos, 1), "maximo": PESOS["catalizador"], "detalle": detalle, "senales": senales}


def evaluar_fundamental(info: dict | None) -> dict:
    """Máximo 25 puntos: ventas, rentabilidad, deuda y caja libre. Lo que no se puede medir no cuenta y se reescala."""
    if not info:
        return {"puntos": 0.0, "maximo": PESOS["fundamental"], "sin_dato": True,
                "detalle": [{"etiqueta": "Fundamentales", "puntos": 0, "maximo": 25, "texto": "Sin dato: Yahoo no ha respondido."}]}
    partes: list[tuple[str, float, int, str]] = []
    crec = _num(info.get("revenueGrowth"))
    if crec is not None:
        crec *= 100
        partes.append(("Ventas", 7 if crec >= 15 else 4 if crec >= 5 else 2 if crec > 0 else 0, 7,
                       f"Ventas {fmt(crec, 1, ' %', signo=True)} en el último año."))
    neto, oper = _num(info.get("profitMargins")), _num(info.get("operatingMargins"))
    if neto is not None or oper is not None:
        p = (4 if neto is not None and neto > 0 else 0) + (3 if oper is not None and oper * 100 >= 15 else 0)
        m = (4 if neto is not None else 0) + (3 if oper is not None else 0)
        partes.append(("Rentabilidad", p, m, f"Margen neto {fmt(neto * 100 if neto is not None else None, 1, ' %')} y margen operativo {fmt(oper * 100 if oper is not None else None, 1, ' %')}."))
    deuda = _num(info.get("debtToEquity"))
    if deuda is not None and info.get("sector") != "Financial Services":
        partes.append(("Deuda", 5 if deuda <= 100 else 2 if deuda <= 200 else 0, 5, f"Deuda del {fmt(deuda, 0, ' %')} del capital propio."))
    caja = _num(info.get("freeCashflow"))
    if caja is not None:
        partes.append(("Caja libre", 6 if caja > 0 else 0, 6, "Caja libre positiva." if caja > 0 else "Caja libre negativa."))
    if len(partes) < 2:
        return {"puntos": 0.0, "maximo": PESOS["fundamental"], "sin_dato": True,
                "detalle": [{"etiqueta": "Fundamentales", "puntos": 0, "maximo": 25, "texto": "Sin dato: Yahoo no da cifras suficientes."}]}
    posibles = sum(m for _, _, m, _ in partes)
    return {"puntos": round(sum(p for _, p, _, _ in partes) / posibles * PESOS["fundamental"], 1), "maximo": PESOS["fundamental"],
            "sin_dato": False,
            "detalle": [{"etiqueta": n, "puntos": p, "maximo": m, "texto": t} for n, p, m, t in partes]}


def evaluar_mercado(sector: str | None, historias: dict[str, pd.DataFrame]) -> dict:
    """Máximo 15 puntos: el mercado (S&P 500 sobre sus medias) 7 y el sector frente al S&P 500 a 3 meses 8."""
    detalle, puntos = [], 0.0
    spx = historias.get(INDICE)
    if spx is None:
        detalle.append({"etiqueta": "Mercado", "puntos": 0, "maximo": 7, "texto": "Sin dato del S&P 500."})
    else:
        c = spx["Close"]
        m50, m200 = _num(ind.media(c, 50).iloc[-1]), _num(ind.media(c, 200).iloc[-1])
        p = (4 if m200 is not None and c.iloc[-1] > m200 else 0) + (3 if m50 is not None and c.iloc[-1] > m50 else 0)
        puntos += p
        detalle.append({"etiqueta": "Mercado", "puntos": p, "maximo": 7,
                        "texto": f"S&P 500 {'sobre' if p >= 4 else 'por debajo de'} su media de 200 sesiones y {'sobre' if p in (3, 7) else 'por debajo de'} la de 50."})
    etf = SECTORES.get(sector or "")
    sector_df = historias.get(etf) if etf else None
    cambio_sector, cambio_spx = (_cambio(sector_df["Close"], SESIONES_3M) if sector_df is not None else None,
                                 _cambio(spx["Close"], SESIONES_3M) if spx is not None else None)
    if cambio_sector is None or cambio_spx is None:
        detalle.append({"etiqueta": "Sector", "puntos": 0, "maximo": 8, "texto": "Sin dato del sector."})
    else:
        dif = cambio_sector - cambio_spx
        p = 8 if dif >= 2 else 5 if dif >= 0 else 2 if dif >= -2 else 0
        puntos += p
        detalle.append({"etiqueta": "Sector", "puntos": p, "maximo": 8,
                        "texto": f"{SECTORES_ES.get(sector, sector)}: {fmt(dif, 1, ' puntos', signo=True)} frente al S&P 500 en 3 meses (según el fondo {etf})."})
    return {"puntos": round(puntos, 1), "maximo": PESOS["sector_mercado"], "detalle": detalle}


def evaluar_mercado_es(sector: str | None, simbolo: str, historias: dict[str, pd.DataFrame], sectores: dict[str, str | None]) -> dict:
    """Máximo 15 puntos: el IBEX 35 sobre sus medias 7 y la mediana de las compañeras del sector frente al IBEX a 3 meses 8."""
    detalle, puntos = [], 0.0
    ibex = historias.get(INDICE_ES)
    if ibex is None:
        detalle.append({"etiqueta": "Mercado", "puntos": 0, "maximo": 7, "texto": "Sin dato del IBEX 35."})
    else:
        c = ibex["Close"]
        m50, m200 = _num(ind.media(c, 50).iloc[-1]), _num(ind.media(c, 200).iloc[-1])
        p = (4 if m200 is not None and c.iloc[-1] > m200 else 0) + (3 if m50 is not None and c.iloc[-1] > m50 else 0)
        puntos += p
        detalle.append({"etiqueta": "Mercado", "puntos": p, "maximo": 7,
                        "texto": f"IBEX 35 {'sobre' if p >= 4 else 'por debajo de'} su media de 200 sesiones y {'sobre' if p in (3, 7) else 'por debajo de'} la de 50."})
    cambio_ibex = _cambio(ibex["Close"], SESIONES_3M) if ibex is not None else None
    cambios = []
    if sector:
        for otra, sec_otra in sectores.items():
            if otra != simbolo and sec_otra == sector and otra in historias:
                c3 = _cambio(historias[otra]["Close"], SESIONES_3M)
                if c3 is not None:
                    cambios.append(c3)
    if cambio_ibex is None or len(cambios) < MIN_COMPANERAS:
        detalle.append({"etiqueta": "Sector", "puntos": 0, "maximo": 8,
                        "texto": "Sin dato del sector: hay menos de 2 compañeras en la Bolsa de Madrid con las que comparar."})
    else:
        dif = float(pd.Series(cambios).median()) - cambio_ibex
        p = 8 if dif >= 2 else 5 if dif >= 0 else 2 if dif >= -2 else 0
        puntos += p
        detalle.append({"etiqueta": "Sector", "puntos": p, "maximo": 8,
                        "texto": f"{SECTORES_ES.get(sector, sector)}: la mediana de sus {len(cambios)} compañeras de la Bolsa de Madrid está {fmt(dif, 1, ' puntos', signo=True)} frente al IBEX 35 en 3 meses."})
    return {"puntos": round(puntos, 1), "maximo": PESOS["sector_mercado"], "detalle": detalle}


def analizar(q: dict, tecnico: dict, extra: dict, historias: dict[str, pd.DataFrame], mercado_bolsa: str = "us",
             sectores: dict[str, str | None] | None = None) -> dict | None:
    """Junta las cuatro partes. Sin ninguna señal de las cinco posibles, la empresa no entra."""
    info = extra.get("info") or {}
    es = mercado_bolsa == "es"
    catalizador = evaluar_catalizador(extra, directivos_disponibles=not es)
    fundamental = evaluar_fundamental(extra.get("info"))
    sector_yahoo = q.get("sector") or info.get("sector")
    mercado = (evaluar_mercado_es(sector_yahoo, q["symbol"], historias, sectores or {}) if es
               else evaluar_mercado(info.get("sector"), historias))
    senales = tecnico["senales"] + catalizador["senales"]
    if not senales:
        return None
    fecha, estimada = _fecha_resultados(q)
    faltan = [f"{p['etiqueta']}: {p['texto']}" for parte in (tecnico, catalizador, fundamental, mercado)
              for p in parte["detalle"] if p["texto"].startswith("Sin dato")]
    nota = tecnico["puntos"] + catalizador["puntos"] + fundamental["puntos"] + mercado["puntos"]
    return {
        "simbolo": q["symbol"], "nombre": info.get("longName") or q.get("longName") or q.get("shortName") or q["symbol"],
        "sector": SECTORES_ES.get(sector_yahoo, sector_yahoo), "moneda": q.get("currency"),
        "capitalizacion": _num(q.get("marketCap")), "precio": tecnico["precio"],
        "nota": int(round(nota)), "horizonte": HORIZONTE,
        "partes": {"tecnico": {k: tecnico[k] for k in ("puntos", "maximo", "detalle")}, "catalizador": {k: catalizador[k] for k in ("puntos", "maximo", "detalle")},
                   "fundamental": {k: fundamental[k] for k in ("puntos", "maximo", "detalle")}, "sector_mercado": mercado},
        "senales": senales, "invalida": tecnico["invalida"],
        "fecha_resultados": fecha.date().isoformat() if fecha else None, "resultados_estimados": estimada if fecha else None,
        "datos_que_faltan": faltan,
    }


# --- 4. Datos de las finalistas ----------------------------------------------------------------------

def datos_finalista(simbolo: str, hoy: datetime | None = None) -> dict:
    """Cifras de Yahoo y de la SEC de una empresa. Lo que no responda queda en None, sin inventar nada."""
    hoy = hoy or datetime.now(MADRID)
    t = yf.Ticker(simbolo)
    limitado = False

    def seguro(f):
        nonlocal limitado
        try:
            return f()
        except YFRateLimitError:
            limitado = True
        except Exception:
            pass
        return None

    info = seguro(lambda: t.info) or None
    sorpresa = None
    historia = seguro(lambda: t.earnings_history)
    if historia is not None and not getattr(historia, "empty", True):
        sorpresa = _num(historia.iloc[-1].get("surprisePercent"))
    revisiones = None
    tabla = seguro(lambda: t.eps_revisions)
    if tabla is not None and not getattr(tabla, "empty", True):
        try:
            suben = sum(int(_num(tabla.at[p, "upLast30days"]) or 0) for p in ("0y", "+1y"))
            bajan = sum(int(_num(tabla.at[p, "downLast30days"]) or 0) for p in ("0y", "+1y"))
            revisiones = {"suben": suben, "bajan": bajan}
        except (KeyError, ValueError):
            revisiones = None
    return {"info": info, "sorpresa": sorpresa, "revisiones": revisiones, "directivos": compras_de_directivos(simbolo, hoy),
            "limitado": limitado}


def compras_de_directivos(simbolo: str, hoy: datetime, documentos=sec.documentos) -> list[dict] | None:
    """Compras en bolsa de directivos, consejeros o accionistas de más del 10 % en los últimos 90 días. None si la SEC no responde."""
    try:
        d = documentos(simbolo)
    except (sec.SinCorreo, sec.FalloSEC):
        return None
    if d is None:
        return None
    desde = (hoy - timedelta(days=90)).date().isoformat()
    compras = []
    for x in d["directivos"]:
        if x["fecha"] < desde or not x["detalle"]:
            continue
        for op in x["detalle"]["operaciones"]:
            if op["tipo"] == "Compra":
                compras.append({"fecha": x["fecha"], "nombre": x["detalle"]["nombre"], "cargo": x["detalle"]["cargo"],
                                "acciones": op["acciones"], "precio": op["precio"]})
    return compras


# --- 5. Guardado: cada búsqueda se guarda y no se edita ----------------------------------------------

def _ruta(mercado: str) -> Path:
    return RUTA_ES if mercado == "es" else RUTA  # se mira al llamar, para que las pruebas puedan cambiarlas


def _abrir(mercado: str = "us") -> sqlite3.Connection:
    ruta = _ruta(mercado)
    ruta.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(ruta)
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE IF NOT EXISTS busquedas (
            id INTEGER PRIMARY KEY AUTOINCREMENT, creado TEXT NOT NULL, pesos TEXT NOT NULL, resumen TEXT NOT NULL);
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


def guardar(resumen: dict, resultados: list[dict], ahora: datetime, mercado: str = "us") -> int:
    creado = ahora.isoformat()
    with closing(_abrir(mercado)) as c, c:
        id_ = c.execute("INSERT INTO busquedas (creado, pesos, resumen) VALUES (?, ?, ?)",
                        (creado, json.dumps(PESOS), json.dumps(resumen, ensure_ascii=False))).lastrowid
        for r in resultados:
            c.execute("INSERT INTO senales (busqueda, simbolo, nombre, creado, precio, moneda, nota, horizonte, contenido) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (id_, r["simbolo"], r["nombre"], creado, r["precio"], r["moneda"], r["nota"], r["horizonte"],
                       json.dumps(r, ensure_ascii=False)))
    return id_


def ultima(mercado: str = "us") -> dict | None:
    with closing(_abrir(mercado)) as c:
        b = c.execute("SELECT * FROM busquedas ORDER BY id DESC LIMIT 1").fetchone()
        if b is None:
            return None
        filas = c.execute("SELECT contenido FROM senales WHERE busqueda = ? ORDER BY nota DESC, id", (b["id"],)).fetchall()
    return {"id": b["id"], "creado": b["creado"], "pesos": json.loads(b["pesos"]), **json.loads(b["resumen"]),
            "resultados": [json.loads(f["contenido"]) for f in filas]}


def senales_guardadas(mercado: str = "us") -> list[dict]:
    """Todas las señales guardadas, de más antigua a más reciente, con lo necesario para medirlas después."""
    with closing(_abrir(mercado)) as c:
        filas = c.execute("SELECT id, busqueda, simbolo, nombre, creado, precio, moneda, nota, contenido "
                          "FROM senales ORDER BY id").fetchall()
    salida = []
    for f in filas:
        cont = json.loads(f["contenido"])
        salida.append({"id": f["id"], "busqueda": f["busqueda"], "simbolo": f["simbolo"], "nombre": f["nombre"],
                       "creado": f["creado"], "precio": f["precio"], "moneda": f["moneda"], "nota": f["nota"],
                       "tipos": sorted({s["tipo"] for s in cont.get("senales", [])}), "invalida": cont.get("invalida")})
    return salida


# --- 6. La búsqueda completa, como trabajo que se puede cancelar ------------------------------------------

@dataclass
class Trabajo:
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    fase: str = "universo"  # universo, historiales, analisis, listo, error, cancelado
    hechas: int = 0
    total: int = 0
    mensaje: str | None = None
    motivo: str | None = None  # cupo
    busqueda: int | None = None
    inicio: float = field(default_factory=time.monotonic)
    cancelar: threading.Event = field(default_factory=threading.Event)

    def publico(self) -> dict:
        return {"id": self.id, "fase": self.fase, "hechas": self.hechas, "total": self.total, "mensaje": self.mensaje,
                "motivo": self.motivo, "busqueda": self.busqueda, "segundos": round(time.monotonic() - self.inicio)}


def _comprobar(t: Trabajo) -> None:
    if t.cancelar.is_set():
        raise Cancelado


def buscar(t: Trabajo, universo=None, historias=descargar_historias, finalista=datos_finalista,
           ahora: datetime | None = None, mercado: str = "us") -> None:
    cfg = MERCADOS[mercado]
    es = mercado == "es"
    indice, nombre_indice = cfg["indice"], cfg["nombre_indice"]
    try:
        ahora = ahora or datetime.now(MADRID)
        t.fase = "universo"
        quotes = (universo or (universo_es if es else universo_yahoo))()
        _comprobar(t)
        pasan, apartadas = primer_filtro(quotes, ahora, mercado)
        pre = preseleccionar(pasan)
        if not pre:
            raise FalloRadar("Ninguna empresa pasa los filtros ahora mismo (o el buscador de Yahoo no ha dado empresas).")
        # En Madrid el sector se mide con TODAS las empresas grandes de la lista, no solo las que pasan los filtros:
        # si no, la mediana saldría inflada por quedarse solo con las que ya suben.
        todas = [q for q in quotes if q.get("quoteType") == "EQUITY" and PATRON_ES.fullmatch(str(q.get("symbol") or ""))
                 and not str(q["symbol"]).startswith("X")] if es else []
        sectores = {q["symbol"]: q.get("sector") for q in todas} if es else None

        t.fase = "historiales"
        pedir = list(dict.fromkeys(q["symbol"] for q in (todas + pre if es else pre)))
        t.total = len(pedir)
        hist = historias(pedir + ([indice] if es else REFERENCIAS))
        _comprobar(t)
        if indice not in hist:
            raise FalloRadar(f"No se ha podido traer el {nombre_indice}, que hace falta como referencia. Prueba dentro de un momento.")
        cierre_indice = hist[indice]["Close"]

        tecnicos = []
        for q in pre:
            df = hist.get(q["symbol"])
            tec = evaluar_tecnico(df, cierre_indice, nombre_indice) if df is not None else None
            if tec is not None and tec["fuerza_relativa_3m"] is not None and tec["fuerza_relativa_3m"] > 0:
                tecnicos.append((q, tec))
        tecnicos.sort(key=lambda x: x[1]["puntos"], reverse=True)
        elegidas = tecnicos[:FINALISTAS]

        t.fase, t.total, t.hechas = "analisis", len(elegidas), 0
        limitado = False

        def una(par):
            nonlocal limitado
            _comprobar(t)
            q, tec = par
            extra = finalista(q["symbol"])
            limitado = limitado or bool(extra.get("limitado"))
            t.hechas += 1
            return analizar(q, tec, extra, hist, mercado, sectores)

        with ThreadPoolExecutor(max_workers=4) as pool:
            analizadas = [r for r in pool.map(una, elegidas) if r is not None]
        _comprobar(t)

        buenas = sorted((r for r in analizadas if r["nota"] >= NOTA_MINIMA), key=lambda r: r["nota"], reverse=True)[:MAX_RESULTADOS]
        resumen = {"universo": len(quotes), "pasan_filtro": len(pasan), "apartadas": apartadas[:10], "n_apartadas": len(apartadas),
                   "preseleccionadas": len(pre), "con_fuerza_relativa": len(tecnicos), "analizadas": len(elegidas),
                   "con_senal": len(analizadas), "nota_minima": NOTA_MINIMA, "fuente": FUENTE_ES if es else FUENTE,
                   "mercado": mercado, "nombre_mercado": cfg["nombre"], "indice": nombre_indice,
                   "aviso": "Yahoo ha limitado algunas consultas: puede faltar algún dato." if limitado else None}
        t.busqueda = guardar(resumen, buenas, ahora, mercado)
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


class Ocupado(Exception):
    pass


_trabajos: dict[str, Trabajo] = {}
_candado = threading.Lock()


def lanzar(mercado: str = "us") -> Trabajo:
    with _candado:
        for t in _trabajos.values():
            if t.fase in ("universo", "historiales", "analisis") and not t.cancelar.is_set():
                raise Ocupado
        _trabajos.clear()
        t = Trabajo()
        _trabajos[t.id] = t
    threading.Thread(target=buscar, args=(t,), kwargs={"mercado": mercado}, daemon=True).start()
    return t


def trabajo(id_: str) -> Trabajo | None:
    return _trabajos.get(id_)


def cancelar(t: Trabajo) -> None:
    t.cancelar.set()
