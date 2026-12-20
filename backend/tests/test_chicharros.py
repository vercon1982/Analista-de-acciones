import sqlite3
from contextlib import closing
from datetime import date, datetime

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import chicharros as ch
from app import radar
from app.main import app
from app.precios import FalloFuente, SinCupo

HOY = date(2026, 12, 18)
AHORA = datetime(2026, 12, 18, 12, 0, tzinfo=radar.MADRID)
cliente = TestClient(app, base_url="http://127.0.0.1")
CAB = {"X-Radar": "1"}


@pytest.fixture(autouse=True)
def aislada(monkeypatch, tmp_path):
    monkeypatch.setattr(ch, "RUTA", tmp_path / "c.db")
    ch._trabajos.clear()


def velas(cierres, margen=0.05):
    n = len(cierres)
    return pd.DataFrame({"Open": cierres, "High": [c + margen for c in cierres], "Low": [c - margen for c in cierres],
                         "Close": cierres, "Volume": [1_000_000.0] * n}, index=pd.bdate_range(end="2026-12-17", periods=n))


def historia(final=2.0, desde=1.8, n=60):
    paso = (final - desde) / (n - 1)
    return velas([desde + paso * i for i in range(n)])


def quote(simbolo="AAA", precio=2.0, cap=100e6, vol=5_000_000, medio=1_000_000, **extra):
    return {"symbol": simbolo, "quoteType": "EQUITY", "exchange": "NCM", "regularMarketPrice": precio, "marketCap": cap,
            "regularMarketVolume": vol, "averageDailyVolume3Month": medio, "longName": simbolo + " Inc", "currency": "USD", **extra}


def doc(formulario="8-K", dias=2, apartados=(), url="https://sec.gov/x"):
    d = date.fromordinal(HOY.toordinal() - dias).isoformat()
    return {"fecha": d, "formulario": formulario, "apartados": list(apartados), "descripcion": None, "url": url}


# --- primer filtro ------------------------------------------------------------------------------------------

def test_primer_filtro_aplica_las_reglas():
    quotes = [quote("OK"), quote("POCOVOL", vol=2_000_000), quote("GRANDE", cap=900e6), quote("PEQUE", cap=10e6),
              quote("POCODINERO", precio=0.1, vol=3_000_000, medio=500_000), quote("PUNTO.PR"), quote("OTC", exchange="PNK"),
              quote("ETF", quoteType="ETF"), quote("NOVOL", vol=None)]
    assert [q["symbol"] for q in ch.primer_filtro(quotes)] == ["OK"]


def test_primer_filtro_ordena_por_volumen_relativo_y_calcula_negociado():
    r = ch.primer_filtro([quote("A", vol=4_000_000), quote("B", vol=9_000_000), quote("C", vol=6_000_000)])
    assert [q["symbol"] for q in r] == ["B", "C", "A"]
    assert r[0]["volumen_relativo"] == pytest.approx(9.0) and r[0]["negociado"] == pytest.approx(18_000_000)


# --- catalizador oficial -----------------------------------------------------------------------------------

def test_catalizador_fuerte_y_debil():
    cat = ch.catalizadores([doc(apartados=["2.02", "9.01"]), doc(apartados=["8.01"], dias=3)], HOY)
    assert [(c["tipo"], c["fuerza"]) for c in cat] == [("resultados", 2), ("otros", 1)]
    assert cat[0]["url"]


def test_sin_catalizador_si_es_antiguo_o_de_otro_tipo():
    assert ch.catalizadores([doc(apartados=["2.02"], dias=11)], HOY) == []
    assert ch.catalizadores([doc(apartados=["5.02", "9.01"]), doc("10-Q"), doc("4")], HOY) == []


def test_6k_cuenta_como_catalizador_debil():
    c = ch.catalizadores([doc("6-K")], HOY)
    assert len(c) == 1 and c[0]["fuerza"] == 1


# --- trampas -------------------------------------------------------------------------------------------------

def trampas(filings=(), info=None, splits=(), precio=2.0, cambio=5.0, cat=True):
    return ch.evaluar_trampas(list(filings), info if info is not None else {"totalCash": 50e6, "operatingCashflow": -1e6,
                              "bid": 1.99, "ask": 2.0}, list(splits), precio, cambio, cat, HOY)


def ids(t, gravedad=None):
    return [x["id"] for x in t if gravedad is None or x["gravedad"] == gravedad]


def test_sin_trampas_en_una_empresa_limpia():
    t, faltan = trampas()
    assert t == [] and faltan == []


def test_ampliacion_grave_con_folleto_reciente():
    t, _ = trampas([doc("424B5", dias=10)])
    assert ids(t, "grave") == ["ampliacion"] and "424B5" in t[0]["fuente"]


def test_ampliacion_grave_con_8k_3_02_y_marca_warrants():
    t, _ = trampas([doc(apartados=["3.02"], dias=5)])
    assert "ampliacion" in ids(t, "grave") and "warrants" in ids(t, "aviso")


def test_registro_s3_es_solo_aviso():
    t, _ = trampas([doc("S-3", dias=40)])
    assert ids(t) == ["ampliacion"] and ids(t, "aviso") == ["ampliacion"]


def test_folleto_antiguo_no_cuenta_como_grave():
    t, _ = trampas([doc("424B5", dias=45)])
    assert ids(t, "grave") == []


def test_caja_para_menos_de_3_meses_es_grave_y_de_3_a_6_aviso():
    grave, _ = trampas(info={"totalCash": 2e6, "operatingCashflow": -12e6, "bid": 1.99, "ask": 2.0})   # 2 meses
    aviso, _ = trampas(info={"totalCash": 4.5e6, "operatingCashflow": -12e6, "bid": 1.99, "ask": 2.0})  # 4,5 meses
    ok, _ = trampas(info={"totalCash": 8e6, "operatingCashflow": -12e6, "bid": 1.99, "ask": 2.0})     # 8 meses
    assert ids(grave, "grave") == ["caja"] and ids(aviso, "aviso") == ["caja"] and ids(ok) == []


def test_flujo_positivo_no_es_trampa_y_sin_dato_se_dice():
    t, faltan = trampas(info={"totalCash": 1e6, "operatingCashflow": 5e6, "bid": 1.99, "ask": 2.0})
    assert ids(t) == [] and faltan == []
    t, faltan = trampas(info={"bid": 1.99, "ask": 2.0})
    assert ids(t) == [] and any("Caja" in f for f in faltan)


def test_contrasplit_reciente_es_grave_y_antiguo_aviso():
    reciente = [{"fecha": "2026-10-01", "valor": 0.1}]
    antiguo = [{"fecha": "2026-03-01", "valor": 0.1}]
    assert ids(trampas(splits=reciente)[0], "grave") == ["contrasplit"]
    assert ids(trampas(splits=antiguo)[0], "aviso") == ["contrasplit"]
    assert ids(trampas(splits=[{"fecha": "2026-10-01", "valor": 2.0}])[0]) == []  # un split normal no es contrasplit
    assert "1 por cada 10" in trampas(splits=reciente)[0][0]["texto"]


def test_exclusion_por_aviso_o_por_precio():
    assert ids(trampas([doc(apartados=["3.01"], dias=60)])[0], "grave") == ["exclusion"]
    assert ids(trampas(precio=0.8)[0], "aviso") == ["exclusion"]


def test_promocion_solo_si_sube_mucho_y_no_hay_catalizador():
    assert ids(trampas(cambio=45.0, cat=False)[0], "grave") == ["promocion"]
    assert ids(trampas(cambio=45.0, cat=True)[0]) == []
    assert ids(trampas(cambio=10.0, cat=False)[0]) == []


def test_horquilla():
    assert ids(trampas(info={"totalCash": 50e6, "operatingCashflow": -1e6, "bid": 1.9, "ask": 2.0})[0], "aviso") == ["horquilla"]   # 5 %
    assert ids(trampas(info={"totalCash": 50e6, "operatingCashflow": -1e6, "bid": 1.0, "ask": 1.4}, precio=1.2)[0], "grave") == ["horquilla"]   # 33 %
    t, faltan = trampas(info={"totalCash": 50e6, "operatingCashflow": -1e6, "bid": 0, "ask": 0})
    assert ids(t) == [] and any("Horquilla" in f for f in faltan)


def test_auditoria():
    assert ids(trampas([doc(apartados=["4.02"], dias=100)])[0], "grave") == ["auditoria"]
    assert ids(trampas([doc(apartados=["4.01"], dias=100)])[0], "aviso") == ["auditoria"]
    assert ids(trampas(info={"totalCash": 50e6, "operatingCashflow": -1e6, "bid": 1.99, "ask": 2.0, "auditRisk": 9})[0], "aviso") == ["auditoria"]


def test_pocas_acciones_libres():
    t, _ = trampas(info={"totalCash": 50e6, "operatingCashflow": -1e6, "bid": 1.99, "ask": 2.0, "floatShares": 458_000, "sharesOutstanding": 35e6})
    assert ids(t, "aviso") == ["poco_flotante"]


# --- puntuaciones -----------------------------------------------------------------------------------------------

def test_potencial_sube_con_catalizador_fuerte_y_volumen():
    fuerte = [{"fecha": "2026-12-17", "tipo": "resultados", "fuerza": 2}, {"fecha": "2026-12-16", "tipo": "acuerdo", "fuerza": 2}]
    p = ch.potencial(fuerte, 12.0, 8_000_000, historia(2.0, 1.8), 4.0)
    assert p["puntos"] == 10 and sum(d["puntos"] for d in p["detalle"]) == 10
    debil = ch.potencial([{"fecha": "2026-12-17", "tipo": "otros", "fuerza": 1}], 3.0, 2_000_000, historia(1.8, 2.0), -3.0)
    assert debil["puntos"] <= 3


def test_peligro_suma_avisos_y_tamano():
    t = [{"gravedad": "aviso", "nombre": "Horquilla ancha"}, {"gravedad": "aviso", "nombre": "Pocas acciones libres"}]
    p = ch.peligro(t, 30e6, 15.0, 30.0)
    assert p["puntos"] == 7  # base 1 + 2 avisos (3) + tamaño 1 + volatilidad 1 + subida reciente 1
    assert ch.peligro([], 200e6, 5.0, 2.0)["puntos"] == 1
    assert ch.peligro([{"gravedad": "grave", "nombre": "X"}] * 5, 10e6, 20.0, 50.0)["puntos"] == 10  # tope


def test_nivel_que_invalida_esta_por_debajo_del_precio():
    n = ch.nivel_que_invalida(historia(2.0, 1.5), 2.0)
    assert n["nivel"] < 2.0 and n["motivo"]


# --- evaluar una candidata --------------------------------------------------------------------------------------

def datos(filings=None, info=None, splits=(), error_sec=None):
    return {"filings": filings, "error_sec": error_sec, "splits": list(splits), "limitado": False,
            "info": info if info is not None else {"totalCash": 80e6, "operatingCashflow": -2e6, "bid": 1.99, "ask": 2.0, "sector": "Healthcare"}}


def cand(**kw):
    q = quote(**kw)
    q["volumen_relativo"] = q["regularMarketVolume"] / q["averageDailyVolume3Month"]
    q["negociado"] = q["regularMarketVolume"] * q["regularMarketPrice"]
    return q


def test_evaluar_buena():
    r = ch.evaluar(cand(), datos([doc(apartados=["2.02"]), doc(apartados=["1.01"], dias=3)]), historia(), HOY)
    assert r["destino"] == "buena" and r["potencial"]["puntos"] >= ch.POTENCIAL_MIN and r["peligro"]["puntos"] <= ch.PELIGRO_MAX
    assert r["sector"] == "Salud" and r["horizonte"] == "1 a 20 días" and r["invalida"]["nivel"] < r["precio"]
    assert {s["tipo"] for s in r["senales"]} == {"resultados", "acuerdo"}


def test_evaluar_trampa_grave_va_a_descartadas_con_motivo():
    r = ch.evaluar(cand(), datos([doc(apartados=["2.02"]), doc("424B5", dias=4)]), historia(), HOY)
    assert r["destino"] == "trampa" and "Ampliación de capital" in r["motivos"][0]


def test_evaluar_sin_catalizador_oficial():
    r = ch.evaluar(cand(), datos([doc("10-Q", dias=3)]), historia(), HOY)
    assert r["destino"] == "sin_catalizador" and "Sin catalizador oficial" in r["motivos"][0]


def test_evaluar_promocion_se_descarta_como_trampa():
    sube = velas([1.0] * 54 + [1.0, 1.1, 1.2, 1.3, 1.4, 1.5])
    r = ch.evaluar(cand(precio=1.5), datos([doc("10-Q")]), sube, HOY)
    assert r["destino"] == "trampa" and "Promoción" in r["motivos"][0]


def test_evaluar_sin_datos_de_la_sec_o_sin_historial():
    assert ch.evaluar(cand(), datos(filings=None), historia(), HOY)["destino"] == "sin_datos"
    assert "SEC" in ch.evaluar(cand(), datos(filings=None, error_sec="la SEC no ha respondido"), historia(), HOY)["motivos"][0]
    assert ch.evaluar(cand(), datos([doc(apartados=["2.02"])]), None, HOY)["destino"] == "sin_datos"


def test_evaluar_bajo_minimo_no_se_muestra():
    # catalizador débil, volumen justo y sin impulso: potencial bajo
    r = ch.evaluar(cand(vol=3_000_000), datos([doc(apartados=["8.01"])]), historia(1.8, 2.0), HOY)
    assert r["destino"] == "bajo_minimo"


# --- guardado -----------------------------------------------------------------------------------------------------

def una_buena():
    return ch.evaluar(cand(), datos([doc(apartados=["2.02"]), doc(apartados=["1.01"], dias=3)]), historia(), HOY)


def test_guardar_y_leer_ultima():
    assert ch.ultima() is None
    b = una_buena()
    id_ = ch.guardar({"universo": 10, "descartadas": []}, [b], AHORA)
    u = ch.ultima()
    assert u["id"] == id_ and u["resultados"][0]["simbolo"] == "AAA" and u["resultados"][0]["potencial"]["puntos"] == b["potencial"]["puntos"]


def test_lo_guardado_no_se_edita_ni_se_borra():
    ch.guardar({"universo": 1, "descartadas": []}, [una_buena()], AHORA)
    for orden in ("UPDATE senales SET precio = 1", "DELETE FROM senales", "UPDATE busquedas SET resumen = '{}'", "DELETE FROM busquedas"):
        with closing(ch._abrir()) as c, pytest.raises(sqlite3.IntegrityError):
            c.execute(orden)


def test_senales_guardadas_con_la_forma_del_historial():
    ch.guardar({"universo": 1, "descartadas": []}, [una_buena()], AHORA)
    s = ch.senales_guardadas()
    assert len(s) == 1 and s[0]["tipos"] == ["acuerdo", "resultados"] and s[0]["invalida"]["nivel"] > 0 and s[0]["creado"].startswith("2026-12-18")


# --- la búsqueda completa --------------------------------------------------------------------------------------------

def universo_falso():
    return [quote("BUENA1", vol=9_000_000), quote("TRAMPA", vol=8_000_000), quote("SINCAT", vol=7_000_000), quote("NOSEC", vol=6_000_000),
            quote("POCOVOL", vol=1_100_000)]


def historias_falsas(simbolos):
    return {s: historia() for s in simbolos}


def candidata_falsa(simbolo, hoy):
    base = {"error_sec": None, "splits": [], "limitado": False,
            "info": {"totalCash": 80e6, "operatingCashflow": -2e6, "bid": 1.99, "ask": 2.0, "sector": "Technology"}}
    return {"BUENA1": {**base, "filings": [doc(apartados=["2.02"]), doc(apartados=["1.01"], dias=3)]},
            "TRAMPA": {**base, "filings": [doc(apartados=["2.02"]), doc(apartados=["4.02"], dias=30)]},
            "SINCAT": {**base, "filings": [doc("10-K", dias=40)]},
            "NOSEC": {**base, "filings": None}}[simbolo]


def correr(universo=universo_falso, historias=historias_falsas, candidata=candidata_falsa):
    t = radar.Trabajo()
    ch.buscar(t, universo=universo, historias=historias, candidata=candidata, ahora=AHORA)
    return t


def test_busqueda_completa_separa_buenas_y_descartadas():
    t = correr()
    assert t.fase == "listo" and t.busqueda
    u = ch.ultima()
    assert [r["simbolo"] for r in u["resultados"]] == ["BUENA1"]
    d = {x["simbolo"]: x for x in u["descartadas"]}
    assert d["TRAMPA"]["tipo"] == "trampa" and "auditoría" in d["TRAMPA"]["motivos"][0]
    assert d["SINCAT"]["tipo"] == "sin_catalizador" and d["NOSEC"]["tipo"] == "sin_datos"
    assert "POCOVOL" not in d
    assert (u["universo"], u["pasan_filtro"], u["candidatas"], u["con_catalizador"]) == (5, 4, 4, 1)
    assert [x["tipo"] for x in u["descartadas"]] == ["trampa", "sin_datos", "sin_catalizador"]  # primero las trampas
    assert u["fuente"] and u["minimos"] == {"potencial": 5, "peligro": 7}


def test_maximo_5_resultados():
    universo = lambda: [quote(f"E{i}", vol=9_000_000 - i * 100_000) for i in range(8)]
    cand_ok = lambda s, h: {"error_sec": None, "splits": [], "limitado": False, "filings": [doc(apartados=["2.02"]), doc(apartados=["1.01"], dias=3)],
                            "info": {"totalCash": 80e6, "operatingCashflow": -2e6, "bid": 1.99, "ask": 2.0}}
    correr(universo=universo, candidata=cand_ok)
    assert len(ch.ultima()["resultados"]) == 5


def test_si_no_hay_nada_bueno_se_guarda_vacio_y_se_dice():
    sin = lambda s, h: {"error_sec": None, "splits": [], "limitado": False, "filings": [], "info": {}}
    t = correr(candidata=sin)
    u = ch.ultima()
    assert t.fase == "listo" and u["resultados"] == [] and len(u["descartadas"]) == 4


def test_errores_de_la_busqueda():
    assert correr(universo=lambda: []).fase == "error"
    def cupo(): raise SinCupo()
    t = correr(universo=cupo)
    assert t.fase == "error" and t.motivo == "cupo"
    def fallo(): raise FalloFuente("x")
    assert correr(universo=fallo).fase == "error"
    def roto(s, h): raise RuntimeError("x")
    t = correr(candidata=roto)
    assert t.fase == "error" and "inesperado" in t.mensaje


def test_si_la_sec_no_responde_para_nadie_es_un_error_claro():
    caida = lambda s, h: {"error_sec": "la SEC no ha respondido", "splits": [], "limitado": False, "filings": None, "info": {}}
    t = correr(candidata=caida)
    assert t.fase == "error" and "SEC" in t.mensaje and ch.ultima() is None


def test_cancelar():
    t = radar.Trabajo()
    t.cancelar.set()
    ch.buscar(t, universo=universo_falso, historias=historias_falsas, candidata=candidata_falsa, ahora=AHORA)
    assert t.fase == "cancelado" and ch.ultima() is None


# --- API --------------------------------------------------------------------------------------------------------------

def test_api_ultima_vacia_y_con_datos():
    assert cliente.get("/api/chicharros/ultima").json() is None
    correr()
    assert cliente.get("/api/chicharros/ultima").json()["resultados"][0]["simbolo"] == "BUENA1"


def test_api_lanzar_exige_cabecera_y_no_permite_dos(monkeypatch):
    monkeypatch.setattr(ch, "buscar", lambda t, **k: None)
    assert cliente.post("/api/chicharros").status_code == 403
    r = cliente.post("/api/chicharros", headers=CAB)
    assert r.status_code in (200, 202) and r.json()["fase"] == "universo"
    assert cliente.post("/api/chicharros", headers=CAB).status_code == 409
    id_ = r.json()["id"]
    assert cliente.get(f"/api/chicharros/trabajos/{id_}").status_code == 200
    assert cliente.delete(f"/api/chicharros/trabajos/{id_}").status_code == 403
    assert cliente.delete(f"/api/chicharros/trabajos/{id_}", headers=CAB).status_code == 200
    assert cliente.get("/api/chicharros/trabajos/nada").status_code == 404


def test_horquilla_incoherente_con_el_precio_no_se_usa():
    # Yahoo da compra 0,9 y venta 1,6 pero el precio es 2,7: la cotización está desfasada, no es una trampa fiable
    t, faltan = trampas(info={"totalCash": 50e6, "operatingCashflow": -1e6, "bid": 0.9, "ask": 1.6}, precio=2.7)
    assert ids(t) == [] and any("no es fiable" in f for f in faltan)


def test_un_catalizador_debil_limita_el_potencial_a_6():
    debil = [{"fecha": "2026-12-17", "tipo": "otros", "fuerza": 1}, {"fecha": "2026-12-16", "tipo": "informacion", "fuerza": 1}]
    p = ch.potencial(debil, 50.0, 20_000_000, historia(2.0, 1.8), 4.0)
    assert p["puntos"] == 6 and any(d["etiqueta"] == "Límite" for d in p["detalle"])
    fuerte = ch.potencial([{"fecha": "2026-12-17", "tipo": "resultados", "fuerza": 2}], 50.0, 20_000_000, historia(2.0, 1.8), 4.0)
    assert fuerte["puntos"] >= 8


def test_horquilla_con_una_cotizacion_absurda_no_se_usa():
    # compra 1,01 y venta 99,96 con el precio en 1,21: es un dato roto, no una horquilla del 196 %
    t, faltan = trampas(info={"totalCash": 50e6, "operatingCashflow": -1e6, "bid": 1.01, "ask": 99.96}, precio=1.21)
    assert ids(t) == [] and any("no es fiable" in f for f in faltan)
