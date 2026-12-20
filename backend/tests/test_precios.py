import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import precios
from app.main import app

cliente = TestClient(app, base_url="http://127.0.0.1")


def falso(sesiones):
    def bajar(simbolo):
        idx = pd.bdate_range(end="2026-12-15", periods=sesiones)
        c = np.linspace(100, 200, sesiones)
        df = pd.DataFrame({"Open": c, "High": c + 1, "Low": c - 1, "Close": c, "Volume": 1000.0}, index=idx)
        return df, {"currency": "USD"}
    return bajar


def test_ficha_completa():
    f = precios.ficha("AAPL", bajar=falso(1500))
    assert f["precio"] == 200
    assert f["cambio"] > 0
    assert f["diario"]["indicadores"]["medias"]["200"] is not None
    assert f["semanal"]["indicadores"]["medias"]["200"] is not None
    assert f["fuerza_relativa"]["3"] == pytest.approx(0)
    json.dumps(f, allow_nan=False)


def test_poca_historia_no_inventa():
    f = precios.ficha("NUEVA", bajar=falso(10))
    assert f["diario"]["indicadores"]["medias"]["200"] is None
    assert f["diario"]["indicadores"]["rsi"] is None
    assert f["diario"]["indicadores"]["atr"] is None
    assert f["volumen_relativo"] is None
    json.dumps(f, allow_nan=False)


def test_indice_segun_mercado():
    assert precios.indice_de("SAN.MC")[1] == "IBEX 35"
    assert precios.indice_de("AAPL")[1] == "S&P 500"
    assert precios.indice_de("ALGO.ZZ") is None


@pytest.mark.parametrize("malo", ["AAPL;dir", "A B", "$(x)", "A" * 40])
def test_ticker_invalido(malo):
    assert cliente.get(f"/api/accion/{malo}").status_code == 422


@pytest.mark.parametrize("error,codigo", [
    (precios.NoEncontrada, 404), (precios.SinCupo, 429), (precios.FalloFuente, 502)])
def test_errores(monkeypatch, error, codigo):
    def romper(simbolo):
        raise error
    monkeypatch.setattr(precios, "ficha", romper)
    assert cliente.get("/api/accion/AAPL").status_code == codigo
