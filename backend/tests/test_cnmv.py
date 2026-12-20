import pytest

from app import cnmv

CANAL = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><Channel><title>CNMV</title>
<item>
  <Title>INDRA SISTEMAS, S.A.</Title>
  <link><![CDATA[https://www.cnmv.es/Portal/Otra-Informacion-Relevante/Resultado-OIR.aspx?nreg=44135]]></link>
  <pubDate>Thu, 17 Dec 2026 19:27:44 GMT</pubDate>
  <description><![CDATA[<p><b>20:27  17/12/2026  </b> Programas de recompra de acciones<BR/><BR/>Operaciones realizadas en el marco del Programa</p>]]></description>
</item>
<item>
  <Title>LEGAL &amp;amp; GENERAL SICAV</Title>
  <link><![CDATA[https://malo.example/x]]></link>
  <pubDate>Wed, 16 Dec 2026 21:33:21 GMT</pubDate>
  <description><![CDATA[<p><b>22:33  16/12/2026  </b> Tema sin resumen -<BR/><BR/></p>]]></description>
</item>
<item><Title>SIN FECHA</Title><pubDate>ayer</pubDate></item>
<item><Title></Title><pubDate>Wed, 16 Dec 2026 21:33:21 GMT</pubDate></item>
</Channel></rss>""".encode()


@pytest.fixture(autouse=True)
def base_temporal(monkeypatch, tmp_path):
    monkeypatch.setattr(cnmv, "RUTA", tmp_path / "cnmv.db")
    monkeypatch.setitem(cnmv._memoria, "datos", None)


def aviso(empresa="INDRA SISTEMAS, S.A.", id_="u1", publicado="2026-12-17T20:27:44+01:00", tema="Tema", resumen="Resumen"):
    return {"id": id_, "empresa": empresa, "tipo": "Otra información relevante", "publicado": publicado,
            "tema": tema, "resumen": resumen, "url": "https://www.cnmv.es/" + id_}


def test_leer_canal_real():
    a, b = cnmv.leer_canal(CANAL, "Otra información relevante")  # los dos últimos no valen: sin fecha o sin empresa
    assert a["empresa"] == "INDRA SISTEMAS, S.A."
    assert a["publicado"] == "2026-12-17T20:27:44+01:00"  # de GMT a hora de Madrid
    assert (a["tema"], a["resumen"]) == ("Programas de recompra de acciones", "Operaciones realizadas en el marco del Programa")
    assert a["url"].startswith("https://www.cnmv.es/") and a["tipo"] == "Otra información relevante"
    assert b["empresa"] == "LEGAL & GENERAL SICAV"  # doble escape deshecho
    assert b["url"] is None and b["tema"] == "Tema sin resumen" and b["resumen"] is None
    assert b["id"].startswith("LEGAL & GENERAL SICAV|")  # sin enlace oficial, se identifica por sus datos


@pytest.mark.parametrize("xml", [b"no es xml", b'<!DOCTYPE x [<!ENTITY y "z">]><rss/>', b"<rss><!ENTITY a></rss>"])
def test_leer_canal_rechaza_lo_raro(xml):
    with pytest.raises(cnmv.FalloCNMV):
        cnmv.leer_canal(xml, "x")


def test_texto_largo_se_recorta():
    xml = CANAL.replace(b"Operaciones realizadas en el marco del Programa", b"x" * 900)
    assert len(cnmv.leer_canal(xml, "x")[0]["resumen"]) == 400


@pytest.mark.parametrize("cnmv_nombre,yahoo,esperado", [
    ("INDUSTRIA DE DISEÑO TEXTIL, S.A. (INDITEX)", "Industria de Diseño Textil, S.A.", True),
    ("INDRA SISTEMAS, S.A.", "Indra Sistemas, S.A.", True),
    ("CORPORACION ACCIONA ENERGIAS RENOVABLES, S.A.", "Acciona Energía Renovables, S.A.", True),
    ("OBRASCON HUARTE LAIN, S.A.", "Obrascón Huarte Laín, S.A.", True),
    ("FERROVIAL N.V.", "Ferrovial SE", True),
    ("ACCIONA, S.A.", "Acciona Energía Renovables, S.A.", False),  # otra empresa del mismo grupo
    ("BANCO SANTANDER, S.A.", "Banco Sabadell, S.A.", False),
    ("BANCO SANTANDER, S.A.", "Banco Santander México", False),  # parecido no basta
    ("S.A.", "S.A.", False),
    ("", "Indra", False),
])
def test_reconocer_empresa(cnmv_nombre, yahoo, esperado):
    assert cnmv.coincide(cnmv_nombre, [yahoo]) is esperado


def test_reconoce_por_cualquiera_de_los_nombres():
    assert cnmv.coincide("INDITEX", ["Industria de Diseño Textil, S.A.", "INDITEX"])


def test_ficha_guarda_solo_lo_de_la_empresa_y_acumula():
    nombres = lambda s: ["Indra Sistemas, S.A."]  # noqa: E731
    dia1 = [aviso(), aviso("TUBACEX, S.A.", "u2")]
    f = cnmv.ficha("IDR.MC", lambda: (dia1, 0), nombres)
    assert f["estado"] == "ok" and [a["tema"] for a in f["avisos"]] == ["Tema"]  # Tubacex no se guarda
    assert f["desde"] is not None and f["fuente"] == cnmv.FUENTE

    # Otro día: aviso nuevo; el canal ya no trae el de ayer, pero sigue guardado y no se duplica
    dia2 = [aviso(id_="u3", publicado="2026-12-18T10:00:00+01:00", tema="Nuevo")]
    f = cnmv.ficha("IDR.MC", lambda: (dia2 + dia1[:1], 0), nombres)
    assert [a["tema"] for a in f["avisos"]] == ["Nuevo", "Tema"]
    f = cnmv.ficha("IDR.MC", lambda: ([], 0), nombres)
    assert len(f["avisos"]) == 2


def test_el_nombre_de_yahoo_se_pide_una_sola_vez():
    pedidos = []

    def nombres(s):
        pedidos.append(s)
        return ["Indra Sistemas, S.A."]

    cnmv.ficha("IDR.MC", lambda: ([], 0), nombres)
    cnmv.ficha("IDR.MC", lambda: ([], 0), nombres)
    assert pedidos == ["IDR.MC"]


def test_sin_nombre_no_inventa_ni_fija_la_fecha_de_inicio():
    def sin_nombre(s):
        raise cnmv.FalloCNMV("x")

    f = cnmv.ficha("IDR.MC", lambda: ([aviso()], 0), sin_nombre)
    assert f["estado"] == "sin_nombre" and f["avisos"] == [] and f["desde"] is None
    f = cnmv.ficha("IDR.MC", lambda: ([aviso()], 0), lambda s: ["Indra Sistemas, S.A."])  # al reintentar, funciona
    assert f["estado"] == "ok" and len(f["avisos"]) == 1


def test_si_cae_el_canal_se_ven_los_guardados_y_no_se_fija_el_inicio():
    def cae():
        raise cnmv.FalloCNMV("x")

    nombres = lambda s: ["Indra Sistemas, S.A."]  # noqa: E731
    f = cnmv.ficha("IDR.MC", cae, nombres)
    assert f["estado"] == "error" and f["avisos"] == [] and f["desde"] is None  # no se guardó nada: no hay desde
    cnmv.ficha("IDR.MC", lambda: ([aviso()], 0), nombres)
    f = cnmv.ficha("IDR.MC", cae, nombres)
    assert f["estado"] == "error" and len(f["avisos"]) == 1 and f["desde"] is not None


def test_un_canal_caido_se_avisa_como_parcial():
    f = cnmv.ficha("IDR.MC", lambda: ([aviso()], 1), lambda s: ["Indra Sistemas, S.A."])
    assert f["estado"] == "parcial" and len(f["avisos"]) == 1


def test_descargar_junta_los_dos_canales_y_reutiliza(monkeypatch):
    llamadas = []

    def leer(url):
        llamadas.append(url)
        return CANAL

    a, fallos = cnmv.descargar_canales(leer)
    assert fallos == 0 and len(a) == 4 and len(llamadas) == 2  # 2 avisos válidos por canal
    cnmv.descargar_canales(leer)
    assert len(llamadas) == 2  # la segunda vez, de memoria


def test_descargar_un_canal_caido_y_los_dos_caidos():
    def uno_cae(url):
        if "privilegiada" in url:
            raise cnmv.FalloCNMV("x")
        return CANAL

    assert cnmv.descargar_canales(uno_cae)[1] == 1
    cnmv._memoria["datos"] = None

    def todos_caen(url):
        raise cnmv.FalloCNMV("x")

    with pytest.raises(cnmv.FalloCNMV):
        cnmv.descargar_canales(todos_caen)
