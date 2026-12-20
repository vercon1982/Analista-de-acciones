import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import analistas
from app.main import app
from app.precios import FalloFuente, NoEncontrada, SinCupo

INFO = {"quoteType": "EQUITY", "currency": "USD", "currentPrice": 200.0, "targetMeanPrice": 220.0,
        "targetMedianPrice": 210.0, "targetHighPrice": 300.0, "targetLowPrice": 150.0, "numberOfAnalystOpinions": 30,
        "recommendationKey": "buy", "recommendationMean": 2.0}

REPARTO = pd.DataFrame([{"period": "0m", "strongBuy": 5, "buy": 15, "hold": 8, "sell": 1, "strongSell": 1},
                        {"period": "-1m", "strongBuy": 0, "buy": 0, "hold": 0, "sell": 0, "strongSell": 0}])

CASAS = pd.DataFrame(
    [{"Firm": "Banco A", "ToGrade": "Outperform", "FromGrade": "Neutral", "Action": "up", "currentPriceTarget": 250.0,
      "priorPriceTarget": 200.0},
     {"Firm": "Banco B", "ToGrade": "Buy", "FromGrade": "", "Action": "init", "currentPriceTarget": 0.0,
      "priorPriceTarget": 0.0}],
    index=pd.to_datetime(["2026-12-14", "2026-11-01"]))


def bajar(simbolo):
    return {"info": INFO, "reparto": REPARTO, "casas": CASAS.sort_index()}  # desordenado a propósito


def test_objetivo_y_distancias():
    o = analistas.ficha("ABC", bajar)["objetivo"]
    assert (o["medio"], o["minimo"], o["analistas"]) == (220.0, 150.0, 30)
    assert o["distancia"]["medio"] == pytest.approx(10.0)
    assert o["distancia"]["minimo"] == pytest.approx(-25.0)
    assert o["distancia"]["maximo"] == pytest.approx(50.0)


def test_reparto_usa_el_periodo_actual_y_suma_100():
    r = analistas.ficha("ABC", bajar)["reparto"]
    assert [x["n"] for x in r] == [5, 15, 8, 1, 1]
    assert sum(x["pct"] for x in r) == pytest.approx(100)


def test_casas_recientes_primero_y_traducidas():
    f = analistas.ficha("ABC", bajar)
    a, b = f["casas"]
    assert f["ultimo_cambio"] == "2026-12-14" and a["casa"] == "Banco A"
    assert (a["accion"], a["de"], a["a"]) == ("Sube la recomendación", "Mantener (Neutral)", "Comprar (Outperform)")
    assert a["cambio_objetivo"] == pytest.approx(25.0)
    assert (b["accion"], b["de"], b["a"], b["objetivo"], b["cambio_objetivo"]) == ("Inicia cobertura", None, "Comprar", None, None)


def test_consenso_traducido():
    f = analistas.ficha("ABC", bajar)
    assert (f["consenso"], f["valoracion_media"]) == ("Comprar", 2.0)


def test_sin_datos_de_analistas_no_se_inventa_nada():
    f = analistas.ficha("ABC", lambda s: {"info": {"quoteType": "EQUITY", "currentPrice": 5.0}, "reparto": None, "casas": None})
    assert (f["objetivo"], f["reparto"], f["casas"], f["consenso"], f["valoracion_media"]) == (None, None, [], None, None)


def test_sin_precio_no_hay_distancias():
    info = {**INFO, "currentPrice": None, "regularMarketPrice": None}
    o = analistas.ficha("ABC", lambda s: {"info": info})["objetivo"]
    assert o["medio"] == 220.0 and o["distancia"]["medio"] is None


@pytest.mark.parametrize("grado,esperado", [("Buy", "Comprar"), ("Hold", "Mantener"), ("Underweight", "Vender (Underweight)"),
                                            ("Equal-Weight", "Mantener (Equal-Weight)"), ("Raro", "Raro"), ("", None), (None, None)])
def test_grados(grado, esperado):
    assert analistas.traducir_grado(grado) == esperado


cliente = TestClient(app, base_url="http://127.0.0.1")


@pytest.mark.parametrize("error,codigo", [(NoEncontrada, 404), (SinCupo, 429), (FalloFuente, 502)])
def test_errores_de_la_api(monkeypatch, error, codigo):
    def falla(s):
        raise error

    monkeypatch.setattr(analistas, "ficha", falla)
    assert cliente.get("/api/analistas/ABC").status_code == codigo


def test_api_valida_el_codigo():
    assert cliente.get("/api/analistas/a;b").status_code == 422
