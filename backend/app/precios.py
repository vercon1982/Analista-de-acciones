"""Precios desde yfinance y su conversión en la ficha que ve la pantalla. No guarda nada en disco."""
import math
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from app import indicadores as ind

PATRON_TICKER = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,19}$")

INDICES = {
    "": ("^GSPC", "S&P 500"),
    "MC": ("^IBEX", "IBEX 35"),
    "DE": ("^GDAXI", "DAX"),
    "PA": ("^FCHI", "CAC 40"),
    "AS": ("^AEX", "AEX"),
    "MI": ("FTSEMIB.MI", "FTSE MIB"),
    "LS": ("PSI20.LS", "PSI"),
    "L": ("^FTSE", "FTSE 100"),
    "SW": ("^SSMI", "SMI"),
    "TO": ("^GSPTSE", "S&P/TSX"),
    "T": ("^N225", "Nikkei 225"),
    "HK": ("^HSI", "Hang Seng"),
}


class NoEncontrada(Exception):
    pass


class SinCupo(Exception):
    pass


class FalloFuente(Exception):
    pass


def descargar(simbolo: str) -> tuple[pd.DataFrame, dict]:
    t = yf.Ticker(simbolo)
    try:
        df = t.history(period="10y", interval="1d", auto_adjust=False)
        meta = t.history_metadata or {}
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    if df is None or df.empty:
        raise NoEncontrada(simbolo)
    df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Open", "High", "Low", "Close"])
    if df.empty:
        raise NoEncontrada(simbolo)
    df.index = df.index.tz_localize(None).normalize()
    return df, meta


def indice_de(simbolo: str) -> tuple[str, str] | None:
    sufijo = simbolo.rsplit(".", 1)[1] if "." in simbolo else ""
    return INDICES.get(sufijo)


def _num(x) -> float | None:
    if x is None:
        return None
    x = float(x)
    return x if math.isfinite(x) else None


def _serie(s: pd.Series) -> list[dict]:
    return [{"time": f.strftime("%Y-%m-%d"), "value": round(float(v), 4)} for f, v in s.dropna().items()]


def _marco(df: pd.DataFrame, velas_visibles: int) -> dict:
    c = df["Close"]
    linea, senal, hist = ind.macd(c)
    medias = {n: ind.media(c, n) for n in (20, 50, 200)}
    atr = _num(ind.atr(df["High"], df["Low"], c).iloc[-1])
    precio = float(c.iloc[-1])
    vista = df.iloc[-velas_visibles:]
    return {
        "velas": [
            {"time": f.strftime("%Y-%m-%d"), "open": round(r.Open, 4), "high": round(r.High, 4),
             "low": round(r.Low, 4), "close": round(r.Close, 4),
             "volume": _num(r.Volume) or 0}
            for f, r in zip(vista.index, vista.itertuples())
        ],
        "series": {str(n): _serie(m.iloc[-velas_visibles:]) for n, m in medias.items()},
        "indicadores": {
            "medias": {str(n): _num(m.iloc[-1]) for n, m in medias.items()},
            "rsi": _num(ind.rsi(c).iloc[-1]),
            "macd": {"linea": _num(linea.iloc[-1]), "senal": _num(senal.iloc[-1]),
                     "histograma": _num(hist.iloc[-1])},
            "atr": atr,
            "atr_pct": atr / precio * 100 if atr is not None and precio else None,
        },
    }


def ficha(simbolo: str, bajar=descargar) -> dict:
    df, meta = bajar(simbolo)
    precio = float(df["Close"].iloc[-1])
    previo = float(df["Close"].iloc[-2]) if len(df) > 1 else None

    diario = _marco(df, 756)
    semanal = _marco(ind.a_semanal(df), 530)
    atr = diario["indicadores"]["atr"]
    soportes, resistencias = ind.soportes_resistencias(
        df["High"], df["Low"], precio, tolerancia=atr if atr else precio * 0.01
    )

    fuerza = {"indice": None, "3": None, "6": None}
    ref = indice_de(simbolo)
    if ref:
        fuerza["indice"] = ref[1]
        try:
            cierre_indice = bajar(ref[0])[0]["Close"]
        except (NoEncontrada, SinCupo, FalloFuente):
            pass
        else:
            for m in (3, 6):
                fuerza[str(m)] = ind.fuerza_relativa(df["Close"], cierre_indice, m)

    hora = meta.get("regularMarketTime")
    if isinstance(hora, (int, float)):
        hora = datetime.fromtimestamp(hora, timezone.utc)
    momento = hora.astimezone(ZoneInfo("Europe/Madrid")).isoformat() if isinstance(hora, datetime) else None

    return {
        "simbolo": simbolo,
        "nombre": meta.get("longName") or meta.get("shortName"),
        "moneda": meta.get("currency"),
        "mercado": meta.get("fullExchangeName") or meta.get("exchangeName"),
        "precio": precio,
        "cambio": precio - previo if previo else None,
        "cambio_pct": (precio / previo - 1) * 100 if previo else None,
        "fecha_sesion": df.index[-1].strftime("%Y-%m-%d"),
        "momento": momento,
        "consultado": datetime.now(ZoneInfo("Europe/Madrid")).isoformat(),
        "fuente": "Yahoo Finance (yfinance)",
        "diario": diario,
        "semanal": semanal,
        "soportes": soportes,
        "resistencias": resistencias,
        "volumen_relativo": ind.volumen_relativo(df["Volume"]),
        "fuerza_relativa": fuerza,
    }
