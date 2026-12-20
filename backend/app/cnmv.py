"""Avisos oficiales de la CNMV (canales RSS públicos) y su histórico, guardado en tu equipo.

Los canales solo enseñan lo publicado desde el cierre anterior, para todo el mercado. Aquí se reconoce la
empresa por su nombre y se guardan SOLO los avisos de las acciones que el usuario consulta, para ir
acumulando historia. Nada de lo anterior a la primera consulta se puede recuperar por esta vía.
"""
import html
import json
import re
import sqlite3
import time
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from contextlib import closing
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import yfinance as yf

RUTA = Path(__file__).resolve().parents[2] / "datos" / "cnmv.db"
BASE = "https://www.cnmv.es/portal/"
CANALES = {
    "Información privilegiada": BASE + "informacion-privilegiada/RSS.asmx/GetNoticiasCNMV",
    "Otra información relevante": BASE + "Otra-Informacion-Relevante/RSS.asmx/GetNoticiasCNMV",
}
FUENTE = "CNMV, el regulador de la bolsa española (canales RSS públicos)"
MADRID = ZoneInfo("Europe/Madrid")
MAX_AVISOS = 12
MAX_BYTES = 2_000_000
VIGENCIA = 300  # segundos que se reutiliza lo descargado (el canal se refresca cada 15 minutos)


class FalloCNMV(Exception):
    pass


# --- Reconocer la empresa por su nombre ---

# Formas legales y palabras de relleno que no distinguen una empresa de otra.
RELLENO = {"sa", "sau", "nv", "se", "sl", "slu", "plc", "sociedad", "anonima", "de", "del", "la", "el", "los", "las",
           "y", "e", "grupo", "corporacion", "holding", "holdings", "cia", "compania"}


def nucleo(nombre: str) -> frozenset[str]:
    """Las palabras que de verdad identifican a la empresa: sin tildes, sin S.A., sin paréntesis."""
    texto = unicodedata.normalize("NFKD", html.unescape(nombre)).encode("ascii", "ignore").decode().lower()
    texto = re.sub(r"\([^)]*\)", " ", texto)
    palabras = [p for p in re.findall(r"[a-z0-9]+", texto) if len(p) > 1 and p not in RELLENO]
    return frozenset(p[:-1] if len(p) > 4 and p.endswith("s") else p for p in palabras)  # energías = energía


def coincide(empresa: str, nombres: list[str]) -> bool:
    """Solo si el nombre es el mismo. Si hay duda, no: mejor no enseñar nada que el aviso de otra empresa."""
    n = nucleo(empresa)
    return bool(n) and any(n == nucleo(x) for x in nombres)


# --- Leer los canales ---

def _texto(x: str | None, limite: int) -> str | None:
    if not x:
        return None
    x = " ".join(html.unescape(x).split())
    if not x:
        return None
    return x if len(x) <= limite else x[: limite - 1].rstrip() + "…"


def _enlace(x: str | None) -> str | None:
    x = (x or "").strip()
    return x if x.startswith("https://www.cnmv.es/") else None  # solo enlaces oficiales


def _partir(descripcion: str) -> tuple[str | None, str | None]:
    """'<p><b>18:00 17/12/2026</b> Tema<BR/><BR/>Resumen</p>' -> (Tema, Resumen)."""
    sin_hora = re.sub(r"<b>.*?</b>", " ", descripcion, flags=re.S | re.I)
    trozos = [re.sub(r"<[^>]+>", " ", t) for t in re.split(r"<br\s*/?>", sin_hora, flags=re.I)]
    trozos = [t for t in (_texto(t, 400) for t in trozos) if t]
    tema = trozos[0].rstrip(" -") if trozos else None
    return _texto(tema, 120), _texto(" ".join(trozos[1:]), 400)


def leer_canal(xml: bytes, tipo: str) -> list[dict]:
    """Los avisos de un canal. Contenido externo: nada de entidades y solo se guardan texto y enlaces limpios."""
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise FalloCNMV("el canal trae entidades XML")
    try:
        raiz = ET.fromstring(xml)
    except ET.ParseError as e:
        raise FalloCNMV(str(e)) from e
    salida = []
    for it in raiz.iter("item"):
        empresa = _texto(it.findtext("Title") or it.findtext("title"), 150)
        try:
            publicado = parsedate_to_datetime(it.findtext("pubDate") or "").astimezone(MADRID).isoformat()
        except (TypeError, ValueError):
            continue
        if not empresa:
            continue
        url = _enlace(it.findtext("link"))
        tema, resumen = _partir(it.findtext("description") or "")
        salida.append({"id": url or f"{empresa}|{publicado}|{tema}", "empresa": empresa, "tipo": tipo,
                       "publicado": publicado, "tema": tema, "resumen": resumen, "url": url})
    return salida


def _bytes(url: str) -> bytes:
    peticion = urllib.request.Request(url, headers={"User-Agent": "RadarDeAcciones (uso personal)"})
    try:
        with urllib.request.urlopen(peticion, timeout=20) as r:
            return r.read(MAX_BYTES)
    except OSError as e:
        raise FalloCNMV(str(e)) from e


_memoria: dict = {"cuando": 0.0, "datos": None}


def descargar_canales(leer=_bytes) -> tuple[list[dict], int]:
    """(avisos de los dos canales, cuántos canales han fallado). Se reutiliza 5 minutos para no insistir."""
    if _memoria["datos"] is not None and time.monotonic() - _memoria["cuando"] < VIGENCIA:
        return _memoria["datos"]
    avisos, fallos = [], 0
    for tipo, url in CANALES.items():
        try:
            avisos += leer_canal(leer(url), tipo)
        except FalloCNMV:
            fallos += 1
    if fallos == len(CANALES):
        raise FalloCNMV("ningún canal ha respondido")
    _memoria.update(cuando=time.monotonic(), datos=(avisos, fallos))
    return avisos, fallos


def nombres_yahoo(simbolo: str) -> list[str]:
    try:
        info = yf.Ticker(simbolo).info
    except Exception as e:
        raise FalloCNMV(str(e)) from e
    nombres = [n for n in (info.get("longName"), info.get("shortName")) if isinstance(n, str) and n.strip()]
    if not nombres:
        raise FalloCNMV("Yahoo no da el nombre de la empresa")
    return nombres


# --- Guardar en tu equipo ---

def _abrir() -> sqlite3.Connection:
    RUTA.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(RUTA)
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS avisos (
        id TEXT NOT NULL, simbolo TEXT NOT NULL, empresa TEXT, tipo TEXT, publicado TEXT NOT NULL,
        tema TEXT, resumen TEXT, url TEXT, PRIMARY KEY (id, simbolo))""")
    c.execute("CREATE TABLE IF NOT EXISTS seguimiento (simbolo TEXT PRIMARY KEY, nombres TEXT NOT NULL, desde TEXT)")
    return c


def ficha(simbolo: str, bajar=descargar_canales, nombres_de=nombres_yahoo) -> dict:
    ahora = datetime.now(MADRID)
    with closing(_abrir()) as c, c:
        fila = c.execute("SELECT nombres, desde FROM seguimiento WHERE simbolo = ?", (simbolo,)).fetchone()
        if fila is None:
            try:
                nombres = nombres_de(simbolo)
            except FalloCNMV:
                return _respuesta(c, simbolo, "sin_nombre", None, ahora)
            c.execute("INSERT INTO seguimiento (simbolo, nombres) VALUES (?, ?)", (simbolo, json.dumps(nombres)))
            desde = None
        else:
            nombres, desde = json.loads(fila["nombres"]), fila["desde"]

        estado = "ok"
        try:
            avisos, fallos = bajar()
        except FalloCNMV:
            return _respuesta(c, simbolo, "error", desde, ahora)
        if fallos:
            estado = "parcial"
        for a in avisos:
            if coincide(a["empresa"], nombres):
                c.execute("INSERT OR IGNORE INTO avisos VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          (a["id"], simbolo, a["empresa"], a["tipo"], a["publicado"], a["tema"], a["resumen"], a["url"]))
        if desde is None:  # el histórico empieza el día de la primera consulta que funcionó
            desde = ahora.date().isoformat()
            c.execute("UPDATE seguimiento SET desde = ? WHERE simbolo = ?", (desde, simbolo))
        return _respuesta(c, simbolo, estado, desde, ahora)


def _respuesta(c: sqlite3.Connection, simbolo: str, estado: str, desde: str | None, ahora: datetime) -> dict:
    filas = c.execute("SELECT * FROM avisos WHERE simbolo = ? ORDER BY publicado DESC LIMIT ?",
                      (simbolo, MAX_AVISOS)).fetchall()
    return {
        "estado": estado,
        "avisos": [{"fecha": f["publicado"], "tipo": f["tipo"], "tema": f["tema"], "resumen": f["resumen"],
                    "url": f["url"]} for f in filas],
        "desde": desde,
        "fuente": FUENTE,
        "consultado": ahora.isoformat(),
    }
