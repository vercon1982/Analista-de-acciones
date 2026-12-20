"""Arranca la app en 127.0.0.1 y abre el navegador."""
import json
import socket
import sys
import threading
import urllib.request
import webbrowser

import uvicorn

HOST = "127.0.0.1"
PORT = 8765
URL = f"http://{HOST}:{PORT}"


def ya_abierta() -> bool:
    try:
        with urllib.request.urlopen(f"{URL}/api/estado", timeout=1) as r:
            return json.load(r).get("app") == "radar-de-acciones"
    except (OSError, ValueError):
        return False


def puerto_ocupado() -> bool:
    with socket.socket() as s:
        return s.connect_ex((HOST, PORT)) == 0


def abrir_cuando_responda(intentos: int = 40) -> None:
    if ya_abierta():
        webbrowser.open(URL)
    elif intentos:
        threading.Timer(0.5, abrir_cuando_responda, [intentos - 1]).start()


if __name__ == "__main__":
    navegador = "--sin-navegador" not in sys.argv
    if ya_abierta():
        print(f"La app ya estaba en marcha: {URL}")
        if navegador:
            webbrowser.open(URL)
        sys.exit(0)
    if puerto_ocupado():
        sys.exit(f"El puerto {PORT} lo está usando otro programa. Ciérralo y vuelve a probar.")
    if navegador:
        abrir_cuando_responda()
    print(f"Radar de Acciones en {URL}\nCierra esta ventana para apagar la app.")
    uvicorn.run("app.main:app", host=HOST, port=PORT, log_level="warning")
