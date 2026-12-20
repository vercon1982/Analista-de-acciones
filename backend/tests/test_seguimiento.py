import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import seguimiento as s
from app.main import app
from app.precios import FalloFuente, NoEncontrada, SinCupo

CSV = """COLUMN,0
DES,AAPL,STK,SMART/AMEX,,,,,
DES,SAN,STK,SMART/BM,,,,,
DES,9988,STK,SEHK,,,,,
DES,BABA,STK,SMART/AMEX,,,,,
DES,MOG A,STK,SMART/AMEX,,,,,
DES,AI,STK,SMART/FWB,,,,,
DES,IE0031786142,FUND,ALLFUNDS,,,,,
DES,XYZ,STK,SMART/RARA,,,,,
COLUMN,1
"""


@pytest.fixture(autouse=True)
def aislada(monkeypatch, tmp_path):
    monkeypatch.setattr(s, "RUTA", tmp_path / "s.db")
    s.olvidar_tabla()
    s._trabajos.clear()
    s._resultados.clear()


# ---------------------------------------------------------------- lectura del archivo

@pytest.mark.parametrize("codigo,tipo,bolsa,esperado", [
    ("AAPL", "STK", "AMEX", "AAPL"),
    ("SAN", "STK", "BM", "SAN.MC"),
    ("9988", "STK", "SEHK", "9988.HK"),
    ("700", "STK", "SEHK", "0700.HK"),
    ("NEO", "STK", "TSE", "NEO.TO"),
    ("285A", "STK", "TSEJ", "285A.T"),
    ("MOG A", "STK", "AMEX", "MOG-A"),
    ("EMIM", "STK", "AEB", "EMIM.AS"),
    ("IGLN", "STK", "LSEETF", "IGLN.L"),
    ("PRY", "STK", "BVME", "PRY.MI"),
    ("ABB", "STK", "SFB", "ABB.ST"),
])
def test_traduce_codigos_de_tws_a_yahoo(codigo, tipo, bolsa, esperado):
    assert s.traducir(codigo, tipo, bolsa) == (esperado, None)


def test_no_inventa_lo_que_no_sabe_traducir():
    sim, motivo = s.traducir("IE0031786142", "FUND", "ALLFUNDS")
    assert sim is None and "ISIN" in motivo
    sim, motivo = s.traducir("XYZ", "STK", "RARA")
    assert sim is None and "RARA" in motivo


def test_lee_solo_las_lineas_de_valores():
    lineas = s.leer_archivo(CSV)
    assert [l["codigo"] for l in lineas] == ["AAPL", "SAN", "9988", "BABA", "MOG A", "AI", "IE0031786142", "XYZ"]
    assert lineas[1]["simbolo"] == "SAN.MC" and lineas[1]["bolsa"] == "BM"
    assert lineas[6]["simbolo"] is None and lineas[7]["simbolo"] is None


def test_un_archivo_sin_valores_da_un_error_claro():
    with pytest.raises(s.ListaNoValida, match="DES"):
        s.leer_archivo("COLUMN,0\nCOLUMN,1\n")


def test_rechaza_un_archivo_enorme():
    with pytest.raises(s.ListaNoValida, match="demasiado grande"):
        s.leer_archivo("DES,A,STK,SMART/AMEX\n" * 20000)


def test_un_codigo_con_caracteres_raros_no_se_acepta():
    lineas = s.leer_archivo("DES,A;B&C,STK,SMART/AMEX,,,\nDES,AAPL,STK,SMART/AMEX\n")
    assert lineas[0]["simbolo"] is None and "caracteres" in lineas[0]["motivo"]
    assert lineas[1]["simbolo"] == "AAPL"


# ---------------------------------------------------------------- agrupar por empresa

@pytest.mark.parametrize("a,b", [
    ("Capricor Therapeutics, Inc.", "CAPRICOR THERAPEUTICS INC"),
    ("L'Air Liquide S.A.", "Air Liquide S.A. (ADR)"),
    ("Alibaba Group Holding Limited", "ALIBABA GROUP HOLDING LTD"),
    ("Sanofi", "SANOFI-ADR"),
])
def test_dos_cotizaciones_de_la_misma_empresa_tienen_la_misma_clave(a, b):
    assert s.clave_nombre(a) == s.clave_nombre(b) is not None


def test_empresas_distintas_no_se_juntan():
    assert s.clave_nombre("Acciona, S.A.") != s.clave_nombre("Acciona Energía")
    assert s.clave_nombre(None) is None


def cot(simbolo, nombre, bolsa, tipo="accion"):
    return {"simbolo": simbolo, "nombre": nombre, "tipo": tipo, "moneda": "USD", "bolsa": bolsa}


def test_una_fila_por_empresa_con_la_principal_de_ee_uu():
    r = s.agrupar([cot("4LN2.F", "Capricor Therapeutics, Inc.", "FRA"), cot("CAPR", "Capricor Therapeutics, Inc.", "NMS"),
                   cot("AAPL", "Apple Inc.", "NMS")])
    assert [e["simbolo"] for e in r] == ["CAPR", "AAPL"]  # orden de la primera aparición en el archivo
    assert r[0]["tambien"] == [{"simbolo": "4LN2.F", "bolsa": "FRA"}] and r[1]["tambien"] == []


def test_prefiere_ee_uu_luego_madrid_luego_otras_luego_alemanas_y_por_ultimo_otc():
    n = "Empresa Global"
    for orden, esperada in [(["PNK", "FRA", "TOR", "MCE", "NMS"], "NMS"), (["PNK", "FRA", "TOR", "MCE"], "MCE"),
                            (["PNK", "FRA", "TOR"], "TOR"), (["PNK", "FRA"], "FRA"), (["PNK"], "PNK")]:
        r = s.agrupar([cot(f"E.{b}", n, b) for b in orden])
        assert len(r) == 1 and r[0]["bolsa"] == esperada and len(r[0]["tambien"]) == len(orden) - 1


def test_a_igualdad_gana_la_primera_del_archivo():
    r = s.agrupar([cot("7011.T", "Mitsubishi Heavy", "JPX"), cot("MIH.F", "Mitsubishi Heavy", "FRA")])
    assert r[0]["simbolo"] == "7011.T"


def test_sin_nombre_no_se_juntan_por_error():
    r = s.agrupar([cot("A", None, "NMS"), cot("B", None, "NMS")])
    assert len(r) == 2


# ---------------------------------------------------------------- importación con vista previa

EMPRESAS = {"AAPL": cot("AAPL", "Apple Inc.", "NMS"), "SAN.MC": cot("SAN.MC", "Banco Santander, S.A.", "MCE"),
            "9988.HK": cot("9988.HK", "Alibaba Group Holding Limited", "HKG"), "BABA": cot("BABA", "Alibaba Group Holding Limited", "NYQ"),
            "MOG-A": cot("MOG-A", "Moog Inc.", "NYQ"), "AI.PA": cot("AI.PA", "L'Air Liquide S.A.", "PAR")}


def preparar(texto=CSV, tiene=None, empresa=None):
    t = s.Trabajo()
    s.preparar(t, texto, existen=lambda sims: {x for x in sims if x in (tiene if tiene is not None else EMPRESAS)},
               empresa=empresa or (lambda x: EMPRESAS[x]))
    return t


def test_la_vista_previa_agrupa_y_separa_lo_que_no_se_puede_resolver():
    t = preparar()
    assert t.fase == "listo"
    v = t.vista
    assert v["lineas"] == 8 and v["repetidas"] == 1
    assert [e["simbolo"] for e in v["entradas"]] == ["AAPL", "SAN.MC", "BABA", "MOG-A", "AI.PA"]
    assert {x["codigo"] for x in v["sin_resolver"]} == {"IE0031786142", "XYZ"}
    assert next(e for e in v["entradas"] if e["simbolo"] == "BABA")["tambien"][0]["simbolo"] == "9988.HK"
    assert t.hechas == t.total == 6


def test_usa_la_alternativa_comprobada_si_el_codigo_del_broker_no_tiene_precio():
    # AI.F no existe en Yahoo; AI.PA sí (se pidió dos veces: la línea y la comprobación de la alternativa)
    t = preparar()
    assert any(e["simbolo"] == "AI.PA" for e in t.vista["entradas"])
    t = preparar(tiene={"AAPL"})
    assert {x["codigo"] for x in t.vista["sin_resolver"]} >= {"SAN", "AI"}
    assert "AI.F" in next(x for x in t.vista["sin_resolver"] if x["codigo"] == "AI")["motivo"]


def test_si_yahoo_no_da_los_datos_de_la_empresa_queda_sin_resolver():
    def empresa(x):
        if x == "AAPL":
            raise NoEncontrada(x)
        return EMPRESAS[x]
    t = preparar(empresa=empresa)
    assert t.fase == "listo" and all(e["simbolo"] != "AAPL" for e in t.vista["entradas"])
    assert any(x["codigo"] == "AAPL" for x in t.vista["sin_resolver"])


def test_si_yahoo_limita_las_consultas_lo_avisa_pero_no_inventa():
    def empresa(x):
        if x == "SAN.MC":
            raise SinCupo
        return EMPRESAS[x]
    t = preparar(empresa=empresa)
    assert t.fase == "listo" and t.vista["aviso"] and "limitado" in t.vista["aviso"]
    assert all(e["simbolo"] != "SAN.MC" for e in t.vista["entradas"])


@pytest.mark.parametrize("error,motivo", [(SinCupo, "cupo"), (FalloFuente, None)])
def test_un_fallo_de_yahoo_al_comprobar_precios_da_error_visible(error, motivo):
    def roto(sims):
        raise error
    t = s.Trabajo()
    s.preparar(t, CSV, existen=roto, empresa=lambda x: EMPRESAS[x])
    assert t.fase == "error" and t.motivo == motivo and t.mensaje


def test_un_archivo_que_no_es_la_lista_da_error():
    t = s.Trabajo()
    s.preparar(t, "hola,mundo\n", existen=lambda x: set(), empresa=lambda x: {})
    assert t.fase == "error" and "DES" in t.mensaje


def test_cancelar_detiene_la_importacion():
    t = s.Trabajo()
    t.cancelar.set()
    s.preparar(t, CSV, existen=lambda x: set(x), empresa=lambda x: EMPRESAS[x])
    assert t.fase == "cancelado" and t.vista is None


def test_confirmar_guarda_menos_lo_desmarcado_y_no_duplica():
    t = preparar()
    assert s.listar() == []  # la vista previa no guarda nada
    r = s.confirmar(t, ["mog-a"])
    assert r == {"guardadas": 4, "ya_estaban": 0, "excluidas": 1}
    assert [v["simbolo"] for v in s.listar()] == ["AAPL", "SAN.MC", "BABA", "AI.PA"]
    t2 = preparar()
    assert s.confirmar(t2, []) == {"guardadas": 1, "ya_estaban": 4, "excluidas": 0}


def test_no_se_puede_confirmar_dos_veces_ni_antes_de_tiempo():
    t = preparar()
    s.confirmar(t, [])
    with pytest.raises(s.ListaNoValida):
        s.confirmar(t, [])
    with pytest.raises(s.ListaNoValida):
        s.confirmar(s.Trabajo(), [])


def test_un_etc_que_yahoo_llama_accion_se_trata_como_fondo(monkeypatch):
    class Falso:
        def __init__(self, info):
            self.info = info
    monkeypatch.setattr(s.yf, "Ticker", lambda x: Falso({"quoteType": "EQUITY", "longName": "iShares Physical Gold ETC", "currency": "USD", "exchange": "LSE"}))
    assert s.datos_empresa("IGLN.L")["tipo"] == "fondo"
    monkeypatch.setattr(s.yf, "Ticker", lambda x: Falso({"quoteType": "EQUITY", "longName": "Etcheverry Corp", "currency": "USD", "exchange": "NMS"}))
    assert s.datos_empresa("ETCH")["tipo"] == "accion"
    monkeypatch.setattr(s.yf, "Ticker", lambda x: Falso({"quoteType": "ETF", "longName": "Vanguard FTSE All-World", "currency": "EUR", "exchange": "AMS"}))
    assert s.datos_empresa("VWCE.AS")["tipo"] == "fondo"


# ---------------------------------------------------------------- la lista guardada

def test_agregar_quitar_y_buscar_por_codigo_secundario():
    s.agregar({**EMPRESAS["BABA"], "tambien": [{"simbolo": "9988.HK", "bolsa": "HKG"}], "origen": "importado"})
    assert s.principal_de("BABA") == "BABA" and s.principal_de("9988.HK") == "BABA" and s.principal_de("AAPL") is None
    assert s.codigos() == {"BABA": "BABA", "9988.HK": "BABA"}
    assert s.agregar({**EMPRESAS["BABA"], "tambien": []}) is False
    assert s.agregar({**EMPRESAS["9988.HK"], "tambien": []}) is False  # ya está como «también cotiza en»
    assert s.quitar("9988.HK") is True and s.listar() == []
    assert s.quitar("9988.HK") is False


def test_agregar_manual_busca_los_datos_en_yahoo_y_es_idempotente():
    llamadas = []
    def empresa(x):
        llamadas.append(x)
        return EMPRESAS[x]
    assert s.agregar_manual("AAPL", empresa) == {"en_lista": True, "principal": "AAPL", "nuevo": True}
    assert s.agregar_manual("AAPL", empresa)["nuevo"] is False and llamadas == ["AAPL"]
    assert s.listar()[0]["origen"] == "manual"


def test_agregar_manual_de_un_codigo_que_no_existe_no_guarda_nada():
    def empresa(x):
        raise NoEncontrada(x)
    with pytest.raises(NoEncontrada):
        s.agregar_manual("NOEXISTE", empresa)
    assert s.listar() == []


def test_un_simbolo_invalido_no_se_guarda():
    with pytest.raises(s.ListaNoValida):
        s.agregar({"simbolo": "a b;", "tipo": "accion", "tambien": []})


# ---------------------------------------------------------------- la tabla

def serie(n, inicio=100.0, paso=1.0, fin="2026-12-18"):
    idx = pd.bdate_range(end=fin, periods=n)
    return pd.Series([inicio + i * paso for i in range(n)], index=idx)


def valor(simbolo="AAPL", tipo="accion"):
    return {"simbolo": simbolo, "nombre": "X", "tipo": tipo, "moneda": "USD", "bolsa": "NMS", "tambien": [], "origen": "manual"}


def test_la_fila_calcula_cambio_distancia_a_las_medias_y_rsi():
    f = s.fila_tabla(valor(), serie(250))
    assert f["precio"] == 349.0 and f["fecha"] == "2026-12-18"
    assert f["cambio_pct"] == pytest.approx((349 / 348 - 1) * 100, abs=0.01)
    m50 = sum(range(300, 350)) / 50  # media de los últimos 50 cierres: 300..349
    assert f["vs_media_50"] == pytest.approx((349 / m50 - 1) * 100, abs=0.01)
    assert f["vs_media_200"] > f["vs_media_50"] > 0
    assert f["rsi"] == 100.0  # solo sube


def test_con_poca_historia_las_medias_salen_sin_dato():
    f = s.fila_tabla(valor(), serie(60))
    assert f["vs_media_50"] is not None and f["vs_media_200"] is None
    f = s.fila_tabla(valor(), serie(10))
    assert f["precio"] is not None and f["vs_media_50"] is None and f["rsi"] is None
    f = s.fila_tabla(valor(), serie(1))
    assert f["cambio_pct"] is None


def test_sin_precios_la_fila_queda_sin_dato_en_vez_de_inventar():
    f = s.fila_tabla(valor(), None)
    assert f["precio"] is None and f["rsi"] is None and f["nombre"] == "X"


def test_la_tabla_pide_una_sola_descarga_y_la_recuerda_unos_minutos():
    s.agregar({**valor("AAPL"), "tambien": []})
    s.agregar({**valor("MSFT"), "tambien": []})
    pedidos = []
    def bajar(sims):
        pedidos.append(sims)
        return {"AAPL": serie(250)}
    t = s.tabla(bajar)
    assert pedidos == [["AAPL", "MSFT"]] and t["total"] == 2 and t["sin_dato"] == 1
    assert [f["simbolo"] for f in t["filas"]] == ["AAPL", "MSFT"] and t["fuente"]
    s.tabla(bajar)
    assert len(pedidos) == 1  # recordada
    s.olvidar_tabla()
    s.tabla(bajar)
    assert len(pedidos) == 2


def test_la_tabla_vacia_no_llama_a_yahoo():
    t = s.tabla(lambda sims: pytest.fail("no debía descargar"))
    assert t["filas"] == [] and t["total"] == 0


# ---------------------------------------------------------------- fechas de resultados

def test_resultados_solo_de_acciones_y_recuerda_lo_consultado():
    s.agregar({**valor("AAPL"), "tambien": []})
    s.agregar({**valor("SPY", "fondo"), "tambien": []})
    llamadas = []
    def consultar(x):
        llamadas.append(x)
        return "2027-01-29"
    r = s.resultados(consultar)
    assert r["fechas"] == {"AAPL": "2027-01-29"} and r["incompleto"] is False and llamadas == ["AAPL"]
    s.resultados(consultar)
    assert llamadas == ["AAPL"]


def test_resultados_si_yahoo_limita_lo_avisa_y_no_inventa_fechas():
    from yfinance.exceptions import YFRateLimitError
    s.agregar({**valor("AAPL"), "tambien": []})
    def consultar(x):
        raise YFRateLimitError()
    r = s.resultados(consultar)
    assert r["incompleto"] is True and r["fechas"] == {}


def test_un_fallo_suelto_es_sin_fecha_no_un_error():
    s.agregar({**valor("AAPL"), "tambien": []})
    def consultar(x):
        raise RuntimeError("raro")
    assert s.resultados(consultar)["fechas"] == {"AAPL": None}


# ---------------------------------------------------------------- la API

cliente = TestClient(app, base_url="http://127.0.0.1")
CAB = {"X-Radar": "1"}


def test_api_lista_vacia_y_codigos(monkeypatch):
    monkeypatch.setattr(s, "descargar_cierres", lambda sims: pytest.fail("no debía descargar"))
    r = cliente.get("/api/seguimiento")
    assert r.status_code == 200 and r.json()["filas"] == []
    assert cliente.get("/api/seguimiento/codigos").json() == {}


def test_api_las_acciones_que_cambian_cosas_exigen_la_cabecera():
    assert cliente.put("/api/seguimiento/AAPL").status_code == 403
    assert cliente.delete("/api/seguimiento/AAPL").status_code == 403
    assert cliente.post("/api/seguimiento/importar", json={"texto": CSV}).status_code == 403
    assert cliente.delete("/api/seguimiento/importar/abc").status_code == 403
    assert cliente.post("/api/seguimiento/importar/abc/confirmar", json={}).status_code == 403


def test_api_estrella_anade_y_quita(monkeypatch):
    monkeypatch.setattr(s, "agregar_manual", lambda x: {"en_lista": True, "principal": x, "nuevo": True})
    assert cliente.put("/api/seguimiento/aapl", headers=CAB).json() == {"en_lista": True, "principal": "AAPL", "nuevo": True}
    r = cliente.delete("/api/seguimiento/AAPL", headers=CAB)
    assert r.status_code == 200 and r.json() == {"en_lista": False, "quitada": False}


def test_api_anadir_y_quitar_de_verdad(monkeypatch):
    original = s.agregar_manual
    monkeypatch.setattr(s, "agregar_manual", lambda x: original(x, lambda y: EMPRESAS[y]))
    assert cliente.put("/api/seguimiento/AAPL", headers=CAB).json()["nuevo"] is True
    assert cliente.get("/api/seguimiento/codigos").json() == {"AAPL": "AAPL"}
    assert cliente.delete("/api/seguimiento/AAPL", headers=CAB).json() == {"en_lista": False, "quitada": True}
    assert cliente.get("/api/seguimiento/codigos").json() == {}


def test_api_codigo_invalido_y_codigo_que_yahoo_no_conoce(monkeypatch):
    assert cliente.put("/api/seguimiento/a%20b", headers=CAB).status_code == 422
    def no(x):
        raise NoEncontrada(x)
    monkeypatch.setattr(s, "agregar_manual", no)
    r = cliente.put("/api/seguimiento/ZZZZ", headers=CAB)
    assert r.status_code == 404 and "ZZZZ" in r.json()["detail"]
    monkeypatch.setattr(s, "agregar_manual", lambda x: (_ for _ in ()).throw(SinCupo()))
    assert cliente.put("/api/seguimiento/AAPL", headers=CAB).status_code == 429


def test_api_importar_con_vista_previa_y_confirmar(monkeypatch):
    monkeypatch.setattr(s, "con_precio", lambda sims: {x for x in sims if x in EMPRESAS})
    monkeypatch.setattr(s, "datos_empresa", lambda x: EMPRESAS[x])
    # preparar() usa los valores por defecto de su definición: se sustituye el hilo por una llamada directa
    def lanzar(texto):
        t = s.Trabajo()
        s._trabajos[t.id] = t
        s.preparar(t, texto, existen=lambda sims: {x for x in sims if x in EMPRESAS}, empresa=lambda x: EMPRESAS[x])
        return t
    monkeypatch.setattr(s, "lanzar", lanzar)
    r = cliente.post("/api/seguimiento/importar", json={"texto": CSV}, headers=CAB)
    assert r.status_code == 202 and r.json()["fase"] == "listo"
    id_ = r.json()["id"]
    estado = cliente.get(f"/api/seguimiento/importar/{id_}").json()
    assert len(estado["vista"]["entradas"]) == 5 and cliente.get("/api/seguimiento/codigos").json() == {}
    ok = cliente.post(f"/api/seguimiento/importar/{id_}/confirmar", json={"excluir": ["AAPL"]}, headers=CAB)
    assert ok.status_code == 200 and ok.json()["guardadas"] == 4
    assert "AAPL" not in cliente.get("/api/seguimiento/codigos").json()
    assert cliente.post(f"/api/seguimiento/importar/{id_}/confirmar", json={}, headers=CAB).status_code == 409


def test_api_archivo_invalido_o_inexistente():
    r = cliente.post("/api/seguimiento/importar", json={"texto": "esto no es una lista"}, headers=CAB)
    assert r.status_code == 422 and "DES" in r.json()["detail"]
    assert cliente.get("/api/seguimiento/importar/noexiste").status_code == 404
    assert cliente.post("/api/seguimiento/importar/noexiste/confirmar", json={}, headers=CAB).status_code == 404
    assert cliente.post("/api/seguimiento/importar", json={"texto": "x" * (s.MAX_TEXTO + 1)}, headers=CAB).status_code == 422


def test_api_la_tabla_traduce_los_errores_de_yahoo(monkeypatch):
    s.agregar({**valor("AAPL"), "tambien": []})
    monkeypatch.setattr(s, "descargar_cierres", lambda sims: (_ for _ in ()).throw(SinCupo()))
    assert cliente.get("/api/seguimiento").status_code == 429
    s.olvidar_tabla()
    monkeypatch.setattr(s, "descargar_cierres", lambda sims: (_ for _ in ()).throw(FalloFuente("x")))
    assert cliente.get("/api/seguimiento").status_code == 502
