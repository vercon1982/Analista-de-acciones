import pytest
from fastapi.testclient import TestClient

from app import competidores
from app.main import app
from app.precios import FalloFuente, NoEncontrada, SinCupo


def datos(nombre="Abc", per=20.0, om=0.30, mn=0.20, cv=0.10, de=50.0, roe=0.25, cap=1e9, n=300, subida=1.0, **extra):
    cierres = [100.0 + i * subida for i in range(n)]
    info = {"quoteType": "EQUITY", "longName": nombre, "currency": "USD", "marketCap": cap, "trailingPE": per,
            "operatingMargins": om, "profitMargins": mn, "revenueGrowth": cv, "debtToEquity": de,
            "returnOnEquity": roe, "industry": "Software", "sector": "Technology"} | extra
    return {"info": info, "cierres": cierres}


GRUPO = {"ABC": datos("Abc", per=30.0, om=0.40), "UNO": datos("Uno", per=10.0, om=0.10),
         "DOS": datos("Dos", per=20.0, om=0.20), "TRES": datos("Tres", per=40.0, om=0.30)}


def bajar(simbolo):
    if simbolo == "MALO":
        raise NoEncontrada(simbolo)
    if simbolo == "LIMITE":
        raise SinCupo
    return GRUPO[simbolo]


@pytest.fixture(autouse=True)
def aislada(monkeypatch, tmp_path):
    monkeypatch.setattr(competidores, "RUTA", tmp_path / "c.db")


def propuesta(s, info):
    return ["UNO", "DOS", "TRES"]


def test_la_fila_pasa_a_porcentajes_y_calcula_la_subida():
    f = competidores.fila("ABC", datos(subida=1.0))
    assert f["margen_operativo"] == pytest.approx(30.0) and f["roe"] == pytest.approx(25.0)
    assert f["deuda_capital"] == 50.0  # Yahoo ya lo da en %
    # 63 sesiones antes de la última (399) está 336: 399/336 - 1
    assert f["sube_3m"] == pytest.approx((399 / 336 - 1) * 100)
    assert f["sube_1a"] == pytest.approx((399 / 149 - 1) * 100)


def test_sin_dato_donde_yahoo_no_da():
    f = competidores.fila("ABC", datos(per=None, om=None, de=None, n=10))
    assert f["per"] is None and f["margen_operativo"] is None and f["deuda_capital"] is None
    assert f["sube_3m"] is None and f["sube_1a"] is None


def test_per_negativo_no_se_compara_y_se_marca_perdidas():
    f = competidores.fila("ABC", datos(per=-5.0, mn=-0.1))
    assert f["per"] is None and f["con_perdidas"] is True


def test_nan_se_trata_como_sin_dato():
    f = competidores.fila("ABC", datos(per=float("nan"), roe=float("inf")))
    assert f["per"] is None and f["roe"] is None


def test_medianas_sin_contar_la_propia_empresa_y_posicion():
    c = competidores.ficha("ABC", bajar, propuesta)
    assert c["origen"] == "propuesto" and c["comparables"] == 3
    assert c["medianas"]["per"] == 20.0  # mediana de 10, 20 y 40
    assert c["posicion"]["per"] == "encima" and c["posicion"]["margen_operativo"] == "encima"
    assert c["empresa"]["simbolo"] == "ABC"


def test_con_una_sola_empresa_no_hay_mediana():
    competidores.guardar("ABC", ["UNO"])
    c = competidores.ficha("ABC", bajar, propuesta)
    assert c["comparables"] == 1 and c["medianas"]["per"] is None and c["posicion"]["per"] is None


def test_una_empresa_que_falla_sale_con_su_motivo_y_no_cuenta():
    competidores.guardar("ABC", ["UNO", "MALO", "LIMITE"])
    c = competidores.ficha("ABC", bajar, propuesta)
    errores = {x["simbolo"]: x["error"] for x in c["competidores"]}
    assert errores["UNO"] is None
    assert "no tiene datos" in errores["MALO"] and "limitado" in errores["LIMITE"]
    assert c["comparables"] == 1


def test_si_falla_la_propia_empresa_falla_todo():
    with pytest.raises(NoEncontrada):
        competidores.ficha("MALO", bajar, propuesta)


def test_la_lista_elegida_manda_sobre_la_propuesta_y_se_puede_restaurar():
    assert competidores.guardar("ABC", [" uno ", "DOS", "dos", "ABC"]) == ["UNO", "DOS"]
    c = competidores.ficha("ABC", bajar, lambda s, i: pytest.fail("no debía pedir propuesta"))
    assert c["origen"] == "tuyo" and [x["simbolo"] for x in c["competidores"]] == ["UNO", "DOS"]
    competidores.restaurar("ABC")
    assert competidores.ficha("ABC", bajar, propuesta)["origen"] == "propuesto"


def test_lista_vacia_elegida_es_valida():
    competidores.guardar("ABC", [])
    c = competidores.ficha("ABC", bajar, propuesta)
    assert c["origen"] == "tuyo" and c["competidores"] == [] and c["comparables"] == 0


@pytest.mark.parametrize("mala", ["", "a b", "AAPL;rm", "<x>", 5, "X" * 40])
def test_codigos_no_validos(mala):
    with pytest.raises(competidores.ListaNoValida):
        competidores.guardar("ABC", ["UNO", mala])


def test_maximo_de_empresas():
    with pytest.raises(competidores.ListaNoValida):
        competidores.guardar("ABC", [f"E{i}" for i in range(competidores.MAX_GRUPO + 1)])


def test_proponer_sin_industria_o_con_fallo_de_yahoo(monkeypatch):
    assert competidores.proponer_de_yahoo("ABC", {}) == []

    def roto(clave):
        raise RuntimeError("yahoo")

    monkeypatch.setattr(competidores.yf, "Industry", roto)
    assert competidores.proponer_de_yahoo("ABC", {"industryKey": "software"}) == []


def test_proponer_quita_la_propia_y_da_candidatas(monkeypatch):
    import pandas as pd

    tabla = pd.DataFrame({"name": range(8)}, index=["ABC", "A1", "A2", "A3", "A4", "A5", "A6", "A7"])
    monkeypatch.setattr(competidores.yf, "Industry", lambda clave: type("I", (), {"top_companies": tabla})())
    assert competidores.proponer_de_yahoo("ABC", {"industryKey": "x"}) == ["A1", "A2", "A3", "A4", "A5", "A6", "A7"]


def test_la_memoria_evita_repetir_la_consulta(monkeypatch):
    llamadas = []
    monkeypatch.setattr(competidores, "descargar_empresa", lambda s: llamadas.append(s) or datos())
    competidores._memoria.clear()
    competidores.empresa_recordada("ZZZ")
    competidores.empresa_recordada("ZZZ")
    assert llamadas == ["ZZZ"]
    competidores._memoria.clear()


def test_banco_se_avisa(monkeypatch):
    g = dict(GRUPO, ABC=datos("Banco", sector="Financial Services"))
    c = competidores.ficha("ABC", g.__getitem__, propuesta)
    assert c["financiera"] is True


# --- API ---

cliente = TestClient(app, base_url="http://127.0.0.1")
CAB = {"X-Radar": "1"}


def test_api_put_y_delete_exigen_la_cabecera(monkeypatch):
    monkeypatch.setattr(competidores, "guardar", lambda s, m: pytest.fail("no debía guardar"))
    assert cliente.put("/api/competidores/ABC", json={"miembros": ["UNO"]}).status_code == 403
    assert cliente.delete("/api/competidores/ABC").status_code == 403


def test_api_put_valida_y_devuelve_la_ficha(monkeypatch):
    monkeypatch.setattr(competidores, "ficha", lambda s: {"simbolo": s, "origen": "tuyo"})
    r = cliente.put("/api/competidores/abc", json={"miembros": ["uno", "dos"]}, headers=CAB)
    assert r.status_code == 200 and r.json()["simbolo"] == "ABC"
    assert competidores.grupo_guardado("ABC") == ["UNO", "DOS"]
    r = cliente.put("/api/competidores/ABC", json={"miembros": ["a b"]}, headers=CAB)
    assert r.status_code == 422 and "no es un código válido" in r.json()["detail"]
    assert cliente.put("/api/competidores/ABC", json={"miembros": "UNO"}, headers=CAB).status_code == 422
    assert cliente.put("/api/competidores/a;b", json={"miembros": []}, headers=CAB).status_code == 422


def test_api_delete_restaura(monkeypatch):
    monkeypatch.setattr(competidores, "ficha", lambda s: {"simbolo": s, "origen": "propuesto"})
    competidores.guardar("ABC", ["UNO"])
    assert cliente.delete("/api/competidores/ABC", headers=CAB).json()["origen"] == "propuesto"
    assert competidores.grupo_guardado("ABC") is None


@pytest.mark.parametrize("fallo,codigo", [(NoEncontrada("X"), 404), (SinCupo(), 429), (FalloFuente("x"), 502)])
def test_api_get_errores(monkeypatch, fallo, codigo):
    def ficha(s):
        raise fallo

    monkeypatch.setattr(competidores, "ficha", ficha)
    assert cliente.get("/api/competidores/ABC").status_code == codigo


# --- tamaño y empresas sin cifras ---

def test_la_lista_propuesta_descarta_empresas_de_tamano_muy_distinto():
    g = {"ABC": datos("Abc", cap=1e12), "ENANA": datos("Enana", cap=1e9), "GIGANTE": datos("Gigante", cap=1e14),
         "PAR": datos("Par", cap=5e11)}
    c = competidores.ficha("ABC", g.__getitem__, lambda s, i: ["ENANA", "PAR", "GIGANTE"])
    assert [x["simbolo"] for x in c["competidores"]] == ["PAR"]
    assert [x["simbolo"] for x in c["descartadas"]] == ["ENANA", "GIGANTE"]
    assert c["comparables"] == 1


def test_la_lista_elegida_no_se_descarta_por_tamano():
    g = {"ABC": datos("Abc", cap=1e12), "ENANA": datos("Enana", cap=1e9)}
    competidores.guardar("ABC", ["ENANA"])
    c = competidores.ficha("ABC", g.__getitem__, propuesta)
    assert [x["simbolo"] for x in c["competidores"]] == ["ENANA"] and c["descartadas"] == []


def test_la_propuesta_se_limita_a_cinco_buenas():
    g = {"ABC": datos("Abc")} | {f"E{i}": datos(f"E{i}") for i in range(8)}
    c = competidores.ficha("ABC", g.__getitem__, lambda s, i: [f"E{i}" for i in range(8)])
    assert len(c["competidores"]) == competidores.PROPUESTA


def test_empresa_sin_ninguna_cifra_sale_con_error_y_no_cuenta():
    vacia = {"info": {"quoteType": "EQUITY", "longName": "Vacia"}, "cierres": []}
    g = {"ABC": datos("Abc"), "VACIA": vacia, "UNO": datos("Uno")}
    competidores.guardar("ABC", ["VACIA", "UNO"])
    c = competidores.ficha("ABC", g.__getitem__, propuesta)
    assert c["comparables"] == 1
    assert next(x for x in c["competidores"] if x["simbolo"] == "VACIA")["error"].startswith("Yahoo no tiene cifras")


def test_la_propuesta_no_enseña_empresas_que_fallan():
    g = {"ABC": datos("Abc"), "UNO": datos("Uno")}

    def bajar2(s):
        if s == "RARA":
            raise NoEncontrada(s)
        return g[s]

    c = competidores.ficha("ABC", bajar2, lambda s, i: ["RARA", "UNO"])
    assert [x["simbolo"] for x in c["competidores"]] == ["UNO"]
