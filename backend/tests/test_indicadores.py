import math

import numpy as np
import pandas as pd
import pytest

from app import indicadores as ind


def serie(valores):
    return pd.Series(valores, dtype=float, index=pd.date_range("2025-01-01", periods=len(valores)))


def test_media():
    m = ind.media(serie([1, 2, 3, 4, 5]), 3)
    assert math.isnan(m.iloc[1])
    assert m.iloc[2:].tolist() == [2, 3, 4]


def test_rsi_ejemplo_clasico_de_wilder():
    # Serie de referencia publicada por StockCharts; primer RSI(14) = 70,46 aprox.
    cierres = [44.3389, 44.0902, 44.1497, 43.6124, 44.3278, 44.8264, 45.0955, 45.4245, 45.8433,
               46.0826, 45.8931, 46.0328, 45.6140, 46.2820, 46.2820, 46.0028]
    r = ind.rsi(serie(cierres))
    assert r.iloc[:14].isna().all()
    assert r.iloc[14] == pytest.approx(70.46, abs=0.1)
    assert r.iloc[15] == pytest.approx(66.25, abs=0.1)


def test_rsi_extremos():
    assert ind.rsi(serie(range(1, 31))).iloc[-1] == 100
    assert ind.rsi(serie(range(30, 0, -1))).iloc[-1] == 0
    assert ind.rsi(serie([10] * 30)).iloc[-1] == 50


def test_macd_coincide_con_calculo_a_mano():
    valores = list(np.random.default_rng(1).normal(0, 1, 120).cumsum() + 100)

    def ema(xs, n):
        out = [sum(xs[:n]) / n]
        for x in xs[n:]:
            out.append(out[-1] + 2 / (n + 1) * (x - out[-1]))
        return out

    e12, e26 = ema(valores, 12), ema(valores, 26)
    linea = [a - b for a, b in zip(e12[14:], e26)]
    senal = ema(linea, 9)
    l, s, h = ind.macd(serie(valores))
    assert l.iloc[-1] == pytest.approx(linea[-1])
    assert s.iloc[-1] == pytest.approx(senal[-1])
    assert h.iloc[-1] == pytest.approx(linea[-1] - senal[-1])


def test_atr_con_huecos():
    maximo = serie([10, 15, 16])
    minimo = serie([9, 14, 13])
    cierre = serie([9.5, 14.5, 15])
    # Rangos verdaderos: 5,5 (hueco desde 9,5 hasta 15) y 3.
    assert ind.atr(maximo, minimo, cierre, n=2).iloc[-1] == pytest.approx(4.25)


def test_volumen_relativo():
    assert ind.volumen_relativo(serie([100] * 20 + [300])) == 3
    assert ind.volumen_relativo(serie([100] * 10)) is None
    assert ind.volumen_relativo(serie([0] * 21)) is None


def test_fuerza_relativa():
    fechas = pd.to_datetime(["2025-01-10", "2025-04-10"])
    accion = pd.Series([100.0, 120.0], index=fechas)
    indice = pd.Series([1000.0, 1050.0], index=fechas)
    assert ind.fuerza_relativa(accion, indice, 3) == pytest.approx(15)
    assert ind.fuerza_relativa(accion, indice, 6) is None


def test_soportes_y_resistencias():
    precios = [10, 11, 12, 13, 14, 15, 20, 15, 14, 13, 12, 11, 5, 11, 12, 13, 14, 15, 16]
    s = serie(precios)
    soportes, resistencias = ind.soportes_resistencias(s, s, precio=16, tolerancia=0.5)
    assert soportes == [5]
    assert resistencias == [20]


def test_semanal():
    idx = pd.to_datetime(["2025-03-03", "2025-03-05", "2025-03-07", "2025-03-11"])
    d = pd.DataFrame(
        {"Open": [1, 2, 3, 4], "High": [5, 9, 6, 7], "Low": [1, 0.5, 2, 3],
         "Close": [2, 3, 4, 5], "Volume": [10, 20, 30, 40]}, index=idx)
    s = ind.a_semanal(d)
    assert len(s) == 2
    assert s.index[0] == pd.Timestamp("2025-03-03")
    assert s.iloc[0].tolist() == [1, 9, 0.5, 4, 60]
