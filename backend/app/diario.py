"""Búsqueda diaria automática: lanza el Radar y Chicharros sin abrir la app y deja constancia de lo que pasó.

Lo arranca una tarea de Windows (ver instalar_busqueda_diaria.ps1), con `python -m app.diario es|us|chicharros`. Hace exactamente la
misma búsqueda que el botón de la pantalla. No usa Claude. Solo consulta Yahoo y, en Chicharros, la SEC.
Si Yahoo falla no reintenta: lo anota y espera al día siguiente.
"""
import os
import sqlite3
import sys
import time
from contextlib import closing, contextmanager
from datetime import date, datetime
from pathlib import Path

import yfinance as yf
from yfinance.exceptions import YFRateLimitError

from app import chicharros, radar, seguimiento
from app.precios import FalloFuente, SinCupo

RUTA = Path(__file__).resolve().parents[2] / "datos" / "diario.db"
RUTA_BLOQUEO = Path(__file__).resolve().parents[2] / "datos" / "diario.lock"
MADRID = radar.MADRID

# Hora de Madrid a la que se lanza cada una. Wall Street cierra a las 22:00 y Madrid a las 17:35.
TAREAS = {
    "es": {"nombre": "Radar de España", "hora": "18:30", "indice": "^IBEX", "nombre_indice": "IBEX 35"},
    "us": {"nombre": "Radar de EE. UU.", "hora": "22:30", "indice": "^GSPC", "nombre_indice": "S&P 500"},
    "chicharros": {"nombre": "Chicharros", "hora": "22:45", "indice": "^GSPC", "nombre_indice": "S&P 500"},
}
ESPERA_MAX = 30 * 60  # lo que espera a que termine otra búsqueda antes de rendirse
BLOQUEO_VIEJO = 90 * 60  # un candado más viejo que esto se da por abandonado
RESULTADOS = ("hecha", "cerrado", "ya_hecha", "error")


class Ocupada(Exception):
    pass


def _abrir() -> sqlite3.Connection:
    RUTA.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(RUTA)
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS ejecuciones (id INTEGER PRIMARY KEY AUTOINCREMENT, creado TEXT NOT NULL, "
              "dia TEXT NOT NULL, clave TEXT NOT NULL, resultado TEXT NOT NULL, senales INTEGER, detalle TEXT)")
    return c


def anotar(clave: str, resultado: str, ahora: datetime, senales: int | None = None, detalle: str | None = None) -> None:
    with closing(_abrir()) as c, c:
        c.execute("INSERT INTO ejecuciones (creado, dia, clave, resultado, senales, detalle) VALUES (?, ?, ?, ?, ?, ?)",
                  (ahora.isoformat(), ahora.date().isoformat(), clave, resultado, senales, detalle))


def ultimas(n: int = 30) -> list[dict]:
    with closing(_abrir()) as c:
        filas = c.execute("SELECT creado, dia, clave, resultado, senales, detalle FROM ejecuciones ORDER BY id DESC LIMIT ?", (n,)).fetchall()
    return [dict(f) for f in filas]


def ficha() -> dict:
    return {"tareas": [{"clave": k, "nombre": v["nombre"], "hora": v["hora"], "indice": v["nombre_indice"]} for k, v in TAREAS.items()],
            "ejecuciones": ultimas()}


@contextmanager
def _bloqueo(esperar: float = ESPERA_MAX, ruta: Path | None = None, pausa: float = 5.0):
    """Una sola búsqueda a la vez. Un archivo candado en datos/ vale para varios programas."""
    ruta = ruta or RUTA_BLOQUEO
    ruta.parent.mkdir(exist_ok=True)
    limite = time.monotonic() + esperar
    while True:
        try:
            fd = os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - ruta.stat().st_mtime > BLOQUEO_VIEJO:
                    ruta.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= limite:
                raise Ocupada
            time.sleep(pausa)
    try:
        yield
    finally:
        ruta.unlink(missing_ok=True)


def vela_de_hoy(indice: str, hoy: date) -> bool:
    """¿El índice tiene vela de hoy? Si no, es fin de semana o festivo y el mercado no ha abierto."""
    try:
        df = yf.download(indice, period="7d", interval="1d", auto_adjust=False, progress=False)
    except YFRateLimitError as e:
        raise SinCupo from e
    except Exception as e:
        raise FalloFuente(str(e)) from e
    if df is None or df.empty:
        raise FalloFuente(f"Yahoo no ha dado velas del {indice}")
    return hoy in {d.date() for d in df.index}


def fecha_ultima_busqueda(clave: str) -> date | None:
    abrir = chicharros._abrir if clave == "chicharros" else (lambda: radar._abrir(clave))
    with closing(abrir()) as c:
        f = c.execute("SELECT creado FROM busquedas ORDER BY id DESC LIMIT 1").fetchone()
    return datetime.fromisoformat(f["creado"]).astimezone(MADRID).date() if f else None


def _contar(clave: str, id_busqueda: int | None) -> int | None:
    if id_busqueda is None:
        return None
    abrir = chicharros._abrir if clave == "chicharros" else (lambda: radar._abrir(clave))
    with closing(abrir()) as c:
        return c.execute("SELECT COUNT(*) FROM senales WHERE busqueda = ?", (id_busqueda,)).fetchone()[0]


def _de_tu_lista(clave: str, id_busqueda: int | None) -> str | None:
    """Frase para el registro: cuáles de las empresas que han salido hoy están en tu lista de seguimiento.

    Nunca rompe la búsqueda: si algo falla o la lista está vacía, no dice nada."""
    if id_busqueda is None:
        return None
    try:
        mapa = seguimiento.codigos()
        if not mapa:
            return None
        abrir = chicharros._abrir if clave == "chicharros" else (lambda: radar._abrir(clave))
        with closing(abrir()) as c:
            simbolos = [f[0] for f in c.execute("SELECT simbolo FROM senales WHERE busqueda = ?", (id_busqueda,))]
    except Exception:
        return None
    vistas = sorted({mapa[s] for s in simbolos if s in mapa})
    return f"De tu lista: {', '.join(vistas)}." if vistas else "Ninguna es de tu lista."


def ejecutar(clave: str, ahora: datetime | None = None, abierto=vela_de_hoy, ya_hecha=fecha_ultima_busqueda,
             lanzar_busqueda=None, bloqueo=_bloqueo) -> dict:
    """Una búsqueda diaria. Siempre deja una línea en el registro, salga bien o mal."""
    if clave not in TAREAS:
        raise ValueError(f"Búsqueda desconocida: {clave}")
    ahora = ahora or datetime.now(MADRID)
    hoy = ahora.date()
    tarea = TAREAS[clave]

    def cerrar(resultado, senales=None, detalle=None):
        anotar(clave, resultado, ahora, senales, detalle)
        return {"clave": clave, "resultado": resultado, "senales": senales, "detalle": detalle}

    if hoy.weekday() >= 5:
        return cerrar("cerrado", detalle="Fin de semana.")
    try:
        if not abierto(tarea["indice"], hoy):
            return cerrar("cerrado", detalle=f"El {tarea['nombre_indice']} no tiene vela de hoy (festivo).")
    except SinCupo:
        return cerrar("error", detalle="Yahoo ha limitado las consultas. No se reintenta hasta mañana.")
    except FalloFuente as e:
        return cerrar("error", detalle=f"No se ha podido comprobar si el mercado abrió hoy: {e}")
    try:
        with bloqueo():
            if ya_hecha(clave) == hoy:
                return cerrar("ya_hecha", detalle="Ya había una búsqueda de este mercado hecha hoy.")
            t = (lanzar_busqueda or _buscar)(clave, ahora)
    except Ocupada:
        return cerrar("error", detalle="Otra búsqueda seguía en marcha después de 30 minutos. Se salta por hoy.")
    if t.fase == "listo":
        n = _contar(clave, t.busqueda)
        return cerrar("hecha", senales=n, detalle=_de_tu_lista(clave, t.busqueda) if n else None)
    if t.fase == "cancelado":
        return cerrar("error", detalle="La búsqueda se cortó antes de terminar.")
    return cerrar("error", detalle=t.mensaje or "La búsqueda ha fallado.")


def _buscar(clave: str, ahora: datetime):
    if clave == "chicharros":
        t = chicharros.Trabajo()
        chicharros.buscar(t, ahora=ahora)
    else:
        t = radar.Trabajo()
        radar.buscar(t, ahora=ahora, mercado=clave)
    return t


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in TAREAS:
        print(f"Uso: python -m app.diario {{{'|'.join(TAREAS)}}}")
        return 2
    r = ejecutar(argv[0])
    print(f"{TAREAS[argv[0]]['nombre']}: {r['resultado']}" + (f" ({r['senales']} señales)" if r["senales"] is not None else "")
          + (f" - {r['detalle']}" if r["detalle"] else ""))
    return 1 if r["resultado"] == "error" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
