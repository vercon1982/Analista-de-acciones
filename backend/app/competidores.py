"""Comparación con empresas parecidas: cifras de Yahoo, mediana del grupo y lista editable por el usuario.

Yahoo propone las mayores empresas de la misma industria, pero no siempre son competidores directos,
así que el usuario puede cambiar la lista. Se guarda solo esa lista, no los datos de las empresas.
"""
import json
import math
import sqlite3
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from app.precios import PATRON_TICKER, FalloFuente, NoEncontrada, SinCupo

RUTA = Path(__file__).resolve().parents[2] / "datos" / "competidores.db"
FUENTE = "Yahoo Finance (yfinance); las cifras son las que da Yahoo, sin ajustar entre monedas ni bolsas"
MAX_GRUPO = 8
PROPUESTA = 5
CANDIDATAS = 8  # se miran más de las que se enseñan, porque algunas se descartan por tamaño o falta de datos
TAMANO_MAXIMO = 50  # una empresa propuesta con un valor en bolsa 50 veces mayor o menor no se considera comparable
MINIMO_MEDIANA = 2
VIGENCIA = 600  # segundos que se recuerda una empresa ya consultada
SESIONES_3M, SESIONES_1A = 63, 250

# Cifras que se comparan con la mediana del grupo (los importes en distintas monedas no se comparan).
METRICAS = ("per", "margen_operativo", "margen_neto", "crecimiento_ventas", "deuda_capital", "roe", "sube_3m", "sube_1a")


class ListaNoValida(ValueError):
    pass


def _abrir() -> sqlite3.Connection:
    RUTA.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(RUTA)
    c.execute("CREATE TABLE IF NOT EXISTS grupos (simbolo TEXT PRIMARY KEY, miembros TEXT NOT NULL, actualizado TEXT NOT NULL)")
    return c


def grupo_guardado(simbolo: str) -> list[str] | None:
    with closing(_abrir()) as c:
        fila = c.execute("SELECT miembros FROM grupos WHERE simbolo = ?", (simbolo,)).fetchone()
    return json.loads(fila[0]) if fila else None


def validar(simbolo: str, miembros: list) -> list[str]:
    """Códigos en mayúsculas, sin repetir, sin la propia empresa y con un máximo."""
    limpios: list[str] = []
    for m in miembros:
        codigo = m.strip().upper() if isinstance(m, str) else ""
        if not PATRON_TICKER.fullmatch(codigo):
            raise ListaNoValida(f"«{m}» no es un código válido. Usa letras y números, por ejemplo MSFT o SAN.MC.")
        if codigo != simbolo and codigo not in limpios:
            limpios.append(codigo)
    if len(limpios) > MAX_GRUPO:
        raise ListaNoValida(f"Como máximo se comparan {MAX_GRUPO} empresas. Quita alguna.")
    return limpios


def guardar(simbolo: str, miembros: list) -> list[str]:
    limpios = validar(simbolo, miembros)
    with closing(_abrir()) as c, c:
        c.execute("INSERT OR REPLACE INTO grupos (simbolo, miembros, actualizado) VALUES (?, ?, ?)",
                  (simbolo, json.dumps(limpios), datetime.now(ZoneInfo("Europe/Madrid")).isoformat()))
    return limpios


def restaurar(simbolo: str) -> None:
    with closing(_abrir()) as c, c:
        c.execute("DELETE FROM grupos WHERE simbolo = ?", (simbolo,))


def _num(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _pct(x) -> float | None:
    x = _num(x)
    return None if x is None else x * 100


def _cambio(cierres: list[float], sesiones: int) -> float | None:
    if len(cierres) <= sesiones or cierres[-1 - sesiones] <= 0:
        return None
    return (cierres[-1] / cierres[-1 - sesiones] - 1) * 100


def descargar_empresa(simbolo: str) -> dict:
    t = yf.Ticker(simbolo)
    try:
        info = t.info or {}
        if not info.get("quoteType"):
            raise NoEncontrada(simbolo)
        historia = t.history(period="1y", interval="1d", auto_adjust=True)
    except NoEncontrada:
        raise
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    cierres = [c for c in (_num(x) for x in historia["Close"].tolist()) if c is not None] if "Close" in historia else []
    return {"info": info, "cierres": cierres}


_memoria: dict[str, tuple[float, dict]] = {}
_candado = threading.Lock()


def empresa_recordada(simbolo: str) -> dict:
    """Como descargar_empresa, pero sin repetir la consulta durante unos minutos."""
    with _candado:
        visto = _memoria.get(simbolo)
        if visto and time.monotonic() - visto[0] < VIGENCIA:
            return visto[1]
    datos = descargar_empresa(simbolo)
    with _candado:
        _memoria[simbolo] = (time.monotonic(), datos)
    return datos


def proponer_de_yahoo(simbolo: str, info: dict) -> list[str]:
    clave = info.get("industryKey")
    if not clave:
        return []
    try:
        tabla = yf.Industry(clave).top_companies
    except Exception:
        return []
    if tabla is None or getattr(tabla, "empty", True):
        return []
    codigos = [str(c).upper() for c in tabla.index if PATRON_TICKER.fullmatch(str(c).upper()) and str(c).upper() != simbolo]
    return codigos[:CANDIDATAS]


def fila(simbolo: str, d: dict) -> dict:
    """Las cifras de una empresa. Lo que Yahoo no da queda en None."""
    info, cierres = d["info"], d["cierres"]
    per = _num(info.get("trailingPE"))
    margen_neto = _pct(info.get("profitMargins"))
    resultado = {
        "simbolo": simbolo,
        "nombre": info.get("longName") or info.get("shortName") or simbolo,
        "moneda": info.get("currency"),
        "capitalizacion": _num(info.get("marketCap")),
        "per": per if per is not None and per > 0 else None,
        "con_perdidas": margen_neto is not None and margen_neto < 0,
        "margen_operativo": _pct(info.get("operatingMargins")),
        "margen_neto": margen_neto,
        "crecimiento_ventas": _pct(info.get("revenueGrowth")),
        "deuda_capital": _num(info.get("debtToEquity")),
        "roe": _pct(info.get("returnOnEquity")),
        "sube_3m": _cambio(cierres, SESIONES_3M),
        "sube_1a": _cambio(cierres, SESIONES_1A),
        "error": None,
    }
    if resultado["capitalizacion"] is None and all(resultado[k] is None for k in METRICAS):
        resultado["error"] = "Yahoo no tiene cifras de esta empresa."
    return resultado


def _con_error(simbolo: str, e: Exception) -> dict:
    motivo = ("Yahoo no tiene datos de este código." if isinstance(e, NoEncontrada)
              else "Yahoo ha limitado las consultas." if isinstance(e, SinCupo)
              else "No se han podido traer los datos.")
    return {"simbolo": simbolo, "nombre": None, "error": motivo}


def _distinto_tamano(cap: float | None, cap_propia: float | None) -> bool:
    if not cap or not cap_propia:
        return False
    razon = cap / cap_propia
    return razon > TAMANO_MAXIMO or razon < 1 / TAMANO_MAXIMO


def _mediana(valores: list[float]) -> float | None:
    return statistics.median(valores) if len(valores) >= MINIMO_MEDIANA else None


def _posicion(valor: float | None, mediana: float | None) -> str | None:
    if valor is None or mediana is None:
        return None
    if abs(valor - mediana) <= max(0.05, abs(mediana) * 0.005):
        return "igual"
    return "encima" if valor > mediana else "debajo"


def ficha(simbolo: str, bajar=empresa_recordada, proponer=proponer_de_yahoo) -> dict:
    propia = bajar(simbolo)  # si falla esta, falla todo: es la acción que se está mirando
    guardado = grupo_guardado(simbolo)
    miembros = guardado if guardado is not None else proponer(simbolo, propia["info"])

    def una(codigo: str) -> dict:
        try:
            return fila(codigo, bajar(codigo))
        except (NoEncontrada, SinCupo, FalloFuente) as e:
            return _con_error(codigo, e)
        except Exception as e:  # una empresa rara no debe tumbar la tabla entera
            return _con_error(codigo, e)

    with ThreadPoolExecutor(max_workers=4) as pool:
        otras = list(pool.map(una, miembros))

    yo = fila(simbolo, propia)
    descartadas = []
    if guardado is None:
        # Solo a la lista propuesta: la que elige el usuario se respeta tal cual.
        buenas = []
        for o in otras:
            if o["error"]:
                continue  # una propuesta que no se puede leer no aporta nada: solo se enseñan los fallos de la lista elegida
            if _distinto_tamano(o["capitalizacion"], yo["capitalizacion"]):
                descartadas.append({"simbolo": o["simbolo"], "nombre": o["nombre"]})
            else:
                buenas.append(o)
        otras = buenas[:PROPUESTA]

    buenas = [o for o in otras if not o["error"]]
    medianas = {k: _mediana([o[k] for o in buenas if o[k] is not None]) for k in METRICAS}
    return {
        "simbolo": simbolo,
        "industria": propia["info"].get("industry"),
        "origen": "tuyo" if guardado is not None else "propuesto",
        "empresa": yo,
        "competidores": otras,
        "descartadas": descartadas,
        "comparables": len(buenas),
        "medianas": medianas,
        "posicion": {k: _posicion(yo[k], medianas[k]) for k in METRICAS},
        "financiera": propia["info"].get("sector") == "Financial Services",
        "fuente": FUENTE,
        "consultado": datetime.now(ZoneInfo("Europe/Madrid")).isoformat(),
    }
