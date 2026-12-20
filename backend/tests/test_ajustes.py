import json
import subprocess
from types import SimpleNamespace

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import ajustes, precios, sec
from app.main import app

CLIENTE = TestClient(app, base_url="http://127.0.0.1")
APP = {"X-Radar": "1"}


@pytest.fixture(autouse=True)
def aislada(monkeypatch, tmp_path):
    """Ni el .env ni datos/ de verdad se tocan: todo va a una carpeta temporal."""
    monkeypatch.setattr(sec, "ENV", tmp_path / ".env")
    monkeypatch.setattr(ajustes, "RUTA", tmp_path / "datos" / "ajustes.json")
    monkeypatch.delenv("SEC_CORREO", raising=False)


# ---------------------------------------------------------------- correo

@pytest.mark.parametrize("correo", [
    "ana@gmail.com", "ana.lopez+radar@mi-dominio.es", "a_b-c@sub.dominio.co.uk", "  ana@gmail.com  ",
])
def test_correos_validos(correo):
    assert ajustes.validar_correo(correo) == correo.strip()


@pytest.mark.parametrize("correo", [
    "", "ana", "ana@", "@gmail.com", "ana@gmail", "ana @gmail.com", "ana@gmail.com\nOTRA=1",
    "ana@gmail.com#", 'ana"@gmail.com', "ana@gmail..com", "a" * 70 + "@gmail.com", "ana@" + "d" * 130 + ".com",
])
def test_correos_no_validos(correo):
    with pytest.raises(ajustes.CorreoNoValido):
        ajustes.validar_correo(correo)


def test_enmascarar_no_deja_ver_el_correo_entero():
    assert ajustes.enmascarar("ana.lopez@gmail.com") == "a***@gmail.com"
    assert ajustes.enmascarar("raro") == "***"


def test_guardar_correo_crea_el_archivo_con_su_comentario():
    ajustes.guardar_correo("ana@gmail.com")
    texto = sec.ENV.read_text(encoding="utf-8")
    assert texto.splitlines()[0].startswith("#")
    assert "SEC_CORREO=ana@gmail.com" in texto.splitlines()
    assert sec.correo() == "ana@gmail.com"


def test_guardar_correo_cambia_solo_su_linea():
    sec.ENV.write_text("# nota\nOTRA=1\nSEC_CORREO=viejo@gmail.com\nULTIMA=2\n", encoding="utf-8")
    ajustes.guardar_correo("nuevo@gmail.com")
    assert sec.ENV.read_text(encoding="utf-8").splitlines() == ["# nota", "OTRA=1", "SEC_CORREO=nuevo@gmail.com", "ULTIMA=2"]


def test_guardar_correo_anade_la_linea_si_faltaba():
    sec.ENV.write_text("OTRA=1\n", encoding="utf-8")
    ajustes.guardar_correo("ana@gmail.com")
    assert sec.ENV.read_text(encoding="utf-8").splitlines() == ["OTRA=1", "SEC_CORREO=ana@gmail.com"]


def test_guardar_correo_respeta_un_archivo_con_bom():
    sec.ENV.write_text("SEC_CORREO=viejo@gmail.com\n", encoding="utf-8-sig")
    ajustes.guardar_correo("nuevo@gmail.com")
    assert sec.correo() == "nuevo@gmail.com"


def test_un_correo_no_valido_no_toca_el_archivo():
    sec.ENV.write_text("SEC_CORREO=viejo@gmail.com\n", encoding="utf-8")
    with pytest.raises(ajustes.CorreoNoValido):
        ajustes.guardar_correo("esto no es un correo")
    assert sec.correo() == "viejo@gmail.com"


def test_si_la_variable_del_sistema_estaba_puesta_el_cambio_vale_ya(monkeypatch):
    monkeypatch.setenv("SEC_CORREO", "del-sistema@gmail.com")
    ajustes.guardar_correo("nuevo@gmail.com")
    assert sec.correo() == "nuevo@gmail.com"


# ---------------------------------------------------------------- estado y aviso

def test_estado_sin_nada_configurado(monkeypatch):
    monkeypatch.setattr(ajustes.shutil, "which", lambda _: None)
    e = ajustes.estado()
    assert e == {"correo": {"configurado": False, "enmascarado": None},
                 "claude": {"instalado": False},
                 "aviso": {"aceptado": False, "fecha": None}}


def test_estado_con_correo_no_lo_devuelve_entero(monkeypatch):
    ajustes.guardar_correo("ana.lopez@gmail.com")
    monkeypatch.setattr(ajustes.shutil, "which", lambda _: "C:/claude.exe")
    e = ajustes.estado()
    assert e["correo"] == {"configurado": True, "enmascarado": "a***@gmail.com"}
    assert e["claude"]["instalado"] is True
    assert "ana.lopez" not in json.dumps(e)


def test_aceptar_el_aviso_se_recuerda():
    cuando = ajustes.aceptar_aviso()
    e = ajustes.estado()
    assert e["aviso"] == {"aceptado": True, "fecha": cuando}


def test_un_archivo_de_ajustes_roto_no_rompe_nada():
    ajustes.RUTA.parent.mkdir(parents=True)
    ajustes.RUTA.write_text("{esto no es json", encoding="utf-8")
    assert ajustes.estado()["aviso"]["aceptado"] is False
    ajustes.aceptar_aviso()  # y se puede volver a aceptar encima
    assert ajustes.estado()["aviso"]["aceptado"] is True


# ---------------------------------------------------------------- comprobar Claude

def _salida(stdout: str):
    return lambda *a, **k: SimpleNamespace(stdout=stdout, returncode=0)


def test_claude_no_instalado(monkeypatch):
    monkeypatch.setattr(ajustes.shutil, "which", lambda _: None)
    r = ajustes.comprobar_claude(ejecutar=lambda *a, **k: pytest.fail("no debería ejecutarlo"))
    assert r["instalado"] is False and r["sesion"] is None


@pytest.mark.parametrize("salida,sesion", [
    ('{"loggedIn": true, "email": "alguien@gmail.com", "orgId": "x"}', True),
    ('{"loggedIn": false}', False),
    ("esto no es json", None),
    ("", None),
    ('{"otra": 1}', None),
    ("[1, 2]", None),
])
def test_claude_sesion(monkeypatch, salida, sesion):
    monkeypatch.setattr(ajustes.shutil, "which", lambda _: "C:/claude.exe")
    r = ajustes.comprobar_claude(ejecutar=_salida(salida))
    assert r["instalado"] is True and r["sesion"] is sesion


def test_claude_no_deja_pasar_el_correo_ni_la_organizacion(monkeypatch):
    monkeypatch.setattr(ajustes.shutil, "which", lambda _: "C:/claude.exe")
    r = ajustes.comprobar_claude(ejecutar=_salida('{"loggedIn": true, "email": "secreto@gmail.com", "orgId": "42"}'))
    assert "secreto" not in json.dumps(r) and "42" not in json.dumps(r)


def test_claude_se_ejecuta_sin_claves_de_api_y_con_tiempo_limite(monkeypatch):
    monkeypatch.setattr(ajustes.shutil, "which", lambda _: "C:/claude.exe")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secreta")
    visto = {}

    def falso(orden, **k):
        visto.update(orden=orden, **k)
        return SimpleNamespace(stdout='{"loggedIn": true}', returncode=0)

    ajustes.comprobar_claude(ejecutar=falso)
    assert visto["orden"] == ["C:/claude.exe", "auth", "status"]
    assert "ANTHROPIC_API_KEY" not in visto["env"]
    assert visto["timeout"] == ajustes.LIMITE_CLAUDE


@pytest.mark.parametrize("fallo", [subprocess.TimeoutExpired("claude", 20), OSError("no")])
def test_claude_que_falla_no_rompe(monkeypatch, fallo):
    monkeypatch.setattr(ajustes.shutil, "which", lambda _: "C:/claude.exe")

    def roto(*a, **k):
        raise fallo

    r = ajustes.comprobar_claude(ejecutar=roto)
    assert r["instalado"] is True and r["sesion"] is None


# ---------------------------------------------------------------- comprobar Yahoo

def test_yahoo_responde():
    df = pd.DataFrame({"Close": [1.0]}, index=pd.to_datetime(["2026-12-18"]))
    r = ajustes.comprobar_yahoo(descargar=lambda s: (df, {}))
    assert r["ok"] is True and "18/12/2026" in r["mensaje"]


@pytest.mark.parametrize("fallo", [precios.SinCupo(), precios.FalloFuente("x"), precios.NoEncontrada("x")])
def test_yahoo_que_falla(fallo):
    def roto(s):
        raise fallo

    assert ajustes.comprobar_yahoo(descargar=roto)["ok"] is False


# ---------------------------------------------------------------- rutas

def test_ruta_estado(monkeypatch):
    monkeypatch.setattr(ajustes.shutil, "which", lambda _: None)
    r = CLIENTE.get("/api/ajustes")
    assert r.status_code == 200 and r.json()["correo"]["configurado"] is False


def test_ruta_correo_guarda_y_devuelve_el_estado():
    r = CLIENTE.put("/api/ajustes/correo", json={"correo": "ana.lopez@gmail.com"}, headers=APP)
    assert r.status_code == 200
    assert r.json()["correo"] == {"configurado": True, "enmascarado": "a***@gmail.com"}
    assert sec.correo() == "ana.lopez@gmail.com"


def test_ruta_correo_no_valido_da_un_mensaje_claro():
    r = CLIENTE.put("/api/ajustes/correo", json={"correo": "nada"}, headers=APP)
    assert r.status_code == 422 and "nombre@dominio.com" in r.json()["detail"]
    assert not sec.ENV.exists()


@pytest.mark.parametrize("metodo,ruta,cuerpo", [
    ("put", "/api/ajustes/correo", {"correo": "ana@gmail.com"}),
    ("post", "/api/ajustes/aviso", None),
    ("post", "/api/ajustes/comprobar-claude", None),
    ("post", "/api/ajustes/comprobar-yahoo", None),
])
def test_las_rutas_que_cambian_algo_piden_la_cabecera_de_la_app(metodo, ruta, cuerpo):
    r = getattr(CLIENTE, metodo)(ruta, **({"json": cuerpo} if cuerpo else {}))
    assert r.status_code == 403
    assert not sec.ENV.exists() and not ajustes.RUTA.exists()


def test_ruta_aviso():
    r = CLIENTE.post("/api/ajustes/aviso", headers=APP)
    assert r.status_code == 200 and r.json()["aviso"]["aceptado"] is True


def test_ruta_comprobar_claude_y_yahoo(monkeypatch):
    monkeypatch.setattr(ajustes, "comprobar_claude", lambda: {"instalado": True, "sesion": True, "mensaje": "ok"})
    monkeypatch.setattr(ajustes, "comprobar_yahoo", lambda: {"ok": True, "mensaje": "ok"})
    assert CLIENTE.post("/api/ajustes/comprobar-claude", headers=APP).json()["sesion"] is True
    assert CLIENTE.post("/api/ajustes/comprobar-yahoo", headers=APP).json()["ok"] is True
