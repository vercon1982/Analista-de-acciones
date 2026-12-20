"""Qué empresas de tu lista de seguimiento han salido en el Radar o en Chicharros.

Solo lee lo que ya está guardado en tu equipo: no consulta nada a Yahoo, no cambia filtros ni notas y no
avisa fuera de la app. La lista de seguimiento solo sirve para marcar; no condiciona qué busca el Radar.
"""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app import chicharros, radar, seguimiento

MADRID = ZoneInfo("Europe/Madrid")
SESIONES = 5  # días hábiles hacia atrás, contando hoy; no se descuentan los festivos
FUENTE = "Tus búsquedas guardadas en este equipo"
LISTAS = {
    "radar_us": "Radar de EE. UU.",
    "radar_es": "Radar de España",
    "chicharros": "Chicharros",
}


def desde_dias_habiles(hoy: date, n: int = SESIONES) -> date:
    """Primer día de los últimos `n` días hábiles (lunes a viernes), contando hoy si lo es."""
    d, cuenta = hoy, 0
    while True:
        if d.weekday() < 5:
            cuenta += 1
            if cuenta == n:
                return d
        d -= timedelta(days=1)


def _abridores() -> dict:
    # se resuelven al llamar, para que las pruebas puedan cambiar las rutas de las bases
    return {
        "radar_us": lambda: radar._abrir("us"),
        "radar_es": lambda: radar._abrir("es"),
        "chicharros": chicharros._abrir,
    }


def _leer(abrir, desde: date) -> list:
    with closing(abrir()) as c:
        return c.execute("SELECT simbolo, nota, creado FROM senales WHERE substr(creado, 1, 10) >= ? ORDER BY id DESC",
                         (desde.isoformat(),)).fetchall()


def recientes(hoy: date | None = None, codigos: dict[str, str] | None = None, abridores: dict | None = None) -> dict:
    """Para cada fila de la lista, en qué búsquedas guardadas ha salido en los últimos días hábiles.

    Una entrada por lista (la más reciente). `nota` es la nota del Radar o, en Chicharros, el potencial.
    """
    hoy = hoy or datetime.now(MADRID).date()
    desde = desde_dias_habiles(hoy)
    mapa = seguimiento.codigos() if codigos is None else codigos
    avisos: dict[str, list[dict]] = {}
    if mapa:
        for lista, abrir in (abridores or _abridores()).items():
            vistas: set[str] = set()
            for f in _leer(abrir, desde):
                principal = mapa.get(f["simbolo"])
                if principal is None or principal in vistas:
                    continue
                vistas.add(principal)
                avisos.setdefault(principal, []).append({
                    "lista": lista, "nombre_lista": LISTAS[lista], "simbolo": f["simbolo"],
                    "fecha": f["creado"][:10], "nota": f["nota"], "tipo_nota": "potencial" if lista == "chicharros" else "nota"})
    for v in avisos.values():
        v.sort(key=lambda a: a["fecha"], reverse=True)
    return {"desde": desde.isoformat(), "hasta": hoy.isoformat(), "sesiones": SESIONES, "avisos": avisos, "fuente": FUENTE}
