"""Historial: comprueba qué pasó después de cada señal del Radar, a 5, 20 y 60 sesiones, frente al S&P 500.

Las señales originales se guardan sin poder editarse (ver radar.py). Las mediciones no se guardan: se calculan
cada vez con los precios de Yahoo, así que nunca contradicen a la señal ni se pueden retocar.
"""
import statistics
import threading
import time
from datetime import date, datetime, timedelta

import pandas as pd
import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from app import chicharros, radar
from app.precios import FalloFuente, SinCupo

HORIZONTES = (5, 20, 60)  # los del Radar; Chicharros tiene los suyos en MODOS
MUESTRA_MINIMA = 50
SESIONES_ENTRE_CASOS = 5  # una empresa que vuelve a salir antes de 5 sesiones cuenta como el mismo caso
VIGENCIA = 600  # segundos que se recuerda el resultado
DIAS_SIN_COTIZAR = 10  # si la última vela es más antigua que esto, se entiende que dejó de cotizar o Yahoo no la tiene
INDICE = radar.INDICE
FUENTE = "Yahoo Finance (yfinance) para los precios posteriores; las señales salen de las búsquedas guardadas del Radar"

TIPOS = {"ruptura": "Ruptura con volumen", "retroceso": "Retroceso a soporte", "resultados": "Sorpresa en resultados",
         "estimaciones": "Estimaciones al alza", "directivos": "Compras de directivos"}
TRAMOS = (("60-69", "Nota de 60 a 69", 60, 70), ("70+", "Nota de 70 o más", 70, 101))

# Radar y Chicharros no se mezclan: cada uno con sus plazos, su índice de referencia y sus desgloses.
MODOS = {
    "radar": {"horizontes": HORIZONTES, "indice": radar.INDICE, "nombre_indice": "S&P 500", "leer": lambda: radar.senales_guardadas(),
              "tipos": TIPOS, "tramos": TRAMOS, "etiqueta_tramos": "Por nota del Radar"},
    "radar_es": {"horizontes": HORIZONTES, "indice": radar.INDICE_ES, "nombre_indice": "IBEX 35",
                 "leer": lambda: radar.senales_guardadas("es"), "tipos": TIPOS, "tramos": TRAMOS,
                 "etiqueta_tramos": "Por nota del Radar"},
    "chicharros": {"horizontes": (1, 5, 20), "indice": chicharros.INDICE, "nombre_indice": "Russell 2000",
                   "leer": lambda: chicharros.senales_guardadas(),
                   "tipos": {k: v for k, v in chicharros.NOMBRES_CATALIZADOR.items()},
                   "tramos": (("5-6", "Potencial de 5 o 6", 5, 7), ("7+", "Potencial de 7 o más", 7, 11)),
                   "etiqueta_tramos": "Por potencial"},
}


def descargar_cierres(simbolos: list[str], desde: date) -> dict[str, pd.Series]:
    """Cierres diarios de todos a la vez. Los que Yahoo no devuelve (dejaron de cotizar, cambiaron de código) no salen."""
    pedidos = sorted(set(simbolos))  # el índice de referencia lo añade quien llama
    try:
        bruto = yf.download(pedidos, start=(desde - timedelta(days=10)).isoformat(), interval="1d", auto_adjust=False,
                            group_by="ticker", threads=True, progress=False)
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    salida: dict[str, pd.Series] = {}
    if bruto is None or bruto.empty:
        return salida
    for s in pedidos:
        try:
            cierre = bruto[s]["Close"].dropna()
        except KeyError:
            continue
        if not cierre.empty:
            cierre.index = pd.DatetimeIndex(cierre.index).tz_localize(None).normalize()
            salida[s] = cierre
    return salida


def _num(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) != float("inf") else None


def _fecha_de(senal: dict) -> date:
    return datetime.fromisoformat(senal["creado"]).date()


def _sesiones_entre(indice: pd.Series, a: date, b: date) -> int:
    """Sesiones de bolsa desde a (excluida) hasta b (incluida), según las velas del índice de referencia.

    Los días posteriores a la última vela (hoy, antes del cierre) se cuentan como días laborables.
    """
    a_, b_ = pd.Timestamp(a), pd.Timestamp(b)
    cuenta = int(((indice.index > a_) & (indice.index <= b_)).sum())
    ultima = indice.index[-1]
    if b_ > ultima:
        cuenta += len(pd.bdate_range(max(a_, ultima) + pd.Timedelta(days=1), b_))
    return cuenta


def agrupar(senales: list[dict], indice: pd.Series, minimo: int = SESIONES_ENTRE_CASOS) -> tuple[list[dict], dict[int, int]]:
    """Un solo caso por empresa dentro de un plazo de `minimo` sesiones: la primera señal es el caso y las que repiten
    antes de ese plazo se anotan como repeticiones suyas. Si la empresa vuelve a salir pasado el plazo, es un caso nuevo.

    Sin esto, buscar cada día contaría la misma idea muchas veces y las cifras parecerían más sólidas de lo que son.
    """
    ultimo: dict[str, tuple[date, int]] = {}
    unicas: list[dict] = []
    repeticiones: dict[int, int] = {}
    for s in sorted(senales, key=lambda x: x["id"]):
        fecha, previo = _fecha_de(s), ultimo.get(s["simbolo"])
        if previo is not None and _sesiones_entre(indice, previo[0], fecha) < minimo:
            repeticiones[previo[1]] += 1
            continue
        ultimo[s["simbolo"]] = (fecha, s["id"])
        unicas.append(s)
        repeticiones[s["id"]] = 0
    return unicas, repeticiones


def medir(senal: dict, accion: pd.Series | None, indice: pd.Series, hoy: date, horizontes: tuple = HORIZONTES) -> dict:
    """Qué pasó con una señal. Cada plazo es 'medida', 'pendiente' (faltan sesiones) o 'sin_datos'."""
    caso = {"id": senal["id"], "simbolo": senal["simbolo"], "nombre": senal["nombre"], "fecha": _fecha_de(senal).isoformat(),
            "nota": senal["nota"], "precio": senal["precio"], "moneda": senal["moneda"], "tipos": senal["tipos"],
            "invalidada": None, "plazos": {}}
    fecha = pd.Timestamp(_fecha_de(senal))
    sin_datos = {str(n): {"estado": "sin_datos"} for n in horizontes}
    if accion is None or accion.empty:
        return {**caso, "plazos": sin_datos}
    previas = accion.index[accion.index <= fecha]
    if len(previas) == 0:
        return {**caso, "plazos": sin_datos}
    i0 = accion.index.get_loc(previas[-1])
    base = _num(accion.iloc[i0])
    base_indice = _num(indice.asof(accion.index[i0]))
    if not base or not base_indice:
        return {**caso, "plazos": sin_datos}

    ultima = accion.index[-1].date()
    terminada = (hoy - ultima).days > DIAS_SIN_COTIZAR  # ya no hay velas nuevas: no es que falten sesiones
    for n in horizontes:
        j = i0 + n
        if j >= len(accion):
            if terminada:
                caso["plazos"][str(n)] = {"estado": "sin_datos"}
            else:
                caso["plazos"][str(n)] = {"estado": "pendiente", "faltan": j - (len(accion) - 1)}
            continue
        fin_indice = _num(indice.asof(accion.index[j]))
        if not fin_indice:
            caso["plazos"][str(n)] = {"estado": "sin_datos"}
            continue
        rent = (_num(accion.iloc[j]) / base - 1) * 100
        rent_indice = (fin_indice / base_indice - 1) * 100
        caso["plazos"][str(n)] = {"estado": "medida", "rentabilidad": rent, "indice": rent_indice,
                                  "exceso": rent - rent_indice, "acierto": rent > rent_indice}

    inval = senal.get("invalida")
    if inval and senal["precio"]:
        # Si hubo un split después, Yahoo reajusta toda la historia: se lleva el nivel a la misma escala.
        nivel = inval["nivel"] * base / senal["precio"]
        for k in range(1, max(horizontes) + 1):
            if i0 + k >= len(accion):
                break
            if accion.iloc[i0 + k] < nivel:
                caso["invalidada"] = {"sesion": k, "fecha": accion.index[i0 + k].date().isoformat()}
                break
    return caso


def resumir(casos: list[dict], horizontes: tuple = HORIZONTES) -> dict[str, dict]:
    """Por plazo: casos medidos, pendientes y sin datos, y qué parte superó al índice. Los sin datos cuentan como no acertados."""
    salida = {}
    for n in horizontes:
        plazos = [c["plazos"][str(n)] for c in casos]
        medidas = [p for p in plazos if p["estado"] == "medida"]
        sin_datos = sum(1 for p in plazos if p["estado"] == "sin_datos")
        pendientes = [p for p in plazos if p["estado"] == "pendiente"]
        evaluables = len(medidas) + sin_datos
        aciertos = sum(1 for p in medidas if p["acierto"])
        salida[str(n)] = {
            "medidas": len(medidas), "sin_datos": sin_datos, "pendientes": len(pendientes),
            "faltan_min": min((p["faltan"] for p in pendientes), default=None),
            "aciertos": aciertos,
            "pct_acierto": aciertos / evaluables * 100 if evaluables else None,
            "pct_positivas": sum(1 for p in medidas if p["rentabilidad"] > 0) / len(medidas) * 100 if medidas else None,
            "rent_media": statistics.fmean(p["rentabilidad"] for p in medidas) if medidas else None,
            "rent_mediana": statistics.median(p["rentabilidad"] for p in medidas) if medidas else None,
            "exceso_medio": statistics.fmean(p["exceso"] for p in medidas) if medidas else None,
            "muestra_pequena": evaluables < MUESTRA_MINIMA,
        }
    return salida


def _grupos(casos: list[dict], modo: dict) -> tuple[list[dict], list[dict]]:
    h = modo["horizontes"]
    por_senal = [{"clave": k, "nombre": nombre, "casos": len(g), "plazos": resumir(g, h)}
                 for k, nombre in modo["tipos"].items() if (g := [c for c in casos if k in c["tipos"]])]
    por_nota = [{"clave": k, "nombre": nombre, "casos": len(g), "plazos": resumir(g, h)}
                for k, nombre, minimo, maximo in modo["tramos"] if (g := [c for c in casos if minimo <= c["nota"] < maximo])]
    return por_senal, por_nota


def ficha(leer=None, cierres=None, hoy: date | None = None, modo: str = "radar") -> dict:
    cfg = MODOS[modo]
    leer = leer or cfg["leer"]
    cierres = cierres or descargar_cierres  # se busca al llamar, para que las pruebas puedan sustituirlo
    hoy = hoy or datetime.now(radar.MADRID).date()
    senales = leer()
    base = {"modo": modo, "horizontes": list(cfg["horizontes"]), "indice": cfg["nombre_indice"], "etiqueta_tramos": cfg["etiqueta_tramos"],
            "fuente": FUENTE, "consultado": datetime.now(radar.MADRID).isoformat(), "muestra_minima": MUESTRA_MINIMA,
            "ventana_sesiones": SESIONES_ENTRE_CASOS, "guardadas": len(senales), "repetidas": 0}
    if not senales:
        return {**base, "vacio": True, "casos": [], "resumen": None, "por_senal": [], "por_nota": []}
    desde = min(_fecha_de(s) for s in senales)
    datos = cierres(sorted({s["simbolo"] for s in senales} | {cfg["indice"]}), desde)
    indice = datos.get(cfg["indice"])
    if indice is None:
        raise FalloFuente(f"No se ha podido traer el {cfg['nombre_indice']}, que hace falta como referencia.")
    unicas, repeticiones = agrupar(senales, indice)
    casos = [{**medir(s, datos.get(s["simbolo"]), indice, hoy, cfg["horizontes"]), "repeticiones": repeticiones[s["id"]]} for s in unicas]
    por_senal, por_nota = _grupos(casos, cfg)
    return {**base, "repetidas": len(senales) - len(unicas), "vacio": False, "casos": sorted(casos, key=lambda c: (c["fecha"], c["id"]), reverse=True),
            "resumen": resumir(casos, cfg["horizontes"]), "por_senal": por_senal, "por_nota": por_nota}


_memoria: dict[str, tuple[float, tuple, dict]] = {}
_candado = threading.Lock()


def ficha_recordada(modo: str = "radar") -> dict:
    """Como ficha, pero sin repetir la descarga si no ha cambiado nada en los últimos minutos."""
    huella = tuple(s["id"] for s in MODOS[modo]["leer"]())
    with _candado:
        guardada = _memoria.get(modo)
        if guardada and guardada[1] == huella and time.monotonic() - guardada[0] < VIGENCIA:
            return guardada[2]
    resultado = ficha(modo=modo)
    with _candado:
        _memoria[modo] = (time.monotonic(), huella, resultado)
    return resultado
