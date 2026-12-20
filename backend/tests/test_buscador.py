import pytest
from fastapi.testclient import TestClient

from app import buscador
from app.main import app
from app.precios import FalloFuente, SinCupo


def yahoo(_):
    return [
        {"symbol": "SAN", "longname": "Banco Santander, S.A.", "exchange": "NYQ", "exchDisp": "NYSE", "quoteType": "EQUITY"},
        {"symbol": "SAN.MC", "longname": "Banco Santander, S.A.", "exchange": "MCE", "quoteType": "EQUITY"},
        {"symbol": "XSAN=F", "shortname": "Futuro", "quoteType": "FUTURE"},
    ]


def caido(_):
    raise FalloFuente("sin red")


def test_madrid_primero_sin_duplicados_ni_futuros():
    assert [r["simbolo"] for r in buscador.buscar("santander", yahoo)] == ["SAN.MC", "SAN"]


@pytest.mark.parametrize("texto", ["telefónica", "TELEFONICA", "  telefon "])
def test_tildes_mayusculas_y_nombre_a_medias(texto):
    assert buscador.buscar(texto, lambda _: [])[0]["simbolo"] == "TEF.MC"


def test_a_yahoo_le_llega_sin_tildes():
    recibido = []
    buscador.buscar("Nestlé", lambda q: recibido.append(q) or [])
    assert recibido == ["nestle"]


def test_inditex_aunque_yahoo_no_la_devuelva():
    assert buscador.buscar("inditex", lambda _: [])[0]["simbolo"] == "ITX.MC"


def test_si_yahoo_falla_quedan_los_atajos():
    assert buscador.buscar("inditex", caido)[0]["simbolo"] == "ITX.MC"


def test_si_yahoo_falla_sin_atajos_se_avisa():
    with pytest.raises(FalloFuente):
        buscador.buscar("nvidia", caido)


@pytest.mark.parametrize("error,codigo", [(SinCupo, 429), (FalloFuente, 502)])
def test_errores_de_la_api(monkeypatch, error, codigo):
    def falla(_):
        raise error
    monkeypatch.setattr(buscador, "buscar", falla)
    r = TestClient(app, base_url="http://127.0.0.1").get("/api/buscar", params={"q": "x"})
    assert r.status_code == codigo
