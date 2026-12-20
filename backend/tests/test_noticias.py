import pytest
from fastapi.testclient import TestClient

from app import noticias, sec
from app.main import app
from app.precios import FalloFuente, SinCupo

FORM4 = b"""<?xml version="1.0"?>
<ownershipDocument>
  <reportingOwner>
    <reportingOwnerId><rptOwnerName>Perez Ana</rptOwnerName></reportingOwnerId>
    <reportingOwnerRelationship><officerTitle>CFO</officerTitle></reportingOwnerRelationship>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
      <transactionAmounts><transactionShares><value>100</value></transactionShares>
        <transactionPricePerShare><value>10</value></transactionPricePerShare></transactionAmounts>
    </nonDerivativeTransaction>
    <nonDerivativeTransaction>
      <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
      <transactionAmounts><transactionShares><value>300</value></transactionShares>
        <transactionPricePerShare><value>14</value></transactionPricePerShare></transactionAmounts>
    </nonDerivativeTransaction>
    <nonDerivativeTransaction>
      <transactionCoding><transactionCode>F</transactionCode></transactionCoding>
      <transactionAmounts><transactionShares><value>50</value></transactionShares></transactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>"""

YAHOO = [
    {"id": "1", "content": {"title": " Titular   uno ", "summary": "Resumen", "pubDate": "2026-12-16T10:00:00Z",
                            "provider": {"displayName": "Medio A"}, "canonicalUrl": {"url": "https://a.example/1"}}},
    {"id": "2", "content": {"title": "Titular dos", "pubDate": "2026-12-17T10:00:00Z",
                            "clickThroughUrl": {"url": "javascript:alert(1)"}}},
    {"id": "3", "content": {"title": "", "pubDate": "2026-12-17T11:00:00Z"}},
    {"id": "4", "content": {"title": "Sin fecha"}},
]


def sin_sec(simbolo):
    return None


def test_normaliza_ordena_y_descarta_lo_malo():
    f = noticias.ficha("ABC", lambda s: YAHOO, sin_sec)
    assert [n["titulo"] for n in f["prensa"]] == ["Titular dos", "Titular uno"]  # recientes primero
    uno = f["prensa"][1]
    assert (uno["resumen"], uno["medio"], uno["url"]) == ("Resumen", "Medio A", "https://a.example/1")


def test_titulares_repetidos_se_quedan_en_uno():
    doble = YAHOO[:1] + [{"content": {**YAHOO[0]["content"], "title": "TITULAR UNO"}}]
    assert len(noticias.ficha("ABC", lambda s: doble, sin_sec)["prensa"]) == 1


def test_solo_enlaces_https():
    assert noticias.ficha("ABC", lambda s: YAHOO, sin_sec)["prensa"][0]["url"] is None


def test_entidades_html_se_decodifican():
    crudas = [{"content": {"title": "Hennion &amp; Walsh", "pubDate": "2026-12-17T10:00:00Z"}}]
    assert noticias.ficha("ABC", lambda s: crudas, sin_sec)["prensa"][0]["titulo"] == "Hennion & Walsh"


def test_texto_largo_se_recorta():
    larga = [{"content": {"title": "x" * 500, "pubDate": "2026-12-17T10:00:00Z"}}]
    assert len(noticias.ficha("ABC", lambda s: larga, sin_sec)["prensa"][0]["titulo"]) == 200


@pytest.mark.parametrize("error", [SinCupo, FalloFuente])
def test_si_falla_la_prensa_siguen_los_oficiales(error):
    def falla(s):
        raise error

    f = noticias.ficha("ABC", falla, lambda s: {"oficiales": [{"fecha": "2026-12-01"}], "directivos": []})
    assert f["prensa_error"] and f["prensa"] == [] and f["sec"] == "ok" and len(f["oficiales"]) == 1


@pytest.mark.parametrize("oficial,estado", [
    (sin_sec, "no_cubre"),
    (lambda s: (_ for _ in ()).throw(sec.SinCorreo()), "sin_correo"),
    (lambda s: (_ for _ in ()).throw(sec.FalloSEC("x")), "error"),
])
def test_estados_de_la_sec(oficial, estado):
    f = noticias.ficha("ABC", lambda s: [], oficial)
    assert f["sec"] == estado and f["oficiales"] == [] and not f["prensa_error"]


def test_madrid_usa_la_cnmv_y_el_resto_no():
    pedidos = []

    def espana(s):
        pedidos.append(s)
        return {"estado": "ok", "avisos": [], "desde": "2026-12-17", "fuente": "CNMV", "consultado": "x"}

    def dirs(s):
        pedidos.append("dir:" + s)
        return {"estado": "vacio", "registros": [], "fuente": "CNMV", "consultado": "x"}

    f = noticias.ficha("SAN.MC", lambda s: [], sin_sec, espana, dirs)
    assert f["cnmv"]["estado"] == "ok" and f["directivos_cnmv"]["estado"] == "vacio"
    assert noticias.ficha("AAPL", lambda s: [], sin_sec, espana, dirs)["cnmv"] is None
    assert noticias.ficha("MC.PA", lambda s: [], sin_sec, espana, dirs)["directivos_cnmv"] is None
    assert pedidos == ["SAN.MC", "dir:SAN.MC"]


def test_si_la_cnmv_revienta_la_pantalla_sigue():
    def rota(s):
        raise RuntimeError("x")

    f = noticias.ficha("SAN.MC", lambda s: YAHOO, sin_sec, rota, rota)
    assert f["cnmv"]["estado"] == "error" and f["cnmv"]["avisos"] == [] and len(f["prensa"]) == 2
    assert f["directivos_cnmv"]["estado"] == "error" and f["directivos_cnmv"]["registros"] == []


def test_describir_8k():
    assert sec.describir_8k("2.02,9.01") == "Resultados"
    assert sec.describir_8k("5.02, 8.01") == "Salida o nombramiento de directivos; Otros hechos"
    assert sec.describir_8k("9.01") is None and sec.describir_8k("") is None


def test_formulario_4_agrupa_y_pondera():
    d = sec.leer_formulario_4(FORM4)
    assert (d["nombre"], d["cargo"]) == ("Perez Ana", "CFO")
    venta = next(o for o in d["operaciones"] if o["tipo"] == "Venta")
    assert venta["acciones"] == 400 and venta["precio"] == pytest.approx(13.0)  # (100*10 + 300*14) / 400
    otra = next(o for o in d["operaciones"] if o["tipo"].startswith("Otra"))
    assert otra["acciones"] == 50 and otra["precio"] is None


def test_formulario_4_solo_con_opciones():
    xml = b"""<ownershipDocument><reportingOwner><reportingOwnerId><rptOwnerName>Lopez Eva</rptOwnerName></reportingOwnerId>
    <reportingOwnerRelationship><isDirector>1</isDirector></reportingOwnerRelationship></reportingOwner>
    <derivativeTable><derivativeTransaction><underlyingSecurity><underlyingSecurityShares><value>5000</value>
    </underlyingSecurityShares></underlyingSecurity></derivativeTransaction></derivativeTable></ownershipDocument>"""
    d = sec.leer_formulario_4(xml)
    assert d["cargo"] == "Consejero"
    assert d["operaciones"] == [{"tipo": "Opciones o derivados (no es compra ni venta en bolsa)", "acciones": 5000.0, "precio": None}]


@pytest.mark.parametrize("xml", [b"no es xml", b"<a/>", b'<!DOCTYPE x [<!ENTITY y "z">]><ownershipDocument/>',
                                 b"<ownershipDocument><reportingOwner/></ownershipDocument>"])
def test_formulario_4_que_no_se_entiende(xml):
    assert sec.leer_formulario_4(xml) is None


def test_documentos_separa_oficiales_y_directivos(monkeypatch):
    monkeypatch.setattr(sec, "_empresas", lambda: {"ABC": 123})
    envio = {"filings": {"recent": {
        "form": ["4", "8-K", "10-K", "SC 13G"], "filingDate": ["2026-12-10", "2026-12-01", "2026-11-01", "2026-10-01"],
        "accessionNumber": ["0001-26-1", "0001-26-2", "0001-26-3", "0001-26-4"],
        "primaryDocument": ["xslF345X05/f4.xml", "d.htm", "k.htm", "x.htm"],
        "primaryDocDescription": ["FORM 4", "8-K", "10-K", ""], "items": ["", "2.02,9.01", "", ""]}}}
    pedidos = []

    def leer(url):
        pedidos.append(url)
        return FORM4

    d = sec.documentos("ABC", lambda u: envio, leer)
    assert [(x["formulario"], x["asunto"]) for x in d["oficiales"]] == [("8-K", "Resultados"), ("10-K", None)]
    assert d["directivos"][0]["detalle"]["nombre"] == "Perez Ana"
    assert pedidos == ["https://www.sec.gov/Archives/edgar/data/123/000126" "1/f4.xml"]  # el XML crudo, sin la carpeta xsl
    assert d["oficiales"][0]["url"] == "https://www.sec.gov/Archives/edgar/data/123/000126" "2/d.htm"


def test_las_cuentas_completas_no_se_cortan(monkeypatch):
    """companyfacts de una gran empresa pesa varios MB: cortar la descarga rompía el contraste con la SEC."""
    import io
    import json

    grande = json.dumps({"relleno": "x" * 5_000_000, "facts": {}}).encode()
    monkeypatch.setattr(sec, "correo", lambda: "prueba@example.com")
    monkeypatch.setattr(sec.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(grande))
    assert "facts" in sec._pedir("https://data.sec.gov/x")


def test_documentos_no_cubre_otras_bolsas(monkeypatch):
    monkeypatch.setattr(sec, "_empresas", lambda: {"ABC": 123})
    assert sec.documentos("SAN.MC") is None and sec.documentos("ZZZ") is None


cliente = TestClient(app, base_url="http://127.0.0.1")


def test_api_valida_el_codigo():
    assert cliente.get("/api/noticias/a;b").status_code == 422
