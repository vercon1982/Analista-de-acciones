import json
from datetime import date

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import fundamentales as fu
from app import precios, sec
from app.main import app


def test_porcentaje():
    assert fu.porcentaje(25, 100) == 25
    assert fu.porcentaje(25, 0) is None
    assert fu.porcentaje(None, 100) is None


def test_variacion_no_calcula_desde_perdidas():
    assert fu.variacion(120, 100) == pytest.approx(20)
    assert fu.variacion(120, -100) is None
    assert fu.variacion(120, None) is None


def test_roic():
    assert fu.roic(100, 0.25, deuda=300, patrimonio=300, efectivo=100) == pytest.approx(15)
    assert fu.roic(100, 0.25, 10, 10, 100) is None
    assert fu.roic(100, None, 300, 300, 100) is None


def test_contraste_con_la_sec():
    oficiales = {"2025-09-27": {"valor": 1000, "presentado": "2025-10-31"}}
    assert fu.contraste(1005, date(2025, 9, 30), oficiales)["coincide"] is True
    assert fu.contraste(1100, date(2025, 9, 30), oficiales)["coincide"] is False
    assert fu.contraste(None, date(2025, 9, 30), oficiales)["coincide"] is None
    assert fu.contraste(1000, date(2024, 9, 30), oficiales) is None


def test_extraer_de_la_sec():
    def x(inicio, fin, val, presentado, form="10-K"):
        return {"start": inicio, "end": fin, "val": val, "filed": presentado, "form": form}
    hechos = {"facts": {"us-gaap": {
        "Revenues": {"units": {"USD": [
            x("2024-01-01", "2024-12-31", 100, "2025-02-01"),
            x("2024-01-01", "2024-12-31", 110, "2026-02-01"),  # reexpresado después: gana
            x("2024-10-01", "2024-12-31", 30, "2025-02-01"),   # trimestre: fuera
            x("2025-01-01", "2025-12-31", 999, "2026-02-01", form="10-Q"),  # no es 10-K: fuera
        ]}},
        "SalesRevenueNet": {"units": {"USD": [
            x("2024-01-01", "2024-12-31", 555, "2025-02-01"),  # etiqueta secundaria: no pisa
            x("2023-01-01", "2023-12-31", 90, "2024-02-01"),
        ]}},
    }}}
    r = sec.extraer(hechos)
    assert {k: v["valor"] for k, v in r["ventas"].items()} == {"2024-12-31": 110, "2023-12-31": 90}
    assert r["beneficio"] == {}


def test_con_punto_no_se_pregunta_a_la_sec():
    assert sec.anuales("SAN.MC") is None


def falso(simbolo):
    cols = pd.to_datetime(["2025-12-31", "2024-12-31"])
    res = pd.DataFrame([[200.0, 100.0], [40.0, np.nan]], index=["Total Revenue", "Net Income"], columns=cols)
    bal = pd.DataFrame([[11.0, 10.0]], index=["Ordinary Shares Number"], columns=cols)
    return {"info": {"sector": "Technology", "trailingPE": float("inf")}, "resultados": res,
            "balance": bal, "caja": pd.DataFrame(), "calendario": {"Earnings Date": [date(2027, 1, 28)]}}


def test_ficha():
    f = fu.ficha("X", bajar=falso, oficial=lambda s: None)
    nuevo, viejo = f["anos"]
    assert nuevo["cierre"] == "2025-12-31"
    assert nuevo["ventas_var"] == pytest.approx(100)
    assert nuevo["acciones_var"] == pytest.approx(10)
    assert nuevo["margen_neto"] == pytest.approx(20)
    assert viejo["beneficio"] is None and nuevo["beneficio_var"] is None
    assert nuevo["roic"] is None and nuevo["caja_libre"] is None
    assert f["per"] is None
    assert f["fechas"]["resultados"] == "2027-01-28"
    assert f["sec"] == "no_cubre"
    json.dumps(f, allow_nan=False)


@pytest.mark.parametrize("error,estado", [(sec.SinCorreo, "sin_correo"), (sec.FalloSEC, "error")])
def test_si_falla_la_sec_sigue_yahoo(error, estado):
    def romper(s):
        raise error
    f = fu.ficha("X", bajar=falso, oficial=romper)
    assert f["sec"] == estado and len(f["anos"]) == 2


cliente = TestClient(app, base_url="http://127.0.0.1")


def test_ticker_invalido():
    assert cliente.get("/api/fundamentales/A%20B").status_code == 422


@pytest.mark.parametrize("error,codigo", [
    (precios.NoEncontrada, 404), (precios.SinCupo, 429), (precios.FalloFuente, 502)])
def test_errores(monkeypatch, error, codigo):
    def romper(simbolo):
        raise error
    monkeypatch.setattr(fu, "ficha", romper)
    assert cliente.get("/api/fundamentales/AAPL").status_code == codigo
