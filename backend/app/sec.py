"""Cifras anuales oficiales desde SEC EDGAR (API XBRL "companyfacts")."""
import json
import os
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from functools import lru_cache
from pathlib import Path

ENV = Path(__file__).resolve().parents[2] / ".env"

CONCEPTOS = {
    "ventas": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
               "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"],
    "beneficio": ["NetIncomeLoss"],
}


class SinCorreo(Exception):
    pass


class FalloSEC(Exception):
    pass


def correo() -> str | None:
    valor = os.environ.get("SEC_CORREO")
    if not valor and ENV.is_file():
        for linea in ENV.read_text(encoding="utf-8-sig").splitlines():
            clave, _, resto = linea.partition("=")
            if clave.strip() == "SEC_CORREO":
                valor = resto.strip().strip('"')
    return valor or None


def _bytes(url: str, limite: int = 100_000_000) -> bytes:
    quien = correo()
    if not quien:
        raise SinCorreo
    peticion = urllib.request.Request(url, headers={"User-Agent": f"RadarDeAcciones {quien}"})
    try:
        with urllib.request.urlopen(peticion, timeout=20) as r:
            return r.read(limite)
    except OSError as e:
        raise FalloSEC(str(e)) from e


def _pedir(url: str):
    try:
        return json.loads(_bytes(url))
    except ValueError as e:
        raise FalloSEC(str(e)) from e


@lru_cache(maxsize=1)
def _empresas() -> dict[str, int]:
    datos = _pedir("https://www.sec.gov/files/company_tickers.json")
    return {v["ticker"].upper(): int(v["cik_str"]) for v in datos.values()}


def extraer(hechos: dict) -> dict[str, dict]:
    """De la respuesta companyfacts saca, por concepto, {fin_del_ejercicio: dato}.

    Solo ejercicios completos de informes 10-K en dólares. Si un año aparece en varios
    informes, gana el presentado más tarde; entre etiquetas, la primera de la lista.
    """
    gaap = hechos.get("facts", {}).get("us-gaap", {})
    salida: dict[str, dict] = {}
    for concepto, etiquetas in CONCEPTOS.items():
        anos: dict[str, dict] = {}
        for etiqueta in etiquetas:
            propios: dict[str, dict] = {}
            for x in gaap.get(etiqueta, {}).get("units", {}).get("USD", []):
                if x.get("form") not in ("10-K", "10-K/A") or "start" not in x:
                    continue
                dias = (date.fromisoformat(x["end"]) - date.fromisoformat(x["start"])).days
                if not 340 <= dias <= 380:
                    continue
                previo = propios.get(x["end"])
                if previo is None or x["filed"] > previo["presentado"]:
                    propios[x["end"]] = {"valor": x["val"], "presentado": x["filed"]}
            for fin, dato in propios.items():
                anos.setdefault(fin, dato)
        salida[concepto] = anos
    return salida


def anuales(simbolo: str) -> dict[str, dict] | None:
    """Cifras anuales de la empresa, o None si no presenta cuentas en la SEC con ese código."""
    if "." in simbolo:  # bolsas de fuera de EE. UU.
        return None
    cik = _empresas().get(simbolo)
    if cik is None:
        return None
    datos = extraer(_pedir(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"))
    return datos if any(datos.values()) else None


# --- Documentos recientes: hechos relevantes y operaciones de directivos ---

FORMULARIOS = {"8-K": "Hecho relevante", "6-K": "Hecho relevante (empresa extranjera)", "10-K": "Cuentas anuales",
               "10-Q": "Cuentas trimestrales", "20-F": "Cuentas anuales (empresa extranjera)"}

# Apartados del formulario 8-K. El 9.01 son solo anexos y no se enseña.
APARTADOS_8K = {
    "1.01": "Acuerdo importante", "1.02": "Fin de un acuerdo importante", "1.03": "Quiebra o concurso",
    "2.01": "Compra o venta de activos", "2.02": "Resultados", "2.03": "Nueva deuda", "2.04": "La deuda se acelera",
    "2.05": "Costes de reestructuración", "2.06": "Deterioro de activos", "3.01": "Aviso de exclusión de bolsa",
    "3.02": "Venta de acciones sin registrar (puede diluir)", "3.03": "Cambio en los derechos de los accionistas",
    "4.01": "Cambio de auditor", "4.02": "Las cuentas anteriores ya no son fiables", "5.01": "Cambio de control",
    "5.02": "Salida o nombramiento de directivos", "5.03": "Cambio de estatutos", "5.07": "Votación de accionistas",
    "7.01": "Información a inversores", "8.01": "Otros hechos",
}

MAX_OFICIALES = 8
MAX_DIRECTIVOS = 6


def describir_8k(apartados: str) -> str | None:
    nombres = [APARTADOS_8K[a] for a in (x.strip() for x in apartados.split(",")) if a in APARTADOS_8K]
    return "; ".join(nombres) or None


def _numero(nodo, ruta: str) -> float | None:
    texto = nodo.findtext(ruta)
    try:
        return float(texto) if texto else None
    except ValueError:
        return None


def leer_formulario_4(xml: bytes) -> dict | None:
    """Quién operó, con qué cargo y qué hizo en bolsa. None si el documento no se entiende."""
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:  # contenido externo: nada de entidades
        return None
    try:
        raiz = ET.fromstring(xml)
    except ET.ParseError:
        return None
    persona = raiz.find("reportingOwner")
    if persona is None:
        return None
    rel = persona.find("reportingOwnerRelationship")
    cargo = None
    if rel is not None:
        cargo = (rel.findtext("officerTitle") or "").strip() or (
            "Consejero" if rel.findtext("isDirector") in ("1", "true") else
            "Accionista de más del 10 %" if rel.findtext("isTenPercentOwner") in ("1", "true") else None)
    grupos: dict[str, dict] = {}
    for op in raiz.iterfind("nonDerivativeTable/nonDerivativeTransaction"):
        codigo = (op.findtext("transactionCoding/transactionCode") or "").strip()
        tipo = "Compra" if codigo == "P" else "Venta" if codigo == "S" else "Otra (concesión, opciones o impuestos)"
        acciones = _numero(op, "transactionAmounts/transactionShares/value")
        precio = _numero(op, "transactionAmounts/transactionPricePerShare/value")
        if acciones is None:
            continue
        g = grupos.setdefault(tipo, {"tipo": tipo, "acciones": 0.0, "importe": 0.0, "con_precio": 0.0})
        g["acciones"] += acciones
        if precio:
            g["importe"] += acciones * precio
            g["con_precio"] += acciones
    operaciones = [{"tipo": g["tipo"], "acciones": g["acciones"],
                    "precio": g["importe"] / g["con_precio"] if g["con_precio"] else None}
                   for g in grupos.values()]
    derivados = [_numero(op, "underlyingSecurity/underlyingSecurityShares/value")
                 for op in raiz.iterfind("derivativeTable/derivativeTransaction")]
    if derivados:  # opciones, warrants...: no son compras ni ventas en bolsa
        operaciones.append({"tipo": "Opciones o derivados (no es compra ni venta en bolsa)",
                            "acciones": sum(x for x in derivados if x), "precio": None})
    nombre = (persona.findtext("reportingOwnerId/rptOwnerName") or "").strip()
    return {"nombre": nombre or None, "cargo": cargo, "operaciones": operaciones} if operaciones else None


def _enlace(cik: int, acceso: str, documento: str) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{acceso.replace('-', '')}/{documento}"


def _leer_xml(url: str) -> bytes:
    return _bytes(url, 1_000_000)  # un formulario 4 es pequeño; no se baja nada enorme por error


def documentos(simbolo: str, pedir=_pedir, leer=_leer_xml) -> dict | None:
    """Últimos documentos de la empresa en la SEC, o None si no cotiza en EE. UU. con ese código."""
    if "." in simbolo:
        return None
    cik = _empresas().get(simbolo)
    if cik is None:
        return None
    r = pedir(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")["filings"]["recent"]
    oficiales, directivos = [], []
    for i, formulario in enumerate(r["form"]):
        base = {"fecha": r["filingDate"][i], "formulario": formulario,
                "url": _enlace(cik, r["accessionNumber"][i], r["primaryDocument"][i])}
        if formulario in FORMULARIOS and len(oficiales) < MAX_OFICIALES:
            apartados = r["items"][i] if "items" in r and formulario in ("8-K", "6-K") else ""
            descripcion = r["primaryDocDescription"][i]
            oficiales.append({**base, "tipo": FORMULARIOS[formulario],
                              "asunto": describir_8k(apartados) or (descripcion if descripcion != formulario else None)})
        elif formulario == "4" and len(directivos) < MAX_DIRECTIVOS:
            # El documento "bonito" está en una carpeta xsl...; el XML de verdad, en la raíz.
            crudo = r["primaryDocument"][i].rsplit("/", 1)[-1]
            try:
                detalle = leer_formulario_4(leer(_enlace(cik, r["accessionNumber"][i], crudo)))
            except FalloSEC:
                detalle = None
            directivos.append({**base, "detalle": detalle})
    return {"oficiales": oficiales, "directivos": directivos}


def recientes(simbolo: str, desde: str, pedir=_pedir) -> list[dict] | None:
    """Todos los documentos presentados desde una fecha (AAAA-MM-DD), con sus apartados. None si la SEC no la conoce.

    Es la lista cruda que usa Chicharros para buscar catalizadores y trampas (ampliaciones, exclusión, auditoría...).
    """
    if "." in simbolo:
        return None
    cik = _empresas().get(simbolo)
    if cik is None:
        return None
    r = pedir(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")["filings"]["recent"]
    salida = []
    for i, formulario in enumerate(r["form"]):
        fecha = r["filingDate"][i]
        if fecha < desde:
            continue
        apartados = r["items"][i] if "items" in r else ""
        salida.append({"fecha": fecha, "formulario": formulario,
                       "apartados": [a.strip() for a in apartados.split(",") if a.strip()],
                       "descripcion": r["primaryDocDescription"][i] if "primaryDocDescription" in r else None,
                       "url": _enlace(cik, r["accessionNumber"][i], r["primaryDocument"][i])})
    return salida
