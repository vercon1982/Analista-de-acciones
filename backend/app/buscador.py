"""Búsqueda de acciones por nombre: atajos del IBEX 35 y, detrás, el buscador de Yahoo. No guarda nada."""
import unicodedata

import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from app.precios import FalloFuente, SinCupo

# Sirve para enseñar primero la cotización de Madrid, y porque Yahoo no devuelve algunas por su nombre (ITX, ANE).
IBEX = {
    "ACS": "ACS", "ACX": "Acerinox", "AENA": "Aena", "AMS": "Amadeus", "ANA": "Acciona",
    "ANE": "Acciona Energía", "BBVA": "BBVA", "BKT": "Bankinter", "CABK": "CaixaBank", "CLNX": "Cellnex",
    "COL": "Colonial", "ELE": "Endesa", "ENG": "Enagás", "FDR": "Fluidra", "FER": "Ferrovial",
    "GRF": "Grifols", "IAG": "IAG", "IBE": "Iberdrola", "IDR": "Indra", "ITX": "Inditex",
    "LOG": "Logista", "MAP": "Mapfre", "MRL": "Merlin Properties", "MTS": "ArcelorMittal", "NTGY": "Naturgy",
    "PUIG": "Puig", "RED": "Redeia", "REP": "Repsol", "ROVI": "Rovi", "SAB": "Banco Sabadell",
    "SAN": "Banco Santander", "SCYR": "Sacyr", "SLR": "Solaria", "TEF": "Telefónica", "UNI": "Unicaja",
}

MAXIMO = 8


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes y sin espacios de más (Yahoo no encuentra nada si hay tildes)."""
    sin = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(sin.casefold().split())


def atajos(consulta: str) -> list[dict]:
    if len(consulta) < 3:
        return []
    salida = []
    for codigo, nombre in IBEX.items():
        palabras = normalizar(nombre).split()
        if any(" ".join(palabras[i:]).startswith(consulta) for i in range(len(palabras))):
            salida.append({"simbolo": f"{codigo}.MC", "nombre": nombre, "bolsa": "Madrid"})
    return salida


def preguntar(consulta: str) -> list[dict]:
    try:
        return yf.Search(consulta, max_results=15, news_count=0, lists_count=0,
                         timeout=10, raise_errors=True).quotes
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e


def buscar(texto: str, yahoo=preguntar) -> list[dict]:
    consulta = normalizar(texto)
    if not consulta:
        return []
    locales = atajos(consulta)
    try:
        crudos = yahoo(consulta)
    except (SinCupo, FalloFuente):
        if not locales:
            raise
        crudos = []
    remotos = [
        {"simbolo": x["symbol"], "nombre": x.get("longname") or x.get("shortname") or x["symbol"],
         "bolsa": "Madrid" if x.get("exchange") == "MCE" else x.get("exchDisp") or x.get("exchange")}
        for x in crudos if x.get("quoteType") == "EQUITY" and x.get("symbol")
    ]
    unicos: dict[str, dict] = {}
    for r in locales + remotos:
        unicos.setdefault(r["simbolo"], r)
    return list(unicos.values())[:MAXIMO]
