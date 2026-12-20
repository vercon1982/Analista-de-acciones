"""Configuración inicial: el correo de la SEC, la comprobación de Claude y de Yahoo, y el aviso de uso.

Todo se queda en este equipo: el correo en `.env` y el aviso aceptado en `datos/ajustes.json`.
Nada de esto se manda a ningún sitio salvo el correo, que va a la SEC como identificación.
"""
import json
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app import precios, sec

RUTA = Path(__file__).resolve().parents[2] / "datos" / "ajustes.json"
MADRID = ZoneInfo("Europe/Madrid")

# Sin espacios, comillas ni saltos de línea: el correo acaba en un archivo de texto y en una cabecera web.
PATRON_CORREO = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
LIMITE_CLAUDE = 20  # segundos


class CorreoNoValido(ValueError):
    pass


def enmascarar(correo: str) -> str:
    """ana.lopez@gmail.com -> a***@gmail.com. Así la pantalla no deja el correo a la vista de quien mire."""
    local, _, dominio = correo.partition("@")
    return f"{local[:1]}***@{dominio}" if dominio else "***"


def validar_correo(correo: str) -> str:
    limpio = (correo or "").strip()
    if len(limpio) > 120 or not PATRON_CORREO.fullmatch(limpio):
        raise CorreoNoValido("Escribe un correo con este aspecto: nombre@dominio.com, sin espacios.")
    return limpio


def guardar_correo(correo: str) -> str:
    """Guarda SEC_CORREO en el archivo .env conservando el resto de líneas. Devuelve el correo ya validado."""
    limpio = validar_correo(correo)
    lineas: list[str] = []
    if sec.ENV.is_file():
        lineas = sec.ENV.read_text(encoding="utf-8-sig").splitlines()
    nueva = f"SEC_CORREO={limpio}"
    puesta = False
    for i, linea in enumerate(lineas):
        if linea.partition("=")[0].strip() == "SEC_CORREO":
            lineas[i] = nueva
            puesta = True
    if not puesta:
        if not lineas:
            lineas.append("# Correo con el que la app se identifica ante la SEC. Este archivo no entra en Git.")
        lineas.append(nueva)
    temporal = sec.ENV.with_name(sec.ENV.name + ".nuevo")
    temporal.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    temporal.replace(sec.ENV)
    # Si la variable ya estaba puesta en el sistema, mandaría sobre el archivo: se alinea para que el cambio valga ya.
    if "SEC_CORREO" in os.environ:
        os.environ["SEC_CORREO"] = limpio
    return limpio


# ---------------------------------------------------------------- aviso de uso

def _leer() -> dict:
    try:
        d = json.loads(RUTA.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def aceptar_aviso(ahora: datetime | None = None) -> str:
    cuando = (ahora or datetime.now(MADRID)).isoformat(timespec="seconds")
    datos = _leer()
    datos["aviso_aceptado"] = cuando
    RUTA.parent.mkdir(exist_ok=True)
    RUTA.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
    return cuando


# ---------------------------------------------------------------- lo que se ve en pantalla

def estado() -> dict:
    """Lo que se puede saber sin tocar internet: si hay correo, si Claude está instalado y si se aceptó el aviso."""
    quien = sec.correo()
    aceptado = _leer().get("aviso_aceptado")
    return {
        "correo": {"configurado": bool(quien), "enmascarado": enmascarar(quien) if quien else None},
        "claude": {"instalado": shutil.which("claude") is not None},
        "aviso": {"aceptado": bool(aceptado), "fecha": aceptado if isinstance(aceptado, str) else None},
    }


def _entorno_limpio() -> dict:
    # Igual que al escribir informes: sin claves de API ni variables heredadas de otra sesión de Claude.
    return {k: v for k, v in os.environ.items() if not k.upper().startswith(("ANTHROPIC_", "CLAUDE"))}


def comprobar_claude(ejecutar=subprocess.run) -> dict:
    """Mira si Claude Code está instalado y con la sesión iniciada. No gasta nada de tu límite.

    Solo se lee el sí o el no de `loggedIn`: lo demás que devuelve el comando (correo, organización) se descarta.
    """
    ejecutable = shutil.which("claude")
    if not ejecutable:
        return {"instalado": False, "sesion": None,
                "mensaje": "No encuentro Claude Code en este ordenador. Sin él la app funciona, pero no puede escribir informes."}
    try:
        r = ejecutar([ejecutable, "auth", "status"], capture_output=True, text=True, encoding="utf-8",
                     timeout=LIMITE_CLAUDE, env=_entorno_limpio(), stdin=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return {"instalado": True, "sesion": None, "mensaje": "Claude Code no ha respondido a tiempo. Inténtalo de nuevo."}
    except OSError:
        return {"instalado": True, "sesion": None, "mensaje": "No he podido ejecutar Claude Code."}
    try:
        sesion = json.loads(r.stdout or "").get("loggedIn")
    except (ValueError, AttributeError):
        sesion = None
    if sesion is True:
        return {"instalado": True, "sesion": True, "mensaje": "Claude Code está instalado y con la sesión iniciada."}
    if sesion is False:
        return {"instalado": True, "sesion": False,
                "mensaje": "Claude Code está instalado, pero no has iniciado sesión. Abre una terminal, escribe claude y sigue los pasos."}
    return {"instalado": True, "sesion": None,
            "mensaje": "Claude Code está instalado, pero no he podido saber si tienes la sesión iniciada."}


def comprobar_yahoo(descargar=precios.descargar) -> dict:
    """Una consulta de prueba a Yahoo Finance con el S&P 500, para saber si hay conexión."""
    try:
        df, _ = descargar("^GSPC")
    except precios.SinCupo:
        return {"ok": False, "mensaje": "Yahoo Finance ha limitado las consultas por un rato. Espera unos minutos."}
    except (precios.FalloFuente, precios.NoEncontrada):
        return {"ok": False, "mensaje": "No he podido consultar Yahoo Finance. Revisa tu conexión a internet."}
    return {"ok": True, "mensaje": f"Yahoo Finance responde. Último cierre disponible: {df.index[-1].date().strftime('%d/%m/%Y')}."}
