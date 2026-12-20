"""Notificaciones de directivos y personas vinculadas de la CNMV (formulario web de consulta).

La CNMV no ofrece RSS ni descarga de estas operaciones: solo un formulario web. Se hace UNA consulta por empresa
(por su nombre oficial, que da Yahoo), se guarda el resultado unas horas y no se repite antes. Solo se enseñan los
registros cuya empresa coincide EXACTAMENTE por nombre con la de Yahoo. El listado no dice si fue compra o venta ni
el importe: eso está dentro del documento enlazado, que esta app no abre ni lee.

La página es antigua y frágil. Si cambia de forma, el lector lo detecta (ni "sin resultados" ni registros legibles)
y la pantalla dice "Sin dato" en vez de inventar.
"""
import html
import http.cookiejar
import json
import re
import sqlite3
import time
import urllib.parse
import urllib.request
from contextlib import closing
from datetime import datetime

from app import cnmv
from app.cnmv import FalloCNMV, MADRID

URL = "https://www.cnmv.es/portal/Consultas/Directivos-Consulta"  # dirección FINAL (la antigua redirige y pierde el POST)
FUENTE = "CNMV, el regulador de la bolsa española (consulta web de notificaciones de directivos)"
PREFIJO_DOC = "https://www.cnmv.es/webservices/verdocumento/ver"
CAMPO = "ctl00$ContentPrincipal$"
VIGENCIA = 6 * 3600  # segundos que se reutiliza una consulta
MAX_REGISTROS = 10  # una página de la CNMV, que ya viene de más reciente a más antigua
MAX_BYTES = 3_000_000
PAUSA = 1.0  # segundos entre dos consultas seguidas, por educación
MAX_CONSULTAS = 2  # nombre largo y, si no sale nada, el corto


# --- Leer la página de resultados ---

def _limpio(x: str | None, limite: int = 200) -> str | None:
    if not x:
        return None
    x = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", x)).split())
    return (x if len(x) <= limite else x[: limite - 1].rstrip() + "…") or None


def _fecha(x: str | None) -> str | None:
    try:
        return datetime.strptime((x or "").strip(), "%d/%m/%Y").date().isoformat()
    except ValueError:
        return None


def _despues(prefijo: str, texto: str | None) -> str | None:
    """'Declarante: ANA' -> 'ANA'. Sin el prefijo esperado, nada: la página habría cambiado."""
    if not texto:
        return None
    m = re.match(rf"\s*{prefijo}\s*:\s*(.+)$", texto, flags=re.I)
    return m.group(1).strip() if m else None


def leer_resultados(pagina: str) -> list[dict]:
    """Los registros de la página. [] si dice que no hay resultados; FalloCNMV si no se reconoce la página."""
    trozos = re.split(r'<li[^>]*id="[^"]*repListaPrincipal_ctl\d+_elementoPrimerNivel"[^>]*>', pagina)[1:]
    if not trozos:
        if "No se han encontrado resultados" in pagina:
            return []
        raise FalloCNMV("la página de la CNMV no tiene el formato esperado")
    salida = []
    for t in trozos:
        t = re.split(r'</ul>\s*</li>', t, maxsplit=1)[0]
        fecha = _fecha(_limpio((re.search(r'liFechaRegistro"[^>]*>(.*?)</li>', t, flags=re.S) or [None, None])[1]))
        empresa = _limpio((re.search(r'spanTituloCabecera"[^>]*>(.*?)</span>', t, flags=re.S) or [None, None])[1], 150)
        nif = (re.search(r'datosentidad\.aspx\?nif=([A-Za-z0-9-]{5,15})', t) or [None, None])[1]
        declarante = _despues("Declarante", _limpio((re.search(r'descripcionSubtituloCabecera"[^>]*>(.*?)</span>', t, flags=re.S) or [None, None])[1]))
        enlace = re.search(r'<a[^>]*id="[^"]*subtituloRegistroEnlace"[^>]*href="([^"]*)"[^>]*>(.*?)</a>', t, flags=re.S) \
            or re.search(r'<a[^>]*href="([^"]*)"[^>]*id="[^"]*subtituloRegistroEnlace"[^>]*>(.*?)</a>', t, flags=re.S)
        motivo = _despues("Motivo de la notificaci[oó]n", _limpio(enlace[2] if enlace else None, 120))
        url = html.unescape(enlace[1]).strip() if enlace else None
        url = url if url and url.startswith(PREFIJO_DOC) else None  # solo documentos oficiales
        registro = (re.search(r'N[uú]mero de registro\s*:\s*([0-9A-Za-z-]{4,20})', _limpio(t, 100000) or "") or [None, None])[1]
        if not (fecha and empresa and declarante and motivo):
            continue  # un registro que no se entiende entero no se enseña
        salida.append({"fecha": fecha, "empresa": empresa, "nif": nif, "declarante": declarante, "relacion": motivo,
                       "registro": registro, "url": url})
    if not salida:
        raise FalloCNMV("hay registros pero ninguno se puede leer")
    return salida


# --- Consultar el formulario ---

def _campos_ocultos(pagina: str) -> dict[str, str]:
    campos = {}
    for nombre in ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION"):
        m = re.search(rf'name="{nombre}"[^>]*value="([^"]*)"', pagina)
        if m:
            campos[nombre] = html.unescape(m.group(1))
    if "__VIEWSTATE" not in campos:
        raise FalloCNMV("el formulario de la CNMV no tiene el formato esperado")
    return campos


def consultar(nombre: str) -> str:
    """Rellena el formulario con la denominación y devuelve la página de resultados."""
    abridor = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    cab = {"User-Agent": "RadarDeAcciones (uso personal)"}
    try:
        with abridor.open(urllib.request.Request(URL, headers=cab), timeout=20) as r:
            campos = _campos_ocultos(r.read(MAX_BYTES).decode("utf-8", "replace"))
        campos.update({CAMPO + "txtNombre": nombre, CAMPO + "txtLEI": "", CAMPO + "txtDeclarante": "",
                       CAMPO + "txtFechaD": "", CAMPO + "txtFechaH": "", CAMPO + "btnBuscar": "Buscar"})
        peticion = urllib.request.Request(URL, data=urllib.parse.urlencode(campos).encode(), headers=cab)
        with abridor.open(peticion, timeout=20) as r:
            return r.read(MAX_BYTES).decode("utf-8", "replace")
    except OSError as e:
        raise FalloCNMV(str(e)) from e


def buscar(nombres: list[str], pedir=consultar, esperar=time.sleep) -> tuple[list[dict], bool]:
    """(registros de la empresa, si algún registro era de otra empresa y se ha descartado).

    Se prueba con el primer nombre y, si no sale nada, con el siguiente (máximo 2 consultas).
    """
    otras = False
    for i, nombre in enumerate(dict.fromkeys(nombres)):
        if i >= MAX_CONSULTAS:
            break
        if i:
            esperar(PAUSA)
        registros = leer_resultados(pedir(nombre))
        propios = [r for r in registros if cnmv.coincide(r["empresa"], nombres)]
        otras = otras or len(propios) < len(registros)
        if propios:
            propios.sort(key=lambda r: r["fecha"], reverse=True)
            return propios[:MAX_REGISTROS], otras
        if registros:  # la CNMV devolvió empresas, pero ninguna es esta: no probar más nombres
            return [], True
    return [], otras


# --- Caché en tu equipo (unas horas) ---

def _abrir() -> sqlite3.Connection:
    cnmv.RUTA.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(cnmv.RUTA)
    c.execute("CREATE TABLE IF NOT EXISTS directivos_cache (simbolo TEXT PRIMARY KEY, consultado REAL NOT NULL, datos TEXT NOT NULL)")
    return c


def ficha(simbolo: str, pedir=consultar, nombres_de=cnmv.nombres_yahoo, esperar=time.sleep, ahora=time.time) -> dict:
    """estado: ok | vacio | sin_coincidencia | sin_nombre | error. Con error se enseña lo guardado, si hay."""
    t = ahora()
    with closing(_abrir()) as c, c:
        fila = c.execute("SELECT consultado, datos FROM directivos_cache WHERE simbolo = ?", (simbolo,)).fetchone()
        previo = json.loads(fila[1]) if fila else None
        if fila and t - fila[0] < VIGENCIA:
            return previo
        try:
            nombres = nombres_de(simbolo)
        except FalloCNMV:
            return _falla("sin_nombre", previo, t)
        try:
            registros, descartados = buscar(nombres, pedir, esperar)
        except FalloCNMV:
            return _falla("error", previo, t)
        estado = "ok" if registros else ("sin_coincidencia" if descartados else "vacio")
        datos = {"estado": estado, "registros": registros, "fuente": FUENTE, "consultado": _iso(t)}
        c.execute("INSERT OR REPLACE INTO directivos_cache VALUES (?, ?, ?)", (simbolo, t, json.dumps(datos)))
        return datos


def _falla(estado: str, previo: dict | None, t: float) -> dict:
    """Sin respuesta: se enseña lo último guardado (con su fecha de consulta) y el aviso de fallo."""
    registros = previo["registros"] if previo else []
    return {"estado": estado, "registros": registros, "fuente": FUENTE,
            "consultado": previo["consultado"] if previo else _iso(t)}


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, MADRID).isoformat()

