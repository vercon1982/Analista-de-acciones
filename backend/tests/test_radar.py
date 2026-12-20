import sqlite3
from datetime import datetime, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import radar, sec
from app.main import app
from app.precios import FalloFuente, SinCupo

AHORA = datetime(2026, 12, 18, 12, 0, tzinfo=radar.MADRID)
cliente = TestClient(app, base_url="http://127.0.0.1")
CAB = {"X-Radar": "1"}


@pytest.fixture(autouse=True)
def aislada(monkeypatch, tmp_path):
    monkeypatch.setattr(radar, "RUTA", tmp_path / "r.db")
    monkeypatch.setattr(radar, "RUTA_ES", tmp_path / "r_es.db")
    radar._trabajos.clear()


def velas(cierres, volumen=1_000_000.0, ultimo_volumen=None, margen=0.5):
    n = len(cierres)
    vol = [float(volumen)] * n
    if ultimo_volumen is not None:
        vol[-1] = float(ultimo_volumen)
    return pd.DataFrame({"Open": cierres, "High": [c + margen for c in cierres], "Low": [c - margen for c in cierres],
                         "Close": cierres, "Volume": vol}, index=pd.bdate_range(end="2026-12-17", periods=n))


def subida(n=260, desde=50.0, paso=0.2):
    return [desde + paso * i for i in range(n)]


PLANO = velas([100.0] * 260)["Close"]


def quote(simbolo="AAA", precio=110.0, m50=100.0, m200=90.0, cap=5e9, vol=2e6, **extra):
    return {"symbol": simbolo, "quoteType": "EQUITY", "regularMarketPrice": precio, "fiftyDayAverage": m50,
            "twoHundredDayAverage": m200, "marketCap": cap, "averageDailyVolume3Month": vol, "regularMarketVolume": vol,
            "fiftyTwoWeekHigh": precio * 1.05, "currency": "USD", "longName": f"Empresa {simbolo}", **extra}


def ts(dias):
    return (AHORA + timedelta(days=dias)).timestamp()


# --- formato ---

def test_formato_espanol_con_menos_matematico():
    assert radar.fmt(1234.5) == "1.234,50" and radar.fmt(None) == "Sin dato"
    assert radar.fmt(-8.2, 1, " puntos", signo=True) == "−8,2 puntos" and radar.fmt(3.0, 1, " %", signo=True) == "+3,0 %"


# --- primer filtro ---

def test_primer_filtro_aplica_cada_regla():
    quotes = [
        quote("OK"),
        quote("BAJO50", precio=95.0),
        quote("BAJO200", precio=110.0, m200=120.0),
        quote("PEQUE", cap=9e8),
        quote("POCOVOL", vol=4e5),
        quote("BARATA", precio=4.0, m50=3.0, m200=2.0),
        quote("ABC.MC"),
        quote("SINDATO", m50=None),
        {**quote("ETF"), "quoteType": "ETF"},
    ]
    pasan, apartadas = radar.primer_filtro(quotes, AHORA)
    assert [q["symbol"] for q in pasan] == ["OK"] and apartadas == []


def test_resultados_en_menos_de_5_dias_se_apartan_con_su_fecha():
    quotes = [quote("CERCA", earningsTimestampStart=ts(3)), quote("LEJOS", earningsTimestampStart=ts(10)),
              quote("PASADA", earningsTimestampStart=ts(-20)), quote("SINFECHA")]
    pasan, apartadas = radar.primer_filtro(quotes, AHORA)
    assert [q["symbol"] for q in pasan] == ["LEJOS", "PASADA", "SINFECHA"]
    assert apartadas == [{"simbolo": "CERCA", "nombre": "Empresa CERCA", "fecha_resultados": "2026-12-21"}]


def test_preseleccion_limita_y_no_repite():
    pasan = [quote(f"E{i}", precio=100 + i, m50=99.0 - (i % 3), m200=80.0) for i in range(120)]
    pre = radar.preseleccionar(pasan)
    simbolos = [q["symbol"] for q in pre]
    assert 0 < len(pre) <= radar.PRESELECCION and len(set(simbolos)) == len(simbolos)


def test_preseleccion_incluye_los_que_retroceden_a_la_media_de_50():
    lejos = [quote(f"L{i}", precio=130.0, m50=100.0, m200=80.0) for i in range(40)]
    cerca = quote("RETRO", precio=101.0, m50=100.0, m200=90.0)
    cerca["fiftyTwoWeekHigh"] = 160.0  # lejos de máximos: solo entra por el retroceso
    assert "RETRO" in [q["symbol"] for q in radar.preseleccionar(lejos + [cerca])]


# --- técnico ---

def test_ruptura_con_volumen_da_senal_y_puntos():
    c = subida()
    c[-1] = c[-2] + 2.0  # cierra por encima del máximo previo (cierre + 0,5)
    t = radar.evaluar_tecnico(velas(c, ultimo_volumen=3_000_000), PLANO)
    assert [s["tipo"] for s in t["senales"]] == ["ruptura"]
    assert "3,0 veces el normal" in t["senales"][0]["texto"] and "en la última sesión" in t["senales"][0]["texto"]
    partes = {d["etiqueta"]: d["puntos"] for d in t["detalle"]}
    assert partes["Tendencia"] == 10 and partes["Señal de entrada"] == 12 and partes["Fuerza relativa"] > 0
    assert t["puntos"] == pytest.approx(sum(partes.values())) and t["puntos"] <= radar.PESOS["tecnico"]


def test_ruptura_sin_volumen_no_cuenta():
    c = subida()
    c[-1] = c[-2] + 2.0
    assert radar.evaluar_tecnico(velas(c), PLANO)["senales"] == []


def test_sin_ruptura_ni_retroceso_no_hay_senales_pero_si_puntos_de_tendencia():
    t = radar.evaluar_tecnico(velas(subida()), PLANO)
    assert t["senales"] == [] and t["detalle"][0]["puntos"] == 10


def test_ruptura_de_hace_dos_sesiones_se_cuenta_si_el_precio_la_mantiene():
    c = subida()
    c[-3] = c[-4] + 2.0
    c[-2], c[-1] = c[-3] + 0.2, c[-3] + 0.4
    df = velas(c)
    df.iloc[-3, df.columns.get_loc("Volume")] = 3_000_000.0
    t = radar.evaluar_tecnico(df, PLANO)
    assert t["senales"] and "hace 2 sesiones" in t["senales"][0]["texto"]


def test_retroceso_exige_tendencia_rsi_y_cercania():
    r = radar._retroceso(100.0, [99.5], 95.0, 90.0, 50.0, 2.0)
    assert r["tipo"] == "soporte" and r["nivel"] == 99.5 and r["distancia_pct"] == pytest.approx(0.5)
    assert radar._retroceso(100.0, [99.5], 90.0, 95.0, 50.0, 2.0) is None  # media de 50 bajo la de 200
    assert radar._retroceso(100.0, [99.5], 95.0, 90.0, 75.0, 2.0) is None  # RSI alto
    assert radar._retroceso(100.0, [99.5], 95.0, 90.0, 30.0, 2.0) is None  # RSI muy bajo
    assert radar._retroceso(100.0, [90.0], 85.0, 80.0, 50.0, 2.0) is None  # soporte lejos
    media = radar._retroceso(101.0, [], 100.0, 90.0, 50.0, 2.0)
    assert media["tipo"] == "media de 50 sesiones"


def test_tecnico_descarta_lo_que_no_cumple():
    assert radar.evaluar_tecnico(velas(subida(n=100)), PLANO) is None  # poca historia
    assert radar.evaluar_tecnico(velas(list(reversed(subida()))), PLANO) is None  # bajo sus medias
    assert radar.evaluar_tecnico(None, PLANO) is None


def test_fuerza_relativa_negativa_se_mide_frente_al_indice():
    indice = velas(subida(desde=500.0, paso=3.0))["Close"]  # sube más que la acción
    t = radar.evaluar_tecnico(velas(subida()), indice)
    assert t["fuerza_relativa_3m"] < 0 and t["detalle"][1]["puntos"] == 0


def test_el_nivel_que_invalida_esta_al_menos_a_un_atr():
    c = subida()
    t = radar.evaluar_tecnico(velas(c), PLANO)
    assert t["invalida"]["nivel"] <= c[-1] - 1.0 and t["invalida"]["motivo"]


# --- catalizador ---

def test_catalizador_suma_las_tres_fuentes():
    compras = [{"fecha": "2026-12-01", "nombre": "A", "cargo": "CEO", "acciones": 1000.0, "precio": 50.0},
               {"fecha": "2026-12-05", "nombre": "B", "cargo": "CFO", "acciones": 500.0, "precio": 52.0}]
    c = radar.evaluar_catalizador({"sorpresa": 0.12, "revisiones": {"suben": 10, "bajan": 2}, "directivos": compras})
    assert c["puntos"] == 25 and [s["tipo"] for s in c["senales"]] == ["resultados", "estimaciones", "directivos"]
    assert "unos 76.000 $" in c["detalle"][2]["texto"]


def test_catalizador_umbrales():
    assert radar.evaluar_catalizador({"sorpresa": 0.06, "revisiones": None, "directivos": None})["puntos"] == 7
    assert radar.evaluar_catalizador({"sorpresa": 0.04, "revisiones": None, "directivos": None})["senales"] == []
    assert radar.evaluar_catalizador({"sorpresa": None, "revisiones": {"suben": 3, "bajan": 1}, "directivos": None})["puntos"] == 0
    assert radar.evaluar_catalizador({"sorpresa": None, "revisiones": {"suben": 7, "bajan": 2}, "directivos": None})["puntos"] == 5
    uno = [{"fecha": "2026-12-01", "nombre": None, "cargo": None, "acciones": 10.0, "precio": None}]
    assert radar.evaluar_catalizador({"sorpresa": None, "revisiones": None, "directivos": uno})["puntos"] == 4
    assert radar.evaluar_catalizador({"sorpresa": None, "revisiones": None, "directivos": []})["puntos"] == 0


def test_catalizador_sin_datos_lo_dice_y_no_puntua():
    c = radar.evaluar_catalizador({})
    assert c["puntos"] == 0 and c["senales"] == [] and all(d["texto"].startswith("Sin dato") for d in c["detalle"])


def test_compras_de_directivos_solo_compras_de_los_ultimos_90_dias():
    def docs(s):
        return {"oficiales": [], "directivos": [
            {"fecha": "2026-12-10", "detalle": {"nombre": "A", "cargo": "CEO", "operaciones": [
                {"tipo": "Compra", "acciones": 100.0, "precio": 10.0}, {"tipo": "Venta", "acciones": 5.0, "precio": 11.0}]}},
            {"fecha": "2026-06-01", "detalle": {"nombre": "B", "cargo": "CFO", "operaciones": [{"tipo": "Compra", "acciones": 1.0, "precio": 1.0}]}},
            {"fecha": "2026-12-11", "detalle": None}]}

    compras = radar.compras_de_directivos("AAA", AHORA, docs)
    assert [(c["nombre"], c["acciones"]) for c in compras] == [("A", 100.0)]


@pytest.mark.parametrize("fallo", [sec.SinCorreo(), sec.FalloSEC("x")])
def test_compras_sin_sec_es_sin_dato(fallo):
    def docs(s):
        raise fallo

    assert radar.compras_de_directivos("AAA", AHORA, docs) is None
    assert radar.compras_de_directivos("AAA", AHORA, lambda s: None) is None  # no cotiza en EE. UU.


# --- fundamental ---

INFO_BUENA = {"sector": "Technology", "revenueGrowth": 0.20, "profitMargins": 0.2, "operatingMargins": 0.25,
              "debtToEquity": 50.0, "freeCashflow": 1e9}


def test_fundamental_empresa_solida_da_el_maximo():
    f = radar.evaluar_fundamental(INFO_BUENA)
    assert f["puntos"] == 25 and not f["sin_dato"]


def test_fundamental_reescala_lo_que_no_se_puede_medir():
    banco = {**INFO_BUENA, "sector": "Financial Services"}  # la deuda no se lee igual en un banco
    f = radar.evaluar_fundamental(banco)
    assert f["puntos"] == 25 and [d["etiqueta"] for d in f["detalle"]] == ["Ventas", "Rentabilidad", "Caja libre"]
    floja = {"revenueGrowth": -0.05, "profitMargins": -0.1, "debtToEquity": 300.0, "freeCashflow": -5.0}
    assert radar.evaluar_fundamental(floja)["puntos"] == 0


def test_fundamental_sin_datos_suficientes():
    assert radar.evaluar_fundamental(None)["sin_dato"] and radar.evaluar_fundamental({})["sin_dato"]
    assert radar.evaluar_fundamental({"revenueGrowth": 0.5})["sin_dato"]


# --- sector y mercado ---

def hist_mercado(spx_sube=True, sector_sube=True):
    return {radar.INDICE: velas(subida(desde=100.0, paso=0.2 if spx_sube else -0.1)),
            "XLK": velas(subida(desde=100.0, paso=0.5 if sector_sube else -0.5))}


def test_mercado_y_sector_fuertes_dan_15():
    m = radar.evaluar_mercado("Technology", hist_mercado())
    assert m["puntos"] == 15 and "Tecnología" in m["detalle"][1]["texto"]


def test_mercado_debil_y_sector_flojo_no_puntuan():
    assert radar.evaluar_mercado("Technology", hist_mercado(False, False))["puntos"] == 0


def test_sin_sector_o_sin_indice():
    m = radar.evaluar_mercado("Sector raro", hist_mercado())
    assert m["puntos"] == 7 and m["detalle"][1]["texto"].startswith("Sin dato")
    assert radar.evaluar_mercado("Technology", {})["puntos"] == 0


# --- juntar ---

def tecnico_con_ruptura():
    c = subida()
    c[-1] = c[-2] + 2.0
    return radar.evaluar_tecnico(velas(c, ultimo_volumen=3_000_000), PLANO)


def test_sin_ninguna_senal_la_empresa_no_entra():
    t = radar.evaluar_tecnico(velas(subida()), PLANO)
    assert radar.analizar(quote(), t, {"info": INFO_BUENA}, hist_mercado()) is None


def test_analizar_suma_las_cuatro_partes():
    extra = {"info": INFO_BUENA, "sorpresa": 0.12, "revisiones": {"suben": 10, "bajan": 0}, "directivos": []}
    r = radar.analizar(quote(earningsTimestampStart=ts(40)), tecnico_con_ruptura(), extra, hist_mercado())
    partes = r["partes"]
    assert r["nota"] == round(sum(p["puntos"] for p in partes.values()))
    assert partes["fundamental"]["puntos"] == 25 and partes["sector_mercado"]["puntos"] == 15
    assert r["sector"] == "Tecnología" and r["fecha_resultados"] == radar.datetime.fromtimestamp(ts(40), radar.MADRID).date().isoformat()
    assert [s["tipo"] for s in r["senales"]] == ["ruptura", "resultados", "estimaciones"]
    assert r["datos_que_faltan"] == []


def test_datos_que_faltan_se_listan():
    r = radar.analizar(quote(), tecnico_con_ruptura(), {"info": None}, {})
    assert any(x.startswith("Fundamentales") for x in r["datos_que_faltan"]) and any(x.startswith("Mercado") for x in r["datos_que_faltan"])


# --- guardado ---

def resultado(simbolo="AAA", nota=80):
    return {"simbolo": simbolo, "nombre": "Aaa", "precio": 10.0, "moneda": "USD", "nota": nota, "horizonte": radar.HORIZONTE,
            "senales": [], "partes": {}}


def test_guardar_y_leer_la_ultima():
    assert radar.ultima() is None
    radar.guardar({"universo": 10}, [resultado("A", 70), resultado("B", 90)], AHORA)
    segunda = radar.guardar({"universo": 20}, [resultado("C", 65)], AHORA)
    u = radar.ultima()
    assert u["id"] == segunda and u["universo"] == 20 and [r["simbolo"] for r in u["resultados"]] == ["C"]
    assert u["pesos"]["tecnico"] == 35


def test_lo_guardado_no_se_edita_ni_se_borra():
    radar.guardar({}, [resultado()], AHORA)
    with closing_db() as c:
        for sql in ("UPDATE senales SET nota = 1", "DELETE FROM senales", "UPDATE busquedas SET resumen = '{}'",
                    "DELETE FROM busquedas"):
            with pytest.raises(sqlite3.IntegrityError):
                c.execute(sql)
    assert radar.ultima()["resultados"][0]["nota"] == 80


def closing_db():
    from contextlib import closing
    return closing(sqlite3.connect(radar.RUTA))


# --- la búsqueda completa ---

def mundo(n=8):
    """n empresas que pasan todo, con distinta cantidad de compras de directivos para que las notas difieran."""
    quotes, hist, extras = [], {}, {}
    for i in range(n):
        s = f"E{i}"
        quotes.append(quote(s, precio=110.0 + i, m50=100.0, m200=90.0))
        c = subida()
        c[-1] = c[-2] + 2.0
        hist[s] = velas(c, ultimo_volumen=3_000_000)
        extras[s] = {"info": INFO_BUENA, "sorpresa": 0.12, "revisiones": {"suben": 10, "bajan": 0},
                     "directivos": [{"fecha": "2026-12-01", "nombre": "A", "cargo": "CEO", "acciones": 1.0, "precio": 1.0}] * (i % 3)}
    hist[radar.INDICE] = PLANO.to_frame("Close").assign(Open=100.0, High=100.5, Low=99.5, Volume=1e6)
    hist["XLK"] = hist[radar.INDICE]
    return quotes, hist, extras


def correr(quotes, hist, extras, **kw):
    t = radar.Trabajo()
    radar.buscar(t, universo=lambda: quotes, historias=lambda s: hist, finalista=lambda s: extras[s], ahora=AHORA, **kw)
    return t


def test_busqueda_completa_guarda_como_mucho_cinco_ordenadas():
    t = correr(*mundo())
    assert t.fase == "listo" and t.busqueda
    u = radar.ultima()
    notas = [r["nota"] for r in u["resultados"]]
    assert len(notas) == radar.MAX_RESULTADOS and notas == sorted(notas, reverse=True)
    assert all(n >= radar.NOTA_MINIMA for n in notas)
    assert u["universo"] == 8 and u["pasan_filtro"] == 8 and u["analizadas"] == 8 and u["con_senal"] == 8
    assert u["resultados"][0]["horizonte"] == radar.HORIZONTE


def test_por_debajo_de_la_nota_minima_no_se_enseña_nada():
    quotes, hist, extras = mundo(3)
    for e in extras.values():
        e.update(info=None, sorpresa=None, revisiones=None, directivos=None)
    t = correr(quotes, hist, extras)
    assert t.fase == "listo" and radar.ultima()["resultados"] == []
    assert radar.ultima()["con_senal"] == 3  # tenían señal, pero la nota no llega


def test_las_apartadas_por_resultados_cercanos_quedan_anotadas():
    quotes, hist, extras = mundo(2)
    quotes.append(quote("PRONTO", earningsTimestampStart=ts(2)))
    correr(quotes, hist, extras)
    u = radar.ultima()
    assert u["n_apartadas"] == 1 and u["apartadas"][0]["simbolo"] == "PRONTO"


def test_si_falta_el_sp500_se_dice():
    quotes, hist, extras = mundo(2)
    del hist[radar.INDICE]
    t = correr(quotes, hist, extras)
    assert t.fase == "error" and "S&P 500" in t.mensaje and radar.ultima() is None


def test_universo_vacio_se_explica():
    t = correr([], {}, {})
    assert t.fase == "error" and "Ninguna empresa pasa los filtros" in t.mensaje


@pytest.mark.parametrize("fallo,motivo,texto", [(SinCupo(), "cupo", "limitado"), (FalloFuente("x"), None, "no es oficial")])
def test_errores_de_yahoo(fallo, motivo, texto):
    def universo():
        raise fallo

    t = radar.Trabajo()
    radar.buscar(t, universo=universo, ahora=AHORA)
    assert t.fase == "error" and t.motivo == motivo and texto in t.mensaje


def test_error_inesperado_no_se_cuela():
    t = radar.Trabajo()
    radar.buscar(t, universo=lambda: 1 / 0, ahora=AHORA)
    assert t.fase == "error" and "inesperado" in t.mensaje


def test_cancelar_no_guarda_nada():
    quotes, hist, extras = mundo(3)
    t = radar.Trabajo()

    def universo():
        t.cancelar.set()
        return quotes

    radar.buscar(t, universo=universo, historias=lambda s: hist, finalista=lambda s: extras[s], ahora=AHORA)
    assert t.fase == "cancelado" and radar.ultima() is None


def test_aviso_si_yahoo_limita_a_mitad():
    quotes, hist, extras = mundo(2)
    extras["E0"]["limitado"] = True
    correr(quotes, hist, extras)
    assert "limitado" in radar.ultima()["aviso"]


def test_fuera_los_que_no_superan_al_indice():
    quotes, hist, extras = mundo(2)
    hist[radar.INDICE] = velas(subida(desde=500.0, paso=3.0))
    correr(quotes, hist, extras)
    assert radar.ultima()["con_fuerza_relativa"] == 0 and radar.ultima()["resultados"] == []


# --- API ---

def test_api_exige_la_cabecera_y_la_ultima_empieza_vacia(monkeypatch):
    monkeypatch.setattr(radar, "lanzar", lambda: pytest.fail("no debía lanzarse"))
    assert cliente.post("/api/radar").status_code == 403
    assert cliente.delete("/api/radar/trabajos/x").status_code == 403
    assert cliente.get("/api/radar/ultima").json() is None


def test_api_una_busqueda_cada_vez(monkeypatch):
    def ocupado(*a):
        raise radar.Ocupado

    monkeypatch.setattr(radar, "lanzar", ocupado)
    r = cliente.post("/api/radar", headers=CAB)
    assert r.status_code == 409 and "en marcha" in r.json()["detail"]


def test_api_estado_y_cancelar():
    t = radar.Trabajo()
    radar._trabajos[t.id] = t
    assert cliente.get(f"/api/radar/trabajos/{t.id}").json()["fase"] == "universo"
    assert cliente.delete(f"/api/radar/trabajos/{t.id}", headers=CAB).status_code == 200 and t.cancelar.is_set()
    assert cliente.get("/api/radar/trabajos/nada").status_code == 404
    assert cliente.delete("/api/radar/trabajos/nada", headers=CAB).status_code == 404


def test_lanzar_rechaza_una_segunda_busqueda_a_la_vez(monkeypatch):
    monkeypatch.setattr(radar.threading, "Thread", lambda **k: type("T", (), {"start": lambda s: None})())
    primera = radar.lanzar()
    with pytest.raises(radar.Ocupado):
        radar.lanzar()
    radar.cancelar(primera)
    assert radar.lanzar().id != primera.id



# --- Bolsa de Madrid ---------------------------------------------------------------------------------------------------

def quote_es(simbolo="ITX.MC", precio=50.0, m50=45.0, m200=40.0, cap=5e9, vol=500_000, sector="Consumer Cyclical", **extra):
    return {**quote(simbolo, precio, m50, m200, cap, vol, **extra), "currency": "EUR", "sector": sector}


def test_filtro_de_madrid_solo_deja_codigos_mc_sin_latibex_y_mide_la_liquidez_en_euros():
    quotes = [quote_es("ITX.MC"), quote_es("XPBR.MC"), quote_es("AAA"), quote_es("POCA.MC", vol=10_000),  # 10.000 × 50 = 0,5 M€
              quote_es("PEQ.MC", cap=500e6), quote_es("BAJA.MC", precio=30.0), quote_es("ETF.MC", quoteType="ETF")]
    pasan, _ = radar.primer_filtro(quotes, AHORA, "es")
    assert [q["symbol"] for q in pasan] == ["ITX.MC"]
    # sin precio mínimo ni 500.000 acciones: una acción de 3 € con mucho dinero negociado entra
    barata = quote_es("BARATA.MC", precio=3.0, m50=2.5, m200=2.0, vol=2_000_000)
    assert [q["symbol"] for q in radar.primer_filtro([barata], AHORA, "es")[0]] == ["BARATA.MC"]


def test_el_filtro_de_eeuu_sigue_rechazando_codigos_con_punto():
    assert radar.primer_filtro([quote_es("ITX.MC")], AHORA, "us")[0] == []


def test_madrid_aparta_las_que_presentan_resultados_en_menos_de_5_dias():
    pasan, apartadas = radar.primer_filtro([quote_es("ITX.MC", earningsTimestampStart=ts(2))], AHORA, "es")
    assert pasan == [] and apartadas[0]["simbolo"] == "ITX.MC"


def test_catalizador_sin_directivos_se_reescala_sobre_lo_medible():
    extra = {"sorpresa": 0.12, "revisiones": {"suben": 10, "bajan": 0}, "directivos": None}
    es = radar.evaluar_catalizador(extra, directivos_disponibles=False)
    assert es["puntos"] == 25.0  # 18 de 18 medibles → 25 de 25
    dir_ = [d for d in es["detalle"] if d["etiqueta"] == "Directivos"][0]
    assert dir_["maximo"] == 0 and dir_["texto"].startswith("Sin dato") and "España" in dir_["texto"]
    assert radar.evaluar_catalizador(extra)["puntos"] == 18  # en EE. UU. sin dato sigue valiendo 0


def test_catalizador_de_madrid_reescala_tambien_un_resultado_parcial():
    extra = {"sorpresa": 0.06, "revisiones": {"suben": 2, "bajan": 2}, "directivos": None}   # 7 de 18
    assert radar.evaluar_catalizador(extra, directivos_disponibles=False)["puntos"] == pytest.approx(7 * 25 / 18, abs=0.1)


def hist_es(ibex_sube=True, pares_suben=True, n_pares=3):
    h = {radar.INDICE_ES: velas(subida(desde=100.0, paso=0.2 if ibex_sube else -0.1))}
    sectores = {"AAA.MC": "Utilities"}
    for i in range(n_pares):
        s = f"P{i}.MC"
        h[s] = velas(subida(desde=100.0, paso=0.5 if pares_suben else -0.5))
        sectores[s] = "Utilities"
    return h, sectores


def test_mercado_de_madrid_usa_el_ibex_y_la_mediana_del_sector():
    h, sectores = hist_es()
    m = radar.evaluar_mercado_es("Utilities", "AAA.MC", h, sectores)
    assert m["puntos"] == 15 and "IBEX 35" in m["detalle"][0]["texto"] and "3 compañeras" in m["detalle"][1]["texto"]
    h, sectores = hist_es(False, False)
    assert radar.evaluar_mercado_es("Utilities", "AAA.MC", h, sectores)["puntos"] == 0


def test_el_sector_no_se_compara_con_uno_mismo_y_exige_dos_companeras():
    h, sectores = hist_es(n_pares=1)
    m = radar.evaluar_mercado_es("Utilities", "AAA.MC", h, sectores)
    assert m["puntos"] == 7 and m["detalle"][1]["texto"].startswith("Sin dato")
    assert radar.evaluar_mercado_es(None, "AAA.MC", h, sectores)["detalle"][1]["texto"].startswith("Sin dato")
    assert radar.evaluar_mercado_es("Utilities", "AAA.MC", {}, sectores)["puntos"] == 0


def test_analizar_en_madrid_pone_euros_sector_y_dice_que_faltan_directivos():
    h, sectores = hist_es()
    extra = {"info": INFO_BUENA, "sorpresa": 0.12, "revisiones": {"suben": 10, "bajan": 0}, "directivos": None}
    r = radar.analizar(quote_es("AAA.MC", sector="Utilities"), tecnico_con_ruptura(), extra, h, "es", sectores)
    assert r["moneda"] == "EUR" and r["sector"] == "Servicios públicos"
    assert r["partes"]["catalizador"]["puntos"] == 25.0 and r["partes"]["sector_mercado"]["puntos"] == 15
    assert any("compras de directivos" in f for f in r["datos_que_faltan"])


def mundo_es(n=6):
    quotes, hist, extras = [], {}, {}
    for i in range(n):
        s = f"E{i}.MC"
        quotes.append(quote_es(s, precio=50.0 + i, sector="Utilities"))
        c = subida()
        c[-1] = c[-2] + 2.0
        hist[s] = velas(c, ultimo_volumen=3_000_000)
        extras[s] = {"info": INFO_BUENA, "sorpresa": 0.12, "revisiones": {"suben": 10, "bajan": 0}, "directivos": None}
    hist[radar.INDICE_ES] = PLANO.to_frame("Close").assign(Open=100.0, High=100.5, Low=99.5, Volume=1e6)
    return quotes, hist, extras


def test_busqueda_completa_de_madrid_se_guarda_aparte_del_radar_de_eeuu():
    quotes, hist, extras = mundo_es()
    t = radar.Trabajo()
    radar.buscar(t, universo=lambda: quotes, historias=lambda s: hist, finalista=lambda s: extras[s], ahora=AHORA, mercado="es")
    assert t.fase == "listo"
    u = radar.ultima("es")
    assert u["mercado"] == "es" and u["indice"] == "IBEX 35" and "directivos" in u["fuente"]
    assert 1 <= len(u["resultados"]) <= 5 and all(r["moneda"] == "EUR" for r in u["resultados"])
    assert radar.ultima("us") is None and radar.ultima() is None  # la lista de EE. UU. no se toca
    assert len(radar.senales_guardadas("es")) == len(u["resultados"]) and radar.senales_guardadas() == []


def test_madrid_pide_los_precios_de_todas_las_companeras_y_el_ibex():
    quotes, hist, extras = mundo_es()
    pedidos = []
    t = radar.Trabajo()
    radar.buscar(t, universo=lambda: quotes, historias=lambda s: pedidos.append(list(s)) or hist, finalista=lambda s: extras[s],
                 ahora=AHORA, mercado="es")
    assert "^IBEX" in pedidos[0] and "^GSPC" not in pedidos[0] and len([x for x in pedidos[0] if x.endswith(".MC")]) == 6


def test_el_sector_de_madrid_incluye_a_las_companeras_que_no_pasan_los_filtros():
    quotes, hist, extras = mundo_es(3)
    # dos compañeras del mismo sector bajo sus medias: no pasan el filtro, pero cuentan para medir el sector
    for s in ("B1.MC", "B2.MC"):
        quotes.append(quote_es(s, precio=40.0, m50=45.0, m200=50.0, sector="Utilities"))
        hist[s] = velas(subida(desde=100.0, paso=-0.3))
    t = radar.Trabajo()
    radar.buscar(t, universo=lambda: quotes, historias=lambda s: hist, finalista=lambda s: extras[s], ahora=AHORA, mercado="es")
    assert t.fase == "listo"
    texto = radar.ultima("es")["resultados"][0]["partes"]["sector_mercado"]["detalle"][1]["texto"]
    assert "4 compañeras" in texto  # 2 de las que suben + las 2 que no pasan el filtro


def test_si_falta_el_ibex_se_dice():
    quotes, hist, extras = mundo_es()
    hist.pop(radar.INDICE_ES)
    t = radar.Trabajo()
    radar.buscar(t, universo=lambda: quotes, historias=lambda s: hist, finalista=lambda s: extras[s], ahora=AHORA, mercado="es")
    assert t.fase == "error" and "IBEX 35" in t.mensaje and radar.ultima("es") is None


def test_api_mercado_valido_y_ultima_por_mercado(monkeypatch):
    assert cliente.get("/api/radar/ultima?mercado=es").json() is None
    assert cliente.get("/api/radar/ultima?mercado=jp").status_code == 400
    llamadas = []
    monkeypatch.setattr(radar, "lanzar", lambda mercado="us": llamadas.append(mercado) or radar.Trabajo())
    assert cliente.post("/api/radar?mercado=es", headers=CAB).status_code == 200
    assert cliente.post("/api/radar", headers=CAB).status_code == 200
    assert llamadas == ["es", "us"]
    assert cliente.post("/api/radar?mercado=jp", headers=CAB).status_code == 400
