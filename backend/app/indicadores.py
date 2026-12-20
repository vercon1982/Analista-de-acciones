"""Indicadores técnicos. Cálculo puro sobre series de pandas, sin red.

Cuando no hay historia suficiente, el resultado es NaN o None (la pantalla muestra "Sin dato").
"""
import numpy as np
import pandas as pd


def media(cierre: pd.Series, n: int) -> pd.Series:
    return cierre.rolling(n).mean()


def _ema(s: pd.Series, n: int, alpha: float | None = None) -> pd.Series:
    """Media exponencial que arranca con la media simple de los n primeros valores."""
    alpha = alpha if alpha is not None else 2 / (n + 1)
    validos = s.dropna()
    if len(validos) < n:
        return pd.Series(np.nan, index=s.index)
    semilla = validos.iloc[n - 1 :].copy()
    semilla.iloc[0] = validos.iloc[:n].mean()
    return semilla.ewm(alpha=alpha, adjust=False).mean().reindex(s.index)


def rsi(cierre: pd.Series, n: int = 14) -> pd.Series:
    """RSI con el suavizado original de Wilder."""
    cambio = cierre.diff()
    sube = _ema(cambio.clip(lower=0), n, alpha=1 / n)
    baja = _ema((-cambio).clip(lower=0), n, alpha=1 / n)
    total = sube + baja
    # Sin ningún movimiento, el RSI se considera neutro (50).
    return (100 * sube / total).where(total != 0, 50.0).where(total.notna())


def macd(cierre: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    linea = _ema(cierre, 12) - _ema(cierre, 26)
    senal = _ema(linea, 9)
    return linea, senal, linea - senal


def atr(maximo: pd.Series, minimo: pd.Series, cierre: pd.Series, n: int = 14) -> pd.Series:
    previo = cierre.shift()
    rango = pd.concat(
        [maximo - minimo, (maximo - previo).abs(), (minimo - previo).abs()], axis=1
    ).max(axis=1)
    rango.iloc[:1] = np.nan  # la primera sesión no tiene cierre previo
    return _ema(rango, n, alpha=1 / n)


def volumen_relativo(volumen: pd.Series, n: int = 20) -> float | None:
    """Volumen de la última sesión frente a la media de las n anteriores."""
    if len(volumen) < n + 1:
        return None
    base = volumen.iloc[-n - 1 : -1].mean()
    if not base > 0:
        return None
    return float(volumen.iloc[-1] / base)


def fuerza_relativa(cierre: pd.Series, indice: pd.Series, meses: int) -> float | None:
    """Rentabilidad de la acción menos la del índice, en puntos porcentuales.

    Ambas series van indexadas por fecha (sin hora) y se miden entre las mismas fechas.
    """
    comun = pd.concat([cierre, indice], axis=1, join="inner").dropna()
    if comun.empty:
        return None
    desde = comun.index[-1] - pd.DateOffset(months=meses)
    anteriores = comun[comun.index <= desde]
    if anteriores.empty:
        return None
    inicio, fin = anteriores.iloc[-1], comun.iloc[-1]
    rent = (fin / inicio - 1) * 100
    return float(rent.iloc[0] - rent.iloc[1])


def soportes_resistencias(
    maximo: pd.Series,
    minimo: pd.Series,
    precio: float,
    tolerancia: float,
    ventana: int = 5,
    sesiones: int = 252,
    cuantos: int = 3,
) -> tuple[list[float], list[float]]:
    """Giros de precio del último año, agrupando los que distan menos de `tolerancia`.

    Un giro es un máximo (o mínimo) que no se supera en las `ventana` sesiones de cada lado.
    Devuelve (soportes por debajo del precio, resistencias por encima), del más cercano al más lejano.
    """
    maximo, minimo = maximo.iloc[-sesiones:], minimo.iloc[-sesiones:]
    ancho = 2 * ventana + 1
    techos = maximo[maximo == maximo.rolling(ancho, center=True).max()]
    suelos = minimo[minimo == minimo.rolling(ancho, center=True).min()]
    giros = sorted([*techos.tolist(), *suelos.tolist()])

    grupos: list[list[float]] = []
    for nivel in giros:
        if grupos and nivel - grupos[-1][0] <= tolerancia:
            grupos[-1].append(nivel)
        else:
            grupos.append([nivel])
    niveles = [float(np.mean(g)) for g in grupos]
    soportes = sorted((x for x in niveles if x < precio), reverse=True)[:cuantos]
    resistencias = sorted(x for x in niveles if x > precio)[:cuantos]
    return soportes, resistencias


def a_semanal(diario: pd.DataFrame) -> pd.DataFrame:
    """Agrupa velas diarias en semanales (lunes a domingo), fechadas en su primera sesión."""
    semana = diario.index.to_period("W-SUN")
    g = diario.assign(_fecha=diario.index).groupby(semana)
    out = g.agg(
        {"_fecha": "first", "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    )
    return out.set_index("_fecha")
