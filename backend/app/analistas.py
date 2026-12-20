"""Opinión de analistas según Yahoo Finance (yfinance): precio objetivo, reparto de recomendaciones y casas."""
import math
from datetime import datetime
from zoneinfo import ZoneInfo

import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from app.precios import FalloFuente, NoEncontrada, SinCupo

MAX_CASAS = 12
FUENTE = "Yahoo Finance (yfinance), que recoge opiniones de analistas de terceros"

CONSENSO = {"strong_buy": "Compra fuerte", "buy": "Comprar", "hold": "Mantener",
            "underperform": "Rendimiento inferior", "sell": "Vender"}

REPARTO = (("strongBuy", "Compra fuerte"), ("buy", "Comprar"), ("hold", "Mantener"),
           ("sell", "Vender"), ("strongSell", "Venta fuerte"))

ACCIONES = {"up": "Sube la recomendación", "down": "Baja la recomendación", "main": "Mantiene",
            "init": "Inicia cobertura", "reit": "Reitera", "target": "Cambia el objetivo"}

_COMPRAR = {"buy", "strong buy", "outperform", "overweight", "positive", "market outperform", "sector outperform",
            "accumulate", "add", "long-term buy", "top pick"}
_MANTENER = {"hold", "neutral", "equal-weight", "market perform", "sector perform", "in-line", "peer perform",
             "perform", "sector weight", "mixed"}
_VENDER = {"sell", "underperform", "underweight", "reduce", "negative", "strong sell", "market underperform"}


def _opcional(consulta):
    try:
        return consulta()
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception:
        return None


def descargar(simbolo: str) -> dict:
    t = yf.Ticker(simbolo)
    try:
        info = t.info or {}
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    if not info.get("quoteType"):
        raise NoEncontrada(simbolo)
    return {"info": info, "reparto": _opcional(lambda: t.recommendations),
            "casas": _opcional(lambda: t.upgrades_downgrades)}


def _num(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _positivo(x) -> float | None:
    x = _num(x)
    return x if x is not None and x > 0 else None


def traducir_grado(grado) -> str | None:
    """'Outperform' -> 'Comprar (Outperform)'. Lo que no se reconoce se deja como viene."""
    if not isinstance(grado, str) or not grado.strip():
        return None
    g = grado.strip()
    clave = g.lower()
    nombre = "Comprar" if clave in _COMPRAR else "Mantener" if clave in _MANTENER else "Vender" if clave in _VENDER else None
    if nombre is None:
        return g
    return nombre if clave in ("buy", "hold", "sell") else f"{nombre} ({g})"


def _distancia(valor: float | None, precio: float | None) -> float | None:
    if valor is None or precio is None or precio <= 0:
        return None
    return (valor / precio - 1) * 100


def _objetivo(info: dict, precio: float | None) -> dict | None:
    valores = {"medio": _positivo(info.get("targetMeanPrice")), "mediano": _positivo(info.get("targetMedianPrice")),
               "maximo": _positivo(info.get("targetHighPrice")), "minimo": _positivo(info.get("targetLowPrice"))}
    if all(v is None for v in valores.values()):
        return None
    n = _num(info.get("numberOfAnalystOpinions"))
    return {**valores, "distancia": {k: _distancia(v, precio) for k, v in valores.items()},
            "analistas": int(n) if n else None}


def _reparto(tabla) -> list[dict] | None:
    if tabla is None or getattr(tabla, "empty", True):
        return None
    fila = tabla[tabla["period"] == "0m"] if "period" in tabla.columns else tabla
    fila = (fila if not fila.empty else tabla).iloc[0]
    cuentas = [(nombre, int(_num(fila.get(clave)) or 0)) for clave, nombre in REPARTO]
    total = sum(n for _, n in cuentas)
    if total == 0:
        return None
    return [{"nombre": nombre, "n": n, "pct": n / total * 100} for nombre, n in cuentas]


def _casas(tabla) -> list[dict]:
    if tabla is None or getattr(tabla, "empty", True):
        return []
    salida = []
    for fecha, f in tabla.sort_index(ascending=False).head(MAX_CASAS).iterrows():
        nuevo, previo = _positivo(f.get("currentPriceTarget")), _positivo(f.get("priorPriceTarget"))
        salida.append({
            "fecha": fecha.date().isoformat(),
            "casa": str(f.get("Firm") or "").strip() or None,
            "accion": ACCIONES.get(f.get("Action"), f.get("Action") or None),
            "de": traducir_grado(f.get("FromGrade")),
            "a": traducir_grado(f.get("ToGrade")),
            "objetivo": nuevo,
            "objetivo_previo": previo,
            "cambio_objetivo": (nuevo / previo - 1) * 100 if nuevo and previo else None,
        })
    return salida


def ficha(simbolo: str, bajar=descargar) -> dict:
    d = bajar(simbolo)
    info = d["info"]
    precio = _positivo(info.get("currentPrice") or info.get("regularMarketPrice"))
    media = _num(info.get("recommendationMean"))
    casas = _casas(d.get("casas"))
    return {
        "simbolo": simbolo,
        "moneda": info.get("currency"),
        "precio": precio,
        "objetivo": _objetivo(info, precio),
        "consenso": CONSENSO.get(info.get("recommendationKey")),
        "valoracion_media": media if media and 1 <= media <= 5 else None,
        "reparto": _reparto(d.get("reparto")),
        "casas": casas,
        "ultimo_cambio": casas[0]["fecha"] if casas else None,
        "fuente": FUENTE,
        "consultado": datetime.now(ZoneInfo("Europe/Madrid")).isoformat(),
    }
