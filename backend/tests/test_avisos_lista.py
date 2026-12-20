from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app import avisos_lista as av
from app import chicharros, radar
from app import seguimiento as s
from app.main import app

MADRID = radar.MADRID
cliente = TestClient(app, base_url="http://127.0.0.1")


@pytest.fixture(autouse=True)
def aislada(monkeypatch, tmp_path):
    monkeypatch.setattr(radar, "RUTA", tmp_path / "r.db")
    monkeypatch.setattr(radar, "RUTA_ES", tmp_path / "r_es.db")
    monkeypatch.setattr(chicharros, "RUTA", tmp_path / "c.db")
    monkeypatch.setattr(s, "RUTA", tmp_path / "s.db")
    s.olvidar_tabla()


def en_lista(simbolo, tambien=()):
    s.agregar({"simbolo": simbolo, "nombre": simbolo, "tipo": "accion", "moneda": "USD", "bolsa": "NMS",
               "tambien": [{"simbolo": t, "bolsa": "X"} for t in tambien]})


def senal(simbolo, nota=70):
    return {"simbolo": simbolo, "nombre": simbolo, "precio": 10.0, "moneda": "USD", "nota": nota, "horizonte": "2 a 12 semanas"}


def chicha(simbolo, potencial=6):
    return {"simbolo": simbolo, "nombre": simbolo, "precio": 3.0, "moneda": "USD", "horizonte": "1 a 20 días",
            "potencial": {"puntos": potencial}, "peligro": {"puntos": 4}}


def dia(d, h=18):
    return datetime(2026, 12, d, h, 30, tzinfo=MADRID)


# ---------------------------------------------------------------- la ventana de 5 días hábiles

@pytest.mark.parametrize("hoy,esperado", [
    (date(2026, 12, 21), date(2026, 12, 15)),  # lunes: lunes, viernes, jueves, miércoles y martes
    (date(2026, 12, 23), date(2026, 12, 17)),  # miércoles
    (date(2026, 12, 20), date(2026, 12, 14)),  # domingo: de lunes a viernes
    (date(2026, 12, 19), date(2026, 12, 14)),  # sábado
])
def test_ventana_de_cinco_dias_habiles(hoy, esperado):
    assert av.desde_dias_habiles(hoy) == esperado


# ---------------------------------------------------------------- qué ha salido

def test_marca_lo_que_salio_dentro_de_la_ventana_y_no_lo_anterior():
    en_lista("AAPL")
    en_lista("MSFT")
    radar.guardar({}, [senal("AAPL", 72)], dia(18), "us")
    radar.guardar({}, [senal("MSFT", 65)], dia(10), "us")  # demasiado antigua
    r = av.recientes(hoy=date(2026, 12, 21))
    assert list(r["avisos"]) == ["AAPL"]
    a = r["avisos"]["AAPL"][0]
    assert a == {"lista": "radar_us", "nombre_lista": "Radar de EE. UU.", "simbolo": "AAPL", "fecha": "2026-12-18",
                 "nota": 72, "tipo_nota": "nota"}
    assert r["desde"] == "2026-12-15" and r["hasta"] == "2026-12-21" and r["sesiones"] == 5


def test_reconoce_el_codigo_de_otra_bolsa_y_lo_pone_en_la_fila_principal():
    en_lista("SAN.MC", tambien=["SAN"])
    radar.guardar({}, [senal("SAN")], dia(17), "us")
    r = av.recientes(hoy=date(2026, 12, 21))
    assert list(r["avisos"]) == ["SAN.MC"] and r["avisos"]["SAN.MC"][0]["simbolo"] == "SAN"


def test_una_entrada_por_lista_la_mas_reciente_y_varias_listas_a_la_vez():
    en_lista("AAPL")
    radar.guardar({}, [senal("AAPL", 60)], dia(16), "us")
    radar.guardar({}, [senal("AAPL", 75)], dia(18), "us")
    radar.guardar({}, [senal("AAPL", 68)], dia(17), "es")
    chicharros.guardar({}, [chicha("AAPL", 7)], dia(18, 22))
    a = av.recientes(hoy=date(2026, 12, 21))["avisos"]["AAPL"]
    assert [(x["lista"], x["nota"], x["fecha"]) for x in a] == [
        ("radar_us", 75, "2026-12-18"), ("chicharros", 7, "2026-12-18"), ("radar_es", 68, "2026-12-17")]
    assert [x["tipo_nota"] for x in a] == ["nota", "potencial", "nota"]


def test_lo_que_no_esta_en_la_lista_no_aparece_y_con_lista_vacia_no_hay_nada():
    radar.guardar({}, [senal("NVDA")], dia(18), "us")
    assert av.recientes(hoy=date(2026, 12, 21))["avisos"] == {}
    en_lista("AAPL")
    assert av.recientes(hoy=date(2026, 12, 21))["avisos"] == {}


def test_no_cambia_ninguna_busqueda_guardada():
    en_lista("AAPL")
    radar.guardar({}, [senal("AAPL")], dia(18), "us")
    antes = radar.senales_guardadas("us")
    av.recientes(hoy=date(2026, 12, 21))
    assert radar.senales_guardadas("us") == antes


def test_ruta_de_la_api():
    en_lista("AAPL")
    radar.guardar({}, [senal("AAPL")], datetime.now(MADRID), "us")
    r = cliente.get("/api/seguimiento/avisos")
    assert r.status_code == 200
    d = r.json()
    assert "AAPL" in d["avisos"] and d["fuente"] == av.FUENTE
