"""Noticias de prensa (Yahoo Finance) y documentos oficiales (SEC) de una acción. No guarda nada en disco."""
import html
from datetime import datetime
from zoneinfo import ZoneInfo

import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from app import cnmv, cnmv_directivos, sec
from app.precios import FalloFuente, SinCupo

MAX_NOTICIAS = 10
FUENTE_PRENSA = "Yahoo Finance (yfinance), que reúne titulares de distintos medios"
FUENTE_OFICIAL = "SEC EDGAR, la base de datos oficial de la bolsa de EE. UU."


def descargar(simbolo: str) -> list[dict]:
    try:
        return yf.Ticker(simbolo).news or []
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e


def _texto(x, limite: int) -> str | None:
    if not isinstance(x, str):
        return None
    x = " ".join(html.unescape(x).split())
    if not x:
        return None
    return x if len(x) <= limite else x[: limite - 1].rstrip() + "…"


def _enlace(contenido: dict) -> str | None:
    for clave in ("canonicalUrl", "clickThroughUrl"):
        url = (contenido.get(clave) or {}).get("url")
        if isinstance(url, str) and url.startswith("https://"):  # nada de javascript: ni otros esquemas
            return url
    return None


def normalizar(crudo: dict) -> dict | None:
    c = crudo.get("content") if isinstance(crudo.get("content"), dict) else crudo
    titulo = _texto(c.get("title"), 200)
    fecha = c.get("pubDate") or c.get("displayTime")
    if not titulo or not isinstance(fecha, str):
        return None
    try:
        datetime.fromisoformat(fecha.replace("Z", "+00:00"))
    except ValueError:
        return None
    return {"titulo": titulo, "resumen": _texto(c.get("summary"), 300), "fecha": fecha,
            "medio": _texto((c.get("provider") or {}).get("displayName"), 60), "url": _enlace(c)}


def ficha(simbolo: str, bajar=descargar, oficial=sec.documentos, espana=cnmv.ficha,
          directivos_es=cnmv_directivos.ficha) -> dict:
    try:
        crudas = bajar(simbolo)
        vistas: set[str] = set()
        prensa = []
        for n in sorted(filter(None, map(normalizar, crudas)), key=lambda n: n["fecha"], reverse=True):
            if n["titulo"].casefold() not in vistas:  # Yahoo a veces repite el mismo titular
                vistas.add(n["titulo"].casefold())
                prensa.append(n)
        prensa = prensa[:MAX_NOTICIAS]
        prensa_error = False
    except (SinCupo, FalloFuente):
        prensa, prensa_error = [], True

    docs, estado = None, "ok"
    try:
        docs = oficial(simbolo)
        if docs is None:
            estado = "no_cubre"
    except sec.SinCorreo:
        estado = "sin_correo"
    except (sec.FalloSEC, KeyError):
        estado = "error"
    aviso_espana = None
    directivos_cnmv = None
    if simbolo.endswith(".MC"):  # bolsa de Madrid: la fuente oficial es la CNMV, no la SEC
        try:
            aviso_espana = espana(simbolo)
        except Exception:  # la parte oficial ayuda, pero no debe romper la pantalla
            aviso_espana = {"estado": "error", "avisos": [], "desde": None, "fuente": cnmv.FUENTE,
                            "consultado": datetime.now(ZoneInfo("Europe/Madrid")).isoformat()}
        try:
            directivos_cnmv = directivos_es(simbolo)
        except Exception:
            directivos_cnmv = {"estado": "error", "registros": [], "fuente": cnmv_directivos.FUENTE,
                               "consultado": datetime.now(ZoneInfo("Europe/Madrid")).isoformat()}
    return {
        "simbolo": simbolo,
        "cnmv": aviso_espana,
        "directivos_cnmv": directivos_cnmv,
        "prensa": prensa,
        "prensa_error": prensa_error,
        "oficiales": docs["oficiales"] if docs else [],
        "directivos": docs["directivos"] if docs else [],
        "sec": estado,
        "fuente_prensa": FUENTE_PRENSA,
        "fuente_oficial": FUENTE_OFICIAL,
        "consultado": datetime.now(ZoneInfo("Europe/Madrid")).isoformat(),
    }
