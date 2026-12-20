"""Informes ya escritos, en SQLite. Se guardan las conclusiones, no las series de precios."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RUTA = Path(__file__).resolve().parents[2] / "datos" / "informes.db"


def _abrir() -> sqlite3.Connection:
    RUTA.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(RUTA)
    c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS informes (
        id INTEGER PRIMARY KEY AUTOINCREMENT, simbolo TEXT NOT NULL, nombre TEXT, creado TEXT NOT NULL,
        precio REAL NOT NULL, moneda TEXT, contenido TEXT NOT NULL)""")
    return c


def guardar(simbolo: str, nombre: str | None, precio: float, moneda: str | None, contenido: dict) -> int:
    with closing(_abrir()) as c, c:
        return c.execute(
            "INSERT INTO informes (simbolo, nombre, creado, precio, moneda, contenido) VALUES (?, ?, ?, ?, ?, ?)",
            (simbolo, nombre, datetime.now(ZoneInfo("Europe/Madrid")).isoformat(), precio, moneda,
             json.dumps(contenido, ensure_ascii=False)),
        ).lastrowid


def listar(simbolo: str) -> list[dict]:
    with closing(_abrir()) as c:
        filas = c.execute("SELECT * FROM informes WHERE simbolo = ? ORDER BY id DESC", (simbolo,)).fetchall()
    salida = []
    for f in filas:
        contenido = json.loads(f["contenido"])
        salida.append({"id": f["id"], "simbolo": f["simbolo"], "nombre": f["nombre"], "creado": f["creado"],
                       "precio": f["precio"], "moneda": f["moneda"], **contenido})
    return salida
