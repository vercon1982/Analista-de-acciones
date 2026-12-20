"""Comprueba que las cifras que escribe la IA están en los datos que se le dieron."""
import json
import re

_NUMERO = re.compile(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?")

# Números que forman parte del vocabulario (periodos, plazos, escalas) y no son datos de la empresa.
VOCABULARIO = {0, 1, 2, 3, 4, 5, 6, 9, 12, 14, 20, 26, 30, 40, 50, 60, 70, 100, 200, 252}


def _leer(token: str) -> tuple[float, int]:
    """Valor y número de decimales de una cifra en formato español."""
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", token):
        token = token.replace(".", "")
    token = token.replace(",", ".")
    return float(token), len(token.partition(".")[2])


def _valores(texto: str) -> list[tuple[str, float, int]]:
    return [(m.group(), *_leer(m.group())) for m in _NUMERO.finditer(texto)]


def _textos(x) -> list[str]:
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [t for v in x.values() for t in _textos(v)]
    if isinstance(x, list):
        return [t for v in x for t in _textos(v)]
    return []


def dudosas(informe: dict, datos: dict) -> list[str]:
    permitidos = [v for _, v, _ in _valores(json.dumps(datos, ensure_ascii=False))]
    # La puntuación y las probabilidades son estimaciones de la IA: solo se revisa la prosa.
    malas: list[str] = []
    for texto in _textos(informe):
        for token, valor, decimales in _valores(texto):
            if valor in VOCABULARIO or token in malas:
                continue
            # Vale la cifra exacta o esa misma cifra recortada o redondeada a menos decimales (345,51 -> 345).
            margen = 10 ** -decimales + 1e-9
            if not any(abs(p - valor) <= margen for p in permitidos):
                malas.append(token)
    return malas
