import json
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app import chicharros, diario, radar
from app import seguimiento as seg
from app.main import app
from app.precios import FalloFuente, SinCupo

MADRID = radar.MADRID
LUNES = datetime(2026, 12, 21, 18, 30, tzinfo=MADRID)
SABADO = datetime(2026, 12, 19, 18, 30, tzinfo=MADRID)
cliente = TestClient(app, base_url="http://127.0.0.1")


@pytest.fixture(autouse=True)
def aislada(monkeypatch, tmp_path):
    monkeypatch.setattr(radar, "RUTA", tmp_path / "r.db")
    monkeypatch.setattr(radar, "RUTA_ES", tmp_path / "r_es.db")
    monkeypatch.setattr(chicharros, "RUTA", tmp_path / "c.db")
    monkeypatch.setattr(diario, "RUTA", tmp_path / "d.db")
    monkeypatch.setattr(seg, "RUTA", tmp_path / "s.db")  # la lista de seguimiento real no se toca
    seg.olvidar_tabla()
    monkeypatch.setattr(diario, "RUTA_BLOQUEO", tmp_path / "d.lock")


@contextmanager
def sin_bloqueo():
    yield


def busqueda_lista(n=2, clave="es"):
    def f(c, ahora):
        t = radar.Trabajo()
        # guarda de verdad, como haría la búsqueda real
        resultados = [{"simbolo": f"A{i}", "nombre": "A", "precio": 1.0, "moneda": "EUR", "nota": 70, "horizonte": "2 a 12 semanas"} for i in range(n)]
        t.busqueda = radar.guardar({"mercado": c}, resultados, ahora, c) if c != "chicharros" else chicharros.guardar({"x": 1}, [
            {"simbolo": f"A{i}", "nombre": "A", "precio": 1.0, "moneda": "USD", "nota": 70, "horizonte": "1 a 20 días", "potencial": {"puntos": 5}, "peligro": {"puntos": 3}} for i in range(n)], ahora)
        t.fase = "listo"
        return t
    return f


def correr(clave="es", ahora=LUNES, abierto=lambda i, h: True, ya=lambda c: None, lanzar=None):
    return diario.ejecutar(clave, ahora, abierto=abierto, ya_hecha=ya, lanzar_busqueda=lanzar or busqueda_lista(), bloqueo=sin_bloqueo)


def test_hecha_guarda_senales_y_deja_registro():
    r = correr()
    assert r["resultado"] == "hecha" and r["senales"] == 2
    f = diario.ultimas()
    assert len(f) == 1 and f[0]["clave"] == "es" and f[0]["resultado"] == "hecha" and f[0]["dia"] == "2026-12-21"
    assert radar.ultima("es")["id"] is not None


def _en_lista(*simbolos):
    for x in simbolos:
        seg.agregar({"simbolo": x, "nombre": x, "tipo": "accion", "moneda": "EUR", "bolsa": "MCE", "tambien": []})


def test_dice_cuales_de_las_que_salen_estan_en_tu_lista():
    _en_lista("A1", "ZZZ")
    r = correr()
    assert r["resultado"] == "hecha" and r["senales"] == 2
    assert r["detalle"] == "De tu lista: A1."
    assert diario.ultimas()[0]["detalle"] == "De tu lista: A1."


def test_si_ninguna_es_de_tu_lista_lo_dice():
    _en_lista("ZZZ")
    assert correr()["detalle"] == "Ninguna es de tu lista."


def test_con_la_lista_vacia_no_habla_de_ella():
    assert correr()["detalle"] is None


def test_con_chicharros_tambien_cuenta_lo_de_tu_lista():
    _en_lista("A0")
    r = correr("chicharros", ahora=datetime(2026, 12, 21, 22, 45, tzinfo=MADRID))
    assert r["detalle"] == "De tu lista: A0."


def test_si_falla_leer_la_lista_la_busqueda_sigue_hecha(monkeypatch):
    def rota():
        raise RuntimeError("lista ilegible")
    monkeypatch.setattr(seg, "codigos", rota)
    r = correr()
    assert r["resultado"] == "hecha" and r["senales"] == 2 and r["detalle"] is None


def test_sin_senales_no_dice_nada_de_la_lista():
    _en_lista("A1")
    assert correr(lanzar=busqueda_lista(0))["detalle"] is None


def test_chicharros_tambien_guarda():
    r = correr("chicharros", ahora=datetime(2026, 12, 21, 22, 45, tzinfo=MADRID))
    assert r["resultado"] == "hecha" and r["senales"] == 2


def test_fin_de_semana_no_busca_ni_consulta_yahoo():
    def no(i, h):
        raise AssertionError("no debe consultar")
    llamadas = []
    r = correr(ahora=SABADO, abierto=no, lanzar=lambda c, a: llamadas.append(c))
    assert r["resultado"] == "cerrado" and not llamadas


def test_festivo_sin_vela_de_hoy():
    r = correr(abierto=lambda i, h: False)
    assert r["resultado"] == "cerrado" and "festivo" in r["detalle"]
    assert radar.ultima("es") is None


def test_pide_la_vela_del_indice_correcto():
    pedidos = []
    correr("es", abierto=lambda i, h: pedidos.append(i) or True)
    correr("us", ahora=datetime(2026, 12, 21, 22, 30, tzinfo=MADRID), abierto=lambda i, h: pedidos.append(i) or True)
    assert pedidos == ["^IBEX", "^GSPC"]


def test_ya_hecha_hoy_no_repite():
    llamadas = []
    r = correr(ya=lambda c: date(2026, 12, 21), lanzar=lambda c, a: llamadas.append(c))
    assert r["resultado"] == "ya_hecha" and not llamadas


def test_busqueda_de_otro_dia_si_se_hace():
    r = correr(ya=lambda c: date(2026, 12, 18))
    assert r["resultado"] == "hecha"


def test_yahoo_limita_al_comprobar_no_reintenta():
    def cupo(i, h):
        raise SinCupo
    llamadas = []
    r = correr(abierto=cupo, lanzar=lambda c, a: llamadas.append(c))
    assert r["resultado"] == "error" and "limitado" in r["detalle"] and not llamadas


def test_yahoo_cae_al_comprobar():
    def cae(i, h):
        raise FalloFuente("sin red")
    r = correr(abierto=cae)
    assert r["resultado"] == "error" and "sin red" in r["detalle"]


def test_la_busqueda_falla_y_se_anota_el_motivo():
    def mal(c, a):
        t = radar.Trabajo()
        t.fase, t.mensaje = "error", "Yahoo Finance ha limitado las consultas por un rato."
        return t
    r = correr(lanzar=mal)
    assert r["resultado"] == "error" and "limitado" in r["detalle"]
    assert diario.ultimas()[0]["resultado"] == "error"


def test_busqueda_cancelada_cuenta_como_error():
    def corta(c, a):
        t = radar.Trabajo()
        t.fase = "cancelado"
        return t
    assert correr(lanzar=corta)["resultado"] == "error"


def test_otra_busqueda_en_marcha_se_salta():
    @contextmanager
    def ocupado():
        raise diario.Ocupada
        yield
    r = diario.ejecutar("es", LUNES, abierto=lambda i, h: True, ya_hecha=lambda c: None, lanzar_busqueda=busqueda_lista(), bloqueo=ocupado)
    assert r["resultado"] == "error" and "30 minutos" in r["detalle"]


def test_clave_desconocida():
    with pytest.raises(ValueError):
        diario.ejecutar("xx", LUNES)


def test_la_hora_se_lee_en_madrid_aunque_el_equipo_este_en_otra():
    # 22:30 en Madrid es 21:30 UTC: el día debe ser el de Madrid
    ahora = datetime(2026, 12, 21, 23, 50, tzinfo=MADRID)
    assert correr("us", ahora=ahora)["resultado"] == "hecha"
    assert diario.ultimas()[0]["dia"] == "2026-12-21"


# --- candado -------------------------------------------------------------------------------------

def test_candado_serializa_dos_busquedas(tmp_path):
    ruta = tmp_path / "x.lock"
    orden = []

    def trabajo(nombre, pausa):
        with diario._bloqueo(esperar=5, ruta=ruta, pausa=0.02):
            orden.append(f"entra {nombre}")
            time.sleep(pausa)
            orden.append(f"sale {nombre}")

    a = threading.Thread(target=trabajo, args=("a", 0.2))
    b = threading.Thread(target=trabajo, args=("b", 0.0))
    a.start(); time.sleep(0.05); b.start(); a.join(); b.join()
    assert orden == ["entra a", "sale a", "entra b", "sale b"]
    assert not ruta.exists()


def test_candado_se_rinde_si_no_se_libera(tmp_path):
    ruta = tmp_path / "x.lock"
    with diario._bloqueo(esperar=1, ruta=ruta, pausa=0.02):
        with pytest.raises(diario.Ocupada):
            with diario._bloqueo(esperar=0.1, ruta=ruta, pausa=0.02):
                pass
    assert not ruta.exists()


def test_candado_abandonado_se_recupera(tmp_path, monkeypatch):
    ruta = tmp_path / "x.lock"
    ruta.write_text("")
    viejo = time.time() - diario.BLOQUEO_VIEJO - 60
    import os
    os.utime(ruta, (viejo, viejo))
    with diario._bloqueo(esperar=1, ruta=ruta, pausa=0.02):
        pass


def test_el_candado_se_suelta_aunque_la_busqueda_reviente(tmp_path):
    ruta = tmp_path / "x.lock"
    with pytest.raises(RuntimeError):
        with diario._bloqueo(esperar=1, ruta=ruta, pausa=0.02):
            raise RuntimeError
    assert not ruta.exists()


# --- vela de hoy ---------------------------------------------------------------------------------

def test_vela_de_hoy_con_datos_reales_simulados(monkeypatch):
    import pandas as pd
    df = pd.DataFrame({"Close": [1, 2]}, index=pd.to_datetime(["2026-12-17", "2026-12-18"]))
    monkeypatch.setattr(diario.yf, "download", lambda *a, **k: df)
    assert diario.vela_de_hoy("^IBEX", date(2026, 12, 18)) is True
    assert diario.vela_de_hoy("^IBEX", date(2026, 12, 21)) is False


def test_vela_de_hoy_sin_datos_es_fallo(monkeypatch):
    import pandas as pd
    monkeypatch.setattr(diario.yf, "download", lambda *a, **k: pd.DataFrame())
    with pytest.raises(FalloFuente):
        diario.vela_de_hoy("^IBEX", date(2026, 12, 18))


def test_vela_de_hoy_limite_de_yahoo(monkeypatch):
    from yfinance.exceptions import YFRateLimitError

    def cupo(*a, **k):
        raise YFRateLimitError()
    monkeypatch.setattr(diario.yf, "download", cupo)
    with pytest.raises(SinCupo):
        diario.vela_de_hoy("^IBEX", date(2026, 12, 18))


# --- fecha de la última búsqueda -----------------------------------------------------------------

def test_fecha_ultima_busqueda_en_hora_de_madrid():
    assert diario.fecha_ultima_busqueda("es") is None
    radar.guardar({"x": 1}, [], datetime(2026, 12, 21, 0, 30, tzinfo=MADRID), "es")
    assert diario.fecha_ultima_busqueda("es") == date(2026, 12, 21)
    assert diario.fecha_ultima_busqueda("us") is None


# --- programa de línea de órdenes ---------------------------------------------------------------

def test_main_codigos_de_salida(monkeypatch, capsys):
    monkeypatch.setattr(diario, "ejecutar", lambda c: {"clave": c, "resultado": "hecha", "senales": 3, "detalle": None})
    assert diario.main(["es"]) == 0 and "3 señales" in capsys.readouterr().out
    monkeypatch.setattr(diario, "ejecutar", lambda c: {"clave": c, "resultado": "error", "senales": None, "detalle": "x"})
    assert diario.main(["us"]) == 1
    assert diario.main([]) == 2 and diario.main(["xx"]) == 2


# --- endpoint ------------------------------------------------------------------------------------

def test_endpoint_diario():
    correr()
    r = cliente.get("/api/diario")
    assert r.status_code == 200
    j = r.json()
    assert [t["clave"] for t in j["tareas"]] == ["es", "us", "chicharros"]
    assert [t["hora"] for t in j["tareas"]] == ["18:30", "22:30", "22:45"]
    assert j["ejecuciones"][0]["resultado"] == "hecha"
