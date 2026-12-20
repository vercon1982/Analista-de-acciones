import json

import pytest
from fastapi.testclient import TestClient

from app import analistas, cifras, competidores, fundamentales, informe, informes_guardados, noticias, precios
from app.main import app

FICHA_COMPETIDORES = competidores.ficha  # la de verdad, por si otra prueba la sustituye


SECCIONES = ("fundamentales", "valoracion", "tecnico_semanal", "tecnico_diario", "catalizadores")


def caso(p):
    return {"probabilidad": p, "explicacion": "texto"}


def texto_valido():
    seccion = {"lectura": "texto", "puntos": [{"etiqueta": "Dato", "texto": "texto"}] * 3}
    t = {k: seccion if k in SECCIONES else "texto" for k in informe.ESQUEMA["required"]}
    t |= {"puntuacion": 60, "confianza": "media", "resumen": ["a"] * 5, "datos_que_faltan": [],
          "riesgos": [{"gravedad": "alta", "titulo": "t", "explicacion": "e"}] * 2,
          "escenarios": [{"plazo": p, "bajista": caso(25), "base": caso(50), "alcista": caso(25)}
                         for p in ("1 semana", "1 mes", "3 meses")]}
    return t


def marco():
    velas = [{"close": 10.0 + i, "high": 11.0 + i, "low": 9.0 + i} for i in range(300)]
    return {"velas": velas, "indicadores": {
        "medias": {"20": 300.5, "50": 280.25, "200": None}, "rsi": 61.234,
        "macd": {"linea": 1.5, "senal": 1.2, "histograma": 0.3}, "atr": 2.0, "atr_pct": 0.65}}


PRECIOS = {"simbolo": "ABC", "nombre": "Abc Inc.", "moneda": "USD", "mercado": "NASDAQ", "precio": 1309.0,
           "cambio_pct": -1.234, "fecha_sesion": "2026-12-16", "fuente": "Yahoo", "diario": marco(), "semanal": marco(),
           "soportes": [1200.0], "resistencias": [], "volumen_relativo": None,
           "fuerza_relativa": {"indice": "S&P 500", "3": 4.56, "6": None}}


def test_formato_espanol_y_sin_dato():
    d = informe.preparar(PRECIOS, None)
    assert d["precio"] == "1.309,00 USD"
    assert d["variación del día"] == "-1,23 %"
    assert d["técnico diario"]["media de 200 sesiones"] == "Sin dato USD" or d["técnico diario"]["media de 200 sesiones"] == "Sin dato"
    assert d["fuerza relativa"]["6 meses"] == "Sin dato"


@pytest.mark.parametrize("frase", [
    "Cotiza a 1.309,00 USD.", "Cotiza a 1.309 USD.", "Ha caído un 1,23 % hoy.", "El RSI es 61,2.",
    "Sobre la media de 200 sesiones, a 3 meses.", "Sin cifras.",
    "En torno a 300 USD.", "Por encima del 40 %: cautela.",
])
def test_cifras_que_estan_en_los_datos(frase):
    assert cifras.dudosas({"a": frase}, informe.preparar(PRECIOS, None)) == []


@pytest.mark.parametrize("frase,mala", [
    ("Podría llegar a 1.750 USD.", "1.750"), ("El RSI es 74,8.", "74,8"), ("Gana un 37 % más.", "37"),
])
def test_cifras_inventadas(frase, mala):
    assert cifras.dudosas({"a": [{"b": frase}]}, informe.preparar(PRECIOS, None)) == [mala]


def test_las_cuatro_secciones_piden_lista():
    for k in SECCIONES:
        s = informe.ESQUEMA["properties"][k]
        assert set(s["properties"]) == {"lectura", "puntos"} and s["properties"]["puntos"]["maxItems"] == 12


def test_cifras_dentro_de_las_listas():
    texto = {"fundamentales": {"lectura": "Cotiza a 1.309,00 USD.", "puntos": [{"etiqueta": "RSI", "texto": "Vale 99,9."}]}}
    assert cifras.dudosas(texto, informe.preparar(PRECIOS, None)) == ["99,9"]


ANALISTAS = {"simbolo": "ABC", "moneda": "USD", "precio": 1300.0, "consenso": "Comprar", "valoracion_media": 2.0,
             "fuente": "Yahoo Finance", "ultimo_cambio": "2026-12-14",
             "objetivo": {"medio": 1400.0, "mediano": 1390.0, "maximo": 1600.0, "minimo": 1000.0, "analistas": 30,
                          "distancia": {"medio": 7.7, "mediano": 6.9, "maximo": 23.1, "minimo": -23.1}},
             "reparto": [{"nombre": "Comprar", "n": 20, "pct": 66.7}, {"nombre": "Mantener", "n": 10, "pct": 33.3}],
             "casas": [{"fecha": "2026-12-14", "casa": "Banco A", "accion": "Sube la recomendación", "de": "Mantener",
                        "a": "Comprar", "objetivo": 1400.0, "objetivo_previo": 1300.0, "cambio_objetivo": 7.7}]}


def test_los_analistas_llegan_a_la_ia_formateados():
    d = informe.preparar(PRECIOS, None, ANALISTAS)["analistas"]
    assert d["precio objetivo medio"] == "1.400,00 USD (+7,7 % frente al precio de Yahoo)"
    assert d["número de analistas"] == "30"
    assert d["reparto de recomendaciones"]["Comprar"] == "20 (67 %)"
    assert d["últimos cambios de las casas de análisis"][0].startswith("14/12/2026 Banco A: Sube la recomendación, de Mantener a Comprar")


def test_sin_analistas_se_dice_sin_dato():
    assert informe.preparar(PRECIOS, None)["analistas"].startswith("Sin dato")
    sin_casas = {**ANALISTAS, "casas": [], "objetivo": None, "reparto": None}
    d = informe.preparar(PRECIOS, None, sin_casas)["analistas"]
    assert d["precio objetivo"] == "Sin dato" and d["últimos cambios de las casas de análisis"].startswith("Sin dato")


def test_cifras_de_analistas_son_validas_y_las_inventadas_no():
    datos = informe.preparar(PRECIOS, None, ANALISTAS)
    assert cifras.dudosas({"a": "El objetivo medio es 1.400,00 USD, un +7,7 % más, según 30 analistas."}, datos) == []
    assert cifras.dudosas({"a": "El objetivo sube a 1.850 USD."}, datos) == ["1.850"]


def test_ejecutar_guarda_los_analistas(monkeypatch, aislado):
    monkeypatch.setattr(analistas, "ficha", lambda s: ANALISTAS)
    t = informe.Trabajo("ABC")
    informe.ejecutar(t, ia=lambda datos, t: texto_valido())
    [g] = informes_guardados.listar("ABC")
    assert g["analistas"]["objetivo"]["medio"] == 1400.0 and "Analistas: Yahoo Finance" in g["fuentes"]


NOTICIAS = {
    "simbolo": "ABC", "prensa_error": False, "sec": "ok", "fuente_prensa": "Yahoo", "fuente_oficial": "SEC",
    "prensa": [{"titulo": "Abc sube mucho", "resumen": "Resumen.", "fecha": "2026-12-16T10:00:00Z", "medio": "Medio A", "url": None}],
    "oficiales": [{"fecha": "2026-12-01", "formulario": "8-K", "tipo": "Hecho relevante", "asunto": "Resultados", "url": "u"}],
    "directivos": [{"fecha": "2026-12-10", "formulario": "4", "url": "u",
                    "detalle": {"nombre": "Perez Ana", "cargo": "CFO", "operaciones": [{"tipo": "Venta", "acciones": 2398.0, "precio": 350.37}]}}],
}


def test_noticias_llegan_a_la_ia_separando_prensa_y_hechos():
    d = informe.preparar(PRECIOS, None, None, NOTICIAS)["noticias y hechos oficiales"]
    prensa, oficiales, directivos = d.values()
    assert prensa == ["16/12/2026 Medio A: Abc sube mucho — Resumen."]
    assert oficiales == ["01/12/2026 Hecho relevante (8-K): Resultados"]
    assert directivos == ["10/12/2026 Perez Ana (CFO): Venta de 2.398 acciones a 350,37 USD"]
    assert "no hechos comprobados" in list(d)[0] and "son hechos" in list(d)[1]


CNMV = {"estado": "ok", "desde": "2026-12-17", "fuente": "CNMV", "consultado": "x", "avisos": [
    {"fecha": "2026-12-17T20:27:44+01:00", "tipo": "Otra información relevante", "tema": "Recompra de acciones",
     "resumen": "Operaciones del programa", "url": "https://www.cnmv.es/x"}]}


def test_cnmv_llega_a_la_ia_separada_de_la_prensa_y_sustituye_a_la_sec():
    es = {**NOTICIAS, "sec": "no_cubre", "oficiales": [], "directivos": [], "cnmv": CNMV}
    d = informe.preparar(PRECIOS, None, None, es)["noticias y hechos oficiales"]
    claves = list(d)
    assert len(claves) == 2 and "prensa" in claves[0] and "CNMV" in claves[1] and "son hechos" in claves[1]
    assert d[claves[1]] == ["17/12/2026 20:27 Otra información relevante — Recompra de acciones: Operaciones del programa"]


@pytest.mark.parametrize("estado,desde,texto", [
    ("ok", "2026-12-17", "Ninguno guardado (la app solo guarda los avisos desde el 17/12/2026"),
    ("error", None, "la CNMV no ha respondido"),
    ("sin_nombre", None, "no se ha podido reconocer a la empresa"),
])
def test_cnmv_vacia_explica_por_que(estado, desde, texto):
    es = {**NOTICIAS, "cnmv": {**CNMV, "estado": estado, "desde": desde, "avisos": []}}
    d = informe.preparar(PRECIOS, None, None, es)["noticias y hechos oficiales"]
    assert texto in list(d.values())[1]


def test_fuentes_con_cnmv():
    assert any("CNMV" in x for x in informe.fuentes(PRECIOS, None, None, {**NOTICIAS, "sec": "no_cubre", "cnmv": CNMV}))
    caida = {**NOTICIAS, "sec": "no_cubre", "cnmv": {**CNMV, "estado": "error"}}
    assert any("la CNMV no ha respondido" in x for x in informe.fuentes(PRECIOS, None, None, caida))


def test_noticias_sin_sec_o_sin_nada():
    es = {**NOTICIAS, "sec": "no_cubre", "oficiales": [], "directivos": [], "prensa": [], "prensa_error": True}
    d = informe.preparar(PRECIOS, None, None, es)["noticias y hechos oficiales"]
    assert all(v.startswith("Sin dato") for v in d.values())
    assert informe.preparar(PRECIOS, None)["noticias y hechos oficiales"].startswith("Sin dato")


def test_fuentes_segun_haya_o_no_sec():
    con = informe.fuentes(PRECIOS, None, None, NOTICIAS)
    assert "Noticias: Yahoo" in con and any("SEC" in x for x in con)
    sin = informe.fuentes(PRECIOS, None, None, {**NOTICIAS, "sec": "no_cubre"})
    assert any("Sin documentos oficiales" in x for x in sin)


def test_ejecutar_guarda_las_noticias(monkeypatch, aislado):
    monkeypatch.setattr(noticias, "ficha", lambda s: NOTICIAS)
    t = informe.Trabajo("ABC")
    informe.ejecutar(t, ia=lambda datos, t: texto_valido())
    [g] = informes_guardados.listar("ABC")
    assert g["noticias"]["prensa"][0]["titulo"] == "Abc sube mucho"


def _empresa(nombre, per, om, cap=2e9):
    info = {"quoteType": "EQUITY", "longName": nombre, "currency": "USD", "marketCap": cap, "trailingPE": per,
            "operatingMargins": om, "profitMargins": 0.1, "revenueGrowth": 0.05, "debtToEquity": 80.0,
            "returnOnEquity": 0.2}
    return {"info": info, "cierres": [10.0 + i * 0.1 for i in range(300)]}


@pytest.fixture
def comp(monkeypatch, tmp_path):
    monkeypatch.setattr(competidores, "RUTA", tmp_path / "c.db")
    g = {"ABC": _empresa("Abc", 30.0, 0.4), "UNO": _empresa("Uno", 10.0, 0.1), "DOS": _empresa("Dos", 20.0, 0.2)}
    return FICHA_COMPETIDORES("ABC", g.__getitem__, lambda s, i: ["UNO", "DOS"])


def test_los_competidores_llegan_a_la_ia_con_mediana_y_posicion(comp):
    d = informe.preparar(PRECIOS, None, None, None, comp)["competidores"]
    assert "propuesta por Yahoo" in d["origen de la lista"] and d["empresas comparables con datos"] == "2"
    assert d["mediana del grupo (sin contar la propia empresa)"]["PER"] == "15,0"
    assert d["la propia empresa frente a la mediana"]["PER"] == "por encima de la mediana"
    assert d["otras empresas"]["Uno (UNO)"]["PER"] == "10,0"
    assert d["la propia empresa"]["margen operativo"] == "40,0 %"


def test_cifras_de_competidores_son_validas_y_las_inventadas_no(comp):
    datos = informe.preparar(PRECIOS, None, None, None, comp)
    assert cifras.dudosas("Su PER de 30,0 supera la mediana de 15,0 y el de Uno, 10,0.", datos) == []
    assert cifras.dudosas("Su PER de 77,7 es el más alto.", datos) == ["77,7"]


def test_competidores_sin_datos_o_con_pocas_empresas(comp):
    assert informe.preparar(PRECIOS, None)["competidores"].startswith("Sin dato")
    solo = dict(comp, competidores=comp["competidores"][:1], comparables=1)
    d = informe.preparar(PRECIOS, None, None, None, solo)["competidores"]
    assert "hacen falta al menos 2" in d["mediana del grupo"]


def test_empresa_que_falla_dice_sin_dato_con_su_motivo(comp):
    mala = dict(comp, competidores=[{"simbolo": "MALO", "nombre": None, "error": "Yahoo no tiene datos de este código."}],
                comparables=0)
    d = informe.preparar(PRECIOS, None, None, None, mala)["competidores"]
    assert d["otras empresas"]["MALO (MALO)"].startswith("Sin dato: Yahoo no tiene datos")


def test_fuentes_con_y_sin_competidores(comp):
    con = informe.fuentes(PRECIOS, None, None, None, comp)
    assert any(x.startswith("Competidores: Yahoo") for x in con)
    assert "Sin datos de competidores" in informe.fuentes(PRECIOS, None)


def test_ejecutar_guarda_los_competidores(monkeypatch, aislado, comp):
    monkeypatch.setattr(competidores, "ficha", lambda s: comp)
    t = informe.Trabajo("ABC")
    informe.ejecutar(t, ia=lambda d, tr: texto_valido())
    assert informes_guardados.listar("ABC")[0]["competidores"]["comparables"] == 2


def test_interpretar_bien():
    assert informe.interpretar(json.dumps({"structured_output": texto_valido()}))["puntuacion"] == 60


@pytest.mark.parametrize("salida", ["no es json", "{}", json.dumps({"structured_output": {"puntuacion": 3}}),
                                    json.dumps({"result": "solo texto"})])
def test_interpretar_sin_structured_output(salida):
    with pytest.raises(informe.FalloInforme):
        informe.interpretar(salida)


def test_escenarios_que_no_suman_100():
    t = texto_valido()
    t["escenarios"][1]["base"] = caso(70)
    with pytest.raises(informe.FalloInforme, match="100"):
        informe.interpretar(json.dumps({"structured_output": t}))


@pytest.mark.parametrize("resultado,error", [
    ("Failed to authenticate: OAuth session expired", informe.SinSesion),
    ("Claude AI usage limit reached", informe.SinCupoIA),
    ("otra cosa", informe.FalloInforme),
])
def test_errores_de_claude(resultado, error):
    with pytest.raises(error):
        informe.interpretar(json.dumps({"is_error": True, "result": resultado}))


def test_orden_sin_herramientas_ni_saltarse_permisos():
    o = informe.orden("claude")
    assert o[o.index("--tools") + 1] == ""
    assert not any("dangerously" in x or "bypass" in x for x in o)


def test_no_hereda_claves(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert "ANTHROPIC_API_KEY" not in informe._entorno()


@pytest.fixture
def aislado(monkeypatch, tmp_path):
    monkeypatch.setattr(informes_guardados, "RUTA", tmp_path / "i.db")
    monkeypatch.setattr(precios, "ficha", lambda s: PRECIOS)

    def sin_fundamentales(s):
        raise precios.FalloFuente

    monkeypatch.setattr(fundamentales, "ficha", sin_fundamentales)
    monkeypatch.setattr(analistas, "ficha", sin_fundamentales)
    monkeypatch.setattr(noticias, "ficha", sin_fundamentales)
    monkeypatch.setattr(competidores, "ficha", sin_fundamentales)


def test_ejecutar_guarda_el_informe(aislado):
    t = informe.Trabajo("ABC")
    informe.ejecutar(t, ia=lambda datos, t: texto_valido())
    assert t.fase == "listo"
    [g] = informes_guardados.listar("ABC")
    assert g["id"] == t.informe and g["precio"] == 1309.0 and g["cifras_dudosas"] == []


def test_ejecutar_cancelado_no_guarda(aislado):
    def ia(datos, t):
        raise informe.Cancelado

    t = informe.Trabajo("ABC")
    informe.ejecutar(t, ia=ia)
    assert t.fase == "cancelado" and informes_guardados.listar("ABC") == []


def test_ejecutar_sin_sesion(aislado):
    def ia(datos, t):
        raise informe.SinSesion("entra")

    t = informe.Trabajo("ABC")
    informe.ejecutar(t, ia=ia)
    assert (t.fase, t.motivo, t.mensaje) == ("error", "sesion", "entra")


cliente = TestClient(app, base_url="http://127.0.0.1")


def test_api_exige_la_cabecera_de_la_app(monkeypatch):
    monkeypatch.setattr(informe, "lanzar", lambda s: pytest.fail("no debía lanzarse"))
    assert cliente.post("/api/informes/AAPL").status_code == 403


def test_api_valida_el_codigo(monkeypatch):
    monkeypatch.setattr(informe, "lanzar", lambda s: pytest.fail("no debía lanzarse"))
    assert cliente.post("/api/informes/a;b", headers={"X-Radar": "1"}).status_code == 422


def test_api_un_informe_cada_vez(monkeypatch):
    def ocupado(s):
        raise informe.Ocupado("MSFT")

    monkeypatch.setattr(informe, "lanzar", ocupado)
    r = cliente.post("/api/informes/AAPL", headers={"X-Radar": "1"})
    assert r.status_code == 409 and "MSFT" in r.json()["detail"]
