"""Ficha de fundamentales: datos de Yahoo, contraste con la SEC y ratios calculados aquí."""
import math
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from app import sec
from app.precios import FalloFuente, NoEncontrada, SinCupo


def descargar(simbolo: str) -> dict:
    t = yf.Ticker(simbolo)
    try:
        info = t.info or {}
        datos = {"info": info, "resultados": t.income_stmt, "balance": t.balance_sheet, "caja": t.cashflow}
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    if not info.get("quoteType") and all(datos[k].empty for k in ("resultados", "balance", "caja")):
        raise NoEncontrada(simbolo)
    try:
        datos["calendario"] = t.calendar or {}
    except Exception:
        datos["calendario"] = {}
    return datos


def _num(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _celda(tabla: pd.DataFrame, columna, *filas: str) -> float | None:
    if columna not in tabla.columns:
        return None
    for fila in filas:
        if fila in tabla.index:
            v = _num(tabla.at[fila, columna])
            if v is not None:
                return v
    return None


def porcentaje(parte: float | None, total: float | None) -> float | None:
    if parte is None or total is None or total <= 0:
        return None
    return parte / total * 100


def variacion(actual: float | None, anterior: float | None) -> float | None:
    """Cambio en %. No se calcula desde una base cero o negativa, porque engaña."""
    if actual is None or anterior is None or anterior <= 0:
        return None
    return (actual / anterior - 1) * 100


def roic(ebit, tasa, deuda, patrimonio, efectivo) -> float | None:
    """Beneficio operativo después de impuestos sobre (deuda + patrimonio - efectivo), en %."""
    if None in (ebit, tasa, deuda, patrimonio, efectivo):
        return None
    capital = deuda + patrimonio - efectivo
    if capital <= 0:
        return None
    return ebit * (1 - tasa) / capital * 100


def contraste(yahoo: float | None, fin: date, oficiales: dict) -> dict | None:
    """Busca el mismo ejercicio en la SEC (cierre a menos de 15 días) y mide la diferencia."""
    for dia, dato in oficiales.items():
        if abs((date.fromisoformat(dia) - fin).days) <= 15:
            dif = abs(yahoo / dato["valor"] - 1) * 100 if yahoo is not None and dato["valor"] else None
            return {"valor": dato["valor"], "presentado": dato["presentado"],
                    "coincide": None if dif is None else dif <= 1}
    return None


def _fecha(x) -> str | None:
    if isinstance(x, (list, tuple)):
        x = x[0] if x else None
    return x.isoformat()[:10] if isinstance(x, (date, datetime)) else None


def ficha(simbolo: str, bajar=descargar, oficial=sec.anuales) -> dict:
    d = bajar(simbolo)
    info, res, bal, caja = d["info"], d["resultados"], d["balance"], d["caja"]

    datos_sec, estado_sec = None, "ok"
    try:
        datos_sec = oficial(simbolo)
        if datos_sec is None:
            estado_sec = "no_cubre"
    except sec.SinCorreo:
        estado_sec = "sin_correo"
    except sec.FalloSEC:
        estado_sec = "error"

    anos = []
    for col in sorted(res.columns):
        fin = col.date()
        ventas = _celda(res, col, "Total Revenue", "Operating Revenue")
        beneficio = _celda(res, col, "Net Income Common Stockholders", "Net Income")
        if ventas is None and beneficio is None:
            continue
        operativo = _celda(res, col, "Operating Income")
        anos.append({
            "cierre": fin.isoformat(),
            "ventas": ventas,
            "beneficio": beneficio,
            "ventas_sec": contraste(ventas, fin, datos_sec["ventas"]) if datos_sec else None,
            "beneficio_sec": contraste(beneficio, fin, datos_sec["beneficio"]) if datos_sec else None,
            "margen_bruto": porcentaje(_celda(res, col, "Gross Profit"), ventas),
            "margen_operativo": porcentaje(operativo, ventas),
            "margen_neto": porcentaje(beneficio, ventas),
            "roic": roic(_celda(res, col, "EBIT", "Operating Income"), _celda(res, col, "Tax Rate For Calcs"),
                         _celda(bal, col, "Total Debt"), _celda(bal, col, "Stockholders Equity"),
                         _celda(bal, col, "Cash Cash Equivalents And Short Term Investments",
                                "Cash And Cash Equivalents")),
            "efectivo": _celda(bal, col, "Cash Cash Equivalents And Short Term Investments",
                               "Cash And Cash Equivalents"),
            "deuda": _celda(bal, col, "Total Debt"),
            "caja_libre": _celda(caja, col, "Free Cash Flow"),
            "acciones": _celda(bal, col, "Ordinary Shares Number"),
        })

    anterior = None
    for a in anos:
        for campo in ("ventas", "beneficio", "acciones"):
            a[f"{campo}_var"] = variacion(a[campo], anterior[campo]) if anterior else None
        anterior = a
    anos.reverse()  # el más reciente primero

    cal = d.get("calendario") or {}
    return {
        "simbolo": simbolo,
        "sector": info.get("sector"),
        "industria": info.get("industry"),
        "descripcion": info.get("longBusinessSummary"),
        "financiera": info.get("sector") == "Financial Services",
        "moneda": info.get("currency"),
        "moneda_cuentas": info.get("financialCurrency"),
        "capitalizacion": _num(info.get("marketCap")),
        "per": _num(info.get("trailingPE")),
        "per_estimado": _num(info.get("forwardPE")),
        "anos": anos,
        "fechas": {
            "resultados": _fecha(cal.get("Earnings Date")),
            "ex_dividendo": _fecha(cal.get("Ex-Dividend Date")),
            "pago_dividendo": _fecha(cal.get("Dividend Date")),
        },
        "sec": estado_sec,
        "consultado": datetime.now(ZoneInfo("Europe/Madrid")).isoformat(),
    }
