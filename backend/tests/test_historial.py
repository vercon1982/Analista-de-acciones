from datetime import date, datetime

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import chicharros, historial, radar
from app.main import app
from app.precios import FalloFuente, SinCupo

HOY = date(2026, 12, 18)
cliente = TestClient(app, base_url="http://127.0.0.1")


@pytest.fixture(autouse=True)
def aislada(monkeypatch, tmp_path):
    monkeypatch.setattr(radar, "RUTA", tmp_path / "r.db")
    monkeypatch.setattr(radar, "RUTA_ES", tmp_path / "r_es.db")
    monkeypatch.setattr(chicharros, "RUTA", tmp_path / "c.db")  # nunca se tocan las búsquedas reales del usuario
    historial._memoria.clear()


def serie(valores, fin="2026-12-17"):
    return pd.Series([float(v) for v in valores], index=pd.bdate_range(end=fin, periods=len(valores)))


def senal(simbolo="AAA", creado="2026-12-01T12:00:00+01:00", precio=100.0, nota=70, tipos=("ruptura",), nivel=90.0, id_=1):
    return {"id": id_, "busqueda": 1, "simbolo": simbolo, "nombre": simbolo + " Inc", "creado": creado, "precio": precio,
            "moneda": "USD", "nota": nota, "tipos": list(tipos), "invalida": {"nivel": nivel, "motivo": "soporte"}}


def diario(desde="2026-11-27", cierres=()):
    return pd.Series([float(c) for c in cierres], index=pd.bdate_range(start=desde, periods=len(cierres)))


# --- medir ---------------------------------------------------------------------------------------

def test_medida_a_5_sesiones_frente_al_indice():
    # 1 dic = día de la señal (cierre 100). Cinco sesiones después: 8 dic.
    accion = diario("2026-11-30", [99, 100, 101, 102, 103, 104, 110, 111])
    indice = diario("2026-11-30", [5000, 5000, 5050, 5050, 5050, 5050, 5100, 5100])
    c = historial.medir(senal(), accion, indice, HOY)
    p = c["plazos"]["5"]
    assert p["estado"] == "medida"
    assert p["rentabilidad"] == pytest.approx(10.0)          # 100 → 110
    assert p["indice"] == pytest.approx(2.0)                 # 5000 → 5100
    assert p["exceso"] == pytest.approx(8.0)
    assert p["acierto"] is True


def test_falla_si_el_indice_sube_mas():
    accion = diario("2026-11-30", [99, 100, 100, 100, 100, 100, 101, 101])
    indice = diario("2026-11-30", [5000, 5000, 5100, 5200, 5300, 5400, 5500, 5500])
    p = historial.medir(senal(), accion, indice, HOY)["plazos"]["5"]
    assert p["estado"] == "medida" and p["rentabilidad"] > 0 and p["acierto"] is False


def test_pendiente_cuando_faltan_sesiones():
    accion = diario("2026-11-30", [99, 100, 101, 102])
    indice = diario("2026-11-30", [5000] * 4)
    c = historial.medir(senal(), accion, indice, date(2026, 12, 4))
    assert c["plazos"]["5"] == {"estado": "pendiente", "faltan": 3}
    assert c["plazos"]["20"]["estado"] == "pendiente"
    assert c["plazos"]["60"]["estado"] == "pendiente"


def test_sin_datos_si_yahoo_no_devuelve_la_accion():
    c = historial.medir(senal(), None, diario("2026-11-30", [5000] * 10), HOY)
    assert all(p["estado"] == "sin_datos" for p in c["plazos"].values())


def test_dejo_de_cotizar_no_se_queda_pendiente_para_siempre():
    # La última vela es de principios de diciembre y hoy es 18: no son sesiones que "faltan", es que no hay datos.
    accion = diario("2026-11-30", [99, 100, 101, 102])
    c = historial.medir(senal(), accion, diario("2026-11-30", [5000] * 4), HOY)
    assert all(p["estado"] == "sin_datos" for p in c["plazos"].values())


def test_senal_anterior_al_primer_dato_es_sin_datos():
    accion = diario("2026-12-10", [100] * 10)
    c = historial.medir(senal(creado="2026-12-01T12:00:00+01:00"), accion, diario("2026-12-01", [5000] * 20), HOY)
    assert all(p["estado"] == "sin_datos" for p in c["plazos"].values())


def test_senal_en_fin_de_semana_usa_el_ultimo_cierre_anterior():
    accion = diario("2026-11-26", [95, 100, 101, 102, 103, 104, 105, 106, 107])  # 26,27,30,1,2,3,4,7,8
    indice = diario("2026-11-26", [5000] * 9)
    c = historial.medir(senal(creado="2026-11-28T12:00:00+01:00"), accion, indice, HOY)  # sábado → cierre del 27 (100)
    assert c["plazos"]["5"]["rentabilidad"] == pytest.approx(5.0)  # base: viernes 27 (100); cinco sesiones después es el 4 de dic (105)


def test_invalidada_si_cerro_por_debajo_del_nivel():
    accion = diario("2026-11-30", [99, 100, 98, 89, 95, 99, 100, 101])
    c = historial.medir(senal(nivel=90.0), accion, diario("2026-11-30", [5000] * 8), HOY)
    assert c["invalidada"] == {"sesion": 2, "fecha": "2026-12-03"}


def test_no_invalidada_si_se_mantuvo():
    accion = diario("2026-11-30", [99, 100, 98, 95, 95, 99, 100, 101])
    assert historial.medir(senal(nivel=90.0), accion, diario("2026-11-30", [5000] * 8), HOY)["invalidada"] is None


def test_un_split_no_falsea_la_invalidacion():
    # La acción hizo un split 2x: Yahoo ajusta la historia y el cierre del día de la señal pasa de 100 a 50.
    accion = diario("2026-11-30", [49.5, 50, 51, 52, 53, 54, 55, 56])
    c = historial.medir(senal(precio=100.0, nivel=90.0), accion, diario("2026-11-30", [5000] * 8), HOY)
    assert c["invalidada"] is None
    assert c["plazos"]["5"]["rentabilidad"] == pytest.approx(10.0)


# --- resumen -----------------------------------------------------------------------------------------

def caso(n_exceso=None, rent=None, estado="medida", faltan=None):
    if estado == "medida":
        p = {"estado": "medida", "rentabilidad": rent, "indice": rent - n_exceso, "exceso": n_exceso, "acierto": n_exceso > 0}
    elif estado == "pendiente":
        p = {"estado": "pendiente", "faltan": faltan}
    else:
        p = {"estado": "sin_datos"}
    return {"plazos": {"5": p, "20": {"estado": "pendiente", "faltan": 10}, "60": {"estado": "pendiente", "faltan": 50}}}


def test_resumen_cuenta_aciertos_y_medias():
    casos = [caso(5, 8), caso(-1, 2), caso(3, -2)]
    r = historial.resumir(casos)["5"]
    assert r["medidas"] == 3 and r["aciertos"] == 2
    assert r["pct_acierto"] == pytest.approx(200 / 3)
    assert r["pct_positivas"] == pytest.approx(200 / 3)
    assert r["rent_media"] == pytest.approx(8 / 3)
    assert r["rent_mediana"] == pytest.approx(2.0)
    assert r["exceso_medio"] == pytest.approx(7 / 3)


def test_sin_datos_cuenta_como_fallo_en_el_porcentaje():
    r = historial.resumir([caso(5, 8), caso(estado="sin_datos")])["5"]
    assert r["medidas"] == 1 and r["sin_datos"] == 1
    assert r["pct_acierto"] == pytest.approx(50.0)   # 1 acierto de 2, no 1 de 1
    assert r["rent_media"] == pytest.approx(8.0)    # el promedio solo usa los medidos


def test_pendientes_no_cuentan_ni_como_acierto_ni_como_fallo():
    r = historial.resumir([caso(5, 8), caso(estado="pendiente", faltan=3), caso(estado="pendiente", faltan=1)])["5"]
    assert r["pendientes"] == 2 and r["pct_acierto"] == pytest.approx(100.0) and r["faltan_min"] == 1


def test_sin_casos_medidos_no_inventa_cifras():
    r = historial.resumir([caso(estado="pendiente", faltan=4)])["5"]
    assert r["pct_acierto"] is None and r["rent_media"] is None and r["rent_mediana"] is None
    assert r["muestra_pequena"] is True


def test_muestra_pequena_hasta_50_casos():
    assert historial.resumir([caso(1, 1)] * 49)["5"]["muestra_pequena"] is True
    assert historial.resumir([caso(1, 1)] * 50)["5"]["muestra_pequena"] is False


# --- ficha completa ----------------------------------------------------------------------------------

def test_ficha_vacia_sin_senales():
    f = historial.ficha(leer=lambda: [], cierres=lambda *a: {}, hoy=HOY)
    assert f["vacio"] is True and f["casos"] == []


def test_ficha_agrupa_por_tipo_y_por_nota():
    senales = [senal("AAA", nota=65, tipos=("ruptura", "resultados"), id_=1), senal("BBB", nota=75, tipos=("retroceso",), id_=2)]
    cierres = {"AAA": diario("2026-11-30", [99, 100, 101, 102, 103, 104, 110, 111]),
               "BBB": diario("2026-11-30", [99, 100, 99, 98, 97, 96, 95, 94]),
               "^GSPC": diario("2026-11-30", [5000] * 8)}
    f = historial.ficha(leer=lambda: senales, cierres=lambda s, d: cierres, hoy=HOY)
    claves = {g["clave"]: g for g in f["por_senal"]}
    assert set(claves) == {"ruptura", "resultados", "retroceso"} and "directivos" not in claves
    assert claves["ruptura"]["plazos"]["5"]["aciertos"] == 1
    assert claves["retroceso"]["plazos"]["5"]["aciertos"] == 0
    notas = {g["clave"]: g["casos"] for g in f["por_nota"]}
    assert notas == {"60-69": 1, "70+": 1}
    assert f["resumen"]["5"]["medidas"] == 2 and f["muestra_minima"] == 50
    assert [c["simbolo"] for c in f["casos"]] == ["BBB", "AAA"]  # misma fecha: el de id mayor primero


def test_ficha_falla_si_no_hay_indice():
    with pytest.raises(FalloFuente):
        historial.ficha(leer=lambda: [senal()], cierres=lambda s, d: {"AAA": diario("2026-11-30", [100] * 8)}, hoy=HOY)


def test_descarga_vacia_marca_todo_sin_datos_si_hay_indice():
    f = historial.ficha(leer=lambda: [senal()], cierres=lambda s, d: {"^GSPC": diario("2026-11-30", [5000] * 8)}, hoy=HOY)
    assert all(p["estado"] == "sin_datos" for p in f["casos"][0]["plazos"].values())


# --- guardado real y API -------------------------------------------------------------------------------

def _guardar_una():
    r = {"simbolo": "AAA", "nombre": "AAA Inc", "precio": 100.0, "moneda": "USD", "nota": 72, "horizonte": "2 a 12 semanas",
         "senales": [{"tipo": "ruptura", "texto": "x"}, {"tipo": "estimaciones", "texto": "y"}],
         "invalida": {"nivel": 92.0, "motivo": "soporte"}}
    radar.guardar({"universo": 1}, [r], datetime(2026, 12, 1, 12, 0, tzinfo=radar.MADRID))


def test_senales_guardadas_trae_tipos_y_nivel():
    _guardar_una()
    s = radar.senales_guardadas()
    assert len(s) == 1 and s[0]["tipos"] == ["estimaciones", "ruptura"] and s[0]["invalida"]["nivel"] == 92.0
    assert s[0]["creado"].startswith("2026-12-01") and s[0]["nota"] == 72


def test_api_historial_vacio(monkeypatch):
    monkeypatch.setattr(historial, "descargar_cierres", lambda *a: {})
    r = cliente.get("/api/historial")
    assert r.status_code == 200 and r.json()["vacio"] is True


def test_api_historial_con_datos(monkeypatch):
    _guardar_una()
    monkeypatch.setattr(historial, "descargar_cierres", lambda s, d: {
        "AAA": diario("2026-11-30", [99, 100, 101, 102, 103, 104, 110, 111, 112, 113]), "^GSPC": diario("2026-11-30", [5000] * 10)})
    r = cliente.get("/api/historial")
    assert r.status_code == 200 and r.json()["vacio"] is False and len(r.json()["casos"]) == 1


def test_api_historial_errores(monkeypatch):
    _guardar_una()
    def cupo(*a): raise SinCupo()
    def fallo(*a): raise FalloFuente("x")
    monkeypatch.setattr(historial, "descargar_cierres", cupo)
    assert cliente.get("/api/historial").status_code == 429
    monkeypatch.setattr(historial, "descargar_cierres", fallo)
    assert cliente.get("/api/historial").status_code == 502


# --- Chicharros: sus propios plazos (1, 5 y 20), su índice (Russell 2000) y sus desgloses ----------------------------

def test_chicharros_se_miden_a_1_5_y_20_frente_al_russell():
    s = senal("CCC", nota=6, tipos=("resultados", "acuerdo"))
    cierres = {"CCC": diario("2026-11-30", [99, 100, 112, 113, 114, 115, 116, 117]),
               "^RUT": diario("2026-11-30", [2000, 2000, 2020, 2020, 2020, 2020, 2020, 2020])}
    f = historial.ficha(leer=lambda: [s], cierres=lambda sim, d: cierres, hoy=HOY, modo="chicharros")
    assert f["horizontes"] == [1, 5, 20] and f["indice"] == "Russell 2000" and f["modo"] == "chicharros"
    plazos = f["casos"][0]["plazos"]
    assert set(plazos) == {"1", "5", "20"}
    assert plazos["1"]["estado"] == "medida" and plazos["1"]["rentabilidad"] == pytest.approx(12.0) and plazos["1"]["acierto"] is True
    assert plazos["20"]["estado"] == "pendiente"
    assert {g["clave"] for g in f["por_senal"]} == {"resultados", "acuerdo"}
    assert [g["clave"] for g in f["por_nota"]] == ["5-6"] and f["etiqueta_tramos"] == "Por potencial"


def test_chicharros_pide_el_russell_y_no_el_sp500():
    pedidos = []
    def cierres(sim, d):
        pedidos.append(list(sim))
        return {"^RUT": diario("2026-11-30", [2000] * 8)}
    historial.ficha(leer=lambda: [senal("CCC")], cierres=cierres, hoy=HOY, modo="chicharros")
    assert "^RUT" in pedidos[0] and "^GSPC" not in pedidos[0]


def test_ficha_vacia_de_chicharros_dice_sus_plazos():
    f = historial.ficha(leer=lambda: [], cierres=lambda *a: {}, hoy=HOY, modo="chicharros")
    assert f["vacio"] is True and f["horizontes"] == [1, 5, 20]


def test_api_historial_por_tipo(monkeypatch):
    monkeypatch.setattr(historial, "descargar_cierres", lambda s, d: {})
    assert cliente.get("/api/historial?tipo=chicharros").json()["modo"] == "chicharros"
    assert cliente.get("/api/historial").json()["modo"] == "radar"
    assert cliente.get("/api/historial?tipo=otra").status_code == 400


def test_memoria_separada_por_tipo(monkeypatch):
    llamadas = []
    monkeypatch.setattr(historial, "descargar_cierres", lambda s, d: llamadas.append(1) or {})
    cliente.get("/api/historial?tipo=radar")
    cliente.get("/api/historial?tipo=chicharros")
    assert cliente.get("/api/historial?tipo=chicharros").status_code == 200



# --- una sola vez por empresa cada 5 sesiones ----------------------------------------------------------------------

INDICE_LARGO = diario("2026-11-27", [5000] * 16)   # sesiones del 27 nov al 18 dic


def test_la_misma_empresa_dentro_de_5_sesiones_cuenta_una_vez():
    s = [senal(id_=1, creado="2026-12-01T12:00:00+01:00"), senal(id_=2, creado="2026-12-03T12:00:00+01:00"),
         senal(id_=3, creado="2026-12-04T12:00:00+01:00")]
    unicas, rep = historial.agrupar(s, INDICE_LARGO)
    assert [x["id"] for x in unicas] == [1] and rep == {1: 2}   # la primera es el caso, las otras son repeticiones suyas


def test_pasadas_5_sesiones_es_un_caso_nuevo_y_la_ventana_arranca_de_nuevo():
    # 1 dic → 8 dic son exactamente 5 sesiones (2, 3, 4, 7, 8): ya no es la misma idea
    s = [senal(id_=1, creado="2026-12-01T12:00:00+01:00"), senal(id_=2, creado="2026-12-07T12:00:00+01:00"),
         senal(id_=3, creado="2026-12-08T12:00:00+01:00"), senal(id_=4, creado="2026-12-09T12:00:00+01:00")]
    unicas, rep = historial.agrupar(s, INDICE_LARGO)
    assert [x["id"] for x in unicas] == [1, 3] and rep == {1: 1, 3: 1}   # 7 dic repite a 1; 9 dic repite a 3


def test_empresas_distintas_no_se_agrupan_y_el_orden_no_importa():
    s = [senal("BBB", id_=3, creado="2026-12-02T12:00:00+01:00"), senal("AAA", id_=1, creado="2026-12-01T12:00:00+01:00"),
         senal("AAA", id_=2, creado="2026-12-01T18:00:00+01:00")]
    unicas, rep = historial.agrupar(s, INDICE_LARGO)
    assert sorted(x["id"] for x in unicas) == [1, 3] and rep[1] == 1 and rep[3] == 0


def test_las_sesiones_de_hoy_sin_vela_se_cuentan_como_dias_laborables():
    corto = diario("2026-12-10", [5000] * 3)   # última vela: 14 dic (lunes); hoy sería martes 15 sin vela aún
    s = [senal(id_=1, creado="2026-12-14T12:00:00+01:00"), senal(id_=2, creado="2026-12-15T12:00:00+01:00"),
         senal(id_=3, creado="2026-12-21T12:00:00+01:00")]   # 21 dic = 5 laborables después del 14
    unicas, _ = historial.agrupar(s, corto)
    assert [x["id"] for x in unicas] == [1, 3]


def test_la_ficha_mide_solo_los_casos_y_dice_cuantas_repeticiones_agrupo():
    accion = diario("2026-11-27", [100] * 16)
    datos = {"AAA": accion, "^GSPC": INDICE_LARGO}
    s = [senal(id_=1, creado="2026-12-01T12:00:00+01:00"), senal(id_=2, creado="2026-12-02T12:00:00+01:00"),
         senal("BBB", id_=3, creado="2026-12-02T12:00:00+01:00")]
    f = historial.ficha(leer=lambda: s, cierres=lambda sim, d: datos, hoy=HOY)
    assert f["guardadas"] == 3 and f["repetidas"] == 1 and f["ventana_sesiones"] == 5
    assert sorted(c["simbolo"] for c in f["casos"]) == ["AAA", "BBB"]
    assert {c["simbolo"]: c["repeticiones"] for c in f["casos"]} == {"AAA": 1, "BBB": 0}
    assert f["resumen"]["5"]["medidas"] + f["resumen"]["5"]["sin_datos"] + f["resumen"]["5"]["pendientes"] == 2


def test_ficha_vacia_trae_los_contadores_a_cero():
    f = historial.ficha(leer=lambda: [], cierres=lambda s, d: {}, hoy=HOY)
    assert f["vacio"] is True and f["guardadas"] == 0 and f["repetidas"] == 0


# --- Radar de España: mismos plazos, pero frente al IBEX 35 y con sus propias señales -----------------------------

def test_radar_espana_se_mide_frente_al_ibex():
    cierres = {"AAA": diario("2026-11-30", [99, 100, 101, 102, 103, 104, 110, 111]),
               "^IBEX": diario("2026-11-30", [10000, 10000, 10100, 10100, 10100, 10100, 10200, 10200])}
    f = historial.ficha(leer=lambda: [senal("AAA")], cierres=lambda s, d: cierres, hoy=HOY, modo="radar_es")
    assert f["indice"] == "IBEX 35" and f["horizontes"] == [5, 20, 60] and f["modo"] == "radar_es"
    p = f["casos"][0]["plazos"]["5"]
    assert p["rentabilidad"] == pytest.approx(10.0) and p["indice"] == pytest.approx(2.0) and p["acierto"] is True


def test_radar_espana_lee_sus_propias_senales_y_pide_el_ibex(monkeypatch):
    r = {"simbolo": "ITX.MC", "nombre": "Inditex", "precio": 50.0, "moneda": "EUR", "nota": 70, "horizonte": "2 a 12 semanas",
         "senales": [{"tipo": "ruptura", "texto": "x"}], "invalida": {"nivel": 45.0, "motivo": "soporte"}}
    radar.guardar({"universo": 1}, [r], datetime(2026, 12, 1, 12, 0, tzinfo=radar.MADRID), "es")
    assert radar.senales_guardadas() == [] and len(radar.senales_guardadas("es")) == 1   # no se mezclan
    pedidos = []
    monkeypatch.setattr(historial, "descargar_cierres", lambda s, d: pedidos.append(list(s)) or {"^IBEX": diario("2026-11-30", [10000] * 10)})
    j = cliente.get("/api/historial?tipo=radar_es").json()
    assert j["modo"] == "radar_es" and len(j["casos"]) == 1 and "^IBEX" in pedidos[0] and "^GSPC" not in pedidos[0]
    assert cliente.get("/api/historial?tipo=radar").json()["vacio"] is True
