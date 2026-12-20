from pathlib import Path

import pytest

from app import cnmv, cnmv_directivos as cd

PAGINA = (Path(__file__).parent / "fixtures" / "cnmv_directivos_resultado.html").read_text(encoding="utf-8")
SIN_RESULTADOS = "<html><body><p>No se han encontrado resultados</p></body></html>"


@pytest.fixture(autouse=True)
def base_temporal(monkeypatch, tmp_path):
    monkeypatch.setattr(cnmv, "RUTA", tmp_path / "cnmv.db")


def test_leer_pagina_guardada():  # es una copia de la forma de la página real, con nombres y códigos inventados
    r = cd.leer_resultados(PAGINA)
    assert len(r) == 3
    primero = r[0]
    assert primero["fecha"] == "2026-12-03" and primero["empresa"] == "BANCO SANTANDER, S.A."
    assert primero["nif"] == "A39000013" and primero["declarante"] == "ANA PEREZ EJEMPLO"
    assert primero["relacion"] == "Persona con Responsabilidad de Dirección"
    assert primero["registro"] == "2026000001"
    assert primero["url"].startswith("https://www.cnmv.es/webservices/verdocumento/ver?e=")


def test_sin_resultados_es_lista_vacia():
    assert cd.leer_resultados(SIN_RESULTADOS) == []


@pytest.mark.parametrize("pagina", ["<html>Página rediseñada</html>", "", "<html>error 500</html>"])
def test_pagina_irreconocible_es_fallo_no_vacio(pagina):
    with pytest.raises(cnmv.FalloCNMV):
        cd.leer_resultados(pagina)


def test_registros_que_no_se_entienden_se_saltan():
    rota = PAGINA.replace("Declarante:", "Otro:", 1)  # el primero pierde el declarante
    assert len(cd.leer_resultados(rota)) == 2
    with pytest.raises(cnmv.FalloCNMV):  # y si ninguno se entiende, es que la página cambió
        cd.leer_resultados(PAGINA.replace("Declarante:", "Otro:"))


def test_enlace_que_no_es_de_la_cnmv_se_descarta():
    mala = PAGINA.replace("https://www.cnmv.es/webservices/verdocumento/ver", "https://malo.example/x")
    assert all(r["url"] is None for r in cd.leer_resultados(mala))


def test_buscar_solo_empresa_exacta_y_ordenada():
    mezcla = PAGINA.replace("BANCO SANTANDER, S.A.", "BANCO SANTANDER MEXICO, S.A.", 1)
    registros, otras = cd.buscar(["Banco Santander, S.A."], lambda n: mezcla)
    assert len(registros) == 2 and otras is True
    assert [r["fecha"] for r in registros] == sorted((r["fecha"] for r in registros), reverse=True)


def test_buscar_ninguna_coincide():
    registros, otras = cd.buscar(["Inditex"], lambda n: PAGINA)
    assert registros == [] and otras is True


def test_buscar_prueba_el_segundo_nombre_con_pausa_y_no_mas_de_dos():
    pedidos, pausas = [], []

    def pedir(n):
        pedidos.append(n)
        return SIN_RESULTADOS if len(pedidos) < 2 else PAGINA

    registros, _ = cd.buscar(["Largo, S.A.", "Corto", "Tercero"], pedir, pausas.append)
    assert pedidos == ["Largo, S.A.", "Corto"] and len(pausas) == 1 and registros == []
    pedidos.clear()
    registros, _ = cd.buscar(["Largo", "BANCO SANTANDER S.A."], pedir, lambda s: None)
    assert len(registros) == 3


def test_ficha_estados_y_cache():
    llamadas = []

    def pedir(n):
        llamadas.append(n)
        return PAGINA

    reloj = [1000.0]
    kw = dict(pedir=pedir, nombres_de=lambda s: ["Banco Santander, S.A."], esperar=lambda s: None, ahora=lambda: reloj[0])
    a = cd.ficha("SAN.MC", **kw)
    assert a["estado"] == "ok" and len(a["registros"]) == 3 and a["fuente"] == cd.FUENTE
    reloj[0] += 3600  # una hora después: de la caché, sin repetir la consulta
    assert cd.ficha("SAN.MC", **kw) == a and len(llamadas) == 1
    reloj[0] += 7 * 3600  # pasada la vigencia: consulta de nuevo
    cd.ficha("SAN.MC", **kw)
    assert len(llamadas) == 2


def test_ficha_vacio_y_sin_coincidencia():
    kw = dict(nombres_de=lambda s: ["Inditex"], esperar=lambda s: None)
    assert cd.ficha("A.MC", pedir=lambda n: SIN_RESULTADOS, **kw)["estado"] == "vacio"
    assert cd.ficha("B.MC", pedir=lambda n: PAGINA, **kw)["estado"] == "sin_coincidencia"


def test_ficha_errores_conservan_lo_guardado():
    t = [0.0]
    ok = dict(pedir=lambda n: PAGINA, nombres_de=lambda s: ["Banco Santander, S.A."], esperar=lambda s: None, ahora=lambda: t[0])
    cd.ficha("SAN.MC", **ok)

    def cae(n):
        raise cnmv.FalloCNMV("x")

    t[0] = 10 * 3600
    f = cd.ficha("SAN.MC", **{**ok, "pedir": cae})
    assert f["estado"] == "error" and len(f["registros"]) == 3 and f["consultado"].startswith("1970")
    nuevo = cd.ficha("OTRA.MC", **{**ok, "pedir": cae})
    assert nuevo["estado"] == "error" and nuevo["registros"] == []
    def sin_nombre(s):
        raise cnmv.FalloCNMV("x")
    assert cd.ficha("ZZ.MC", **{**ok, "nombres_de": sin_nombre})["estado"] == "sin_nombre"
    assert cd.ficha("ZZ.MC", **{**ok, "nombres_de": sin_nombre})["registros"] == []


def test_campos_ocultos():
    assert cd._campos_ocultos('<input name="__VIEWSTATE" id="x" value="a&amp;b" />')["__VIEWSTATE"] == "a&b"
    with pytest.raises(cnmv.FalloCNMV):
        cd._campos_ocultos("<html></html>")
