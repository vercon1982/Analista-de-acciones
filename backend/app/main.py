"""Motor de Radar de Acciones: sirve la API y la parte visual ya compilada."""
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import ajustes, analistas, avisos_lista, buscador, chicharros, competidores, diario, fundamentales, historial, informe, informes_guardados, noticias, precios, radar, seguimiento

DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

app = FastAPI(title="Radar de Acciones", docs_url=None, redoc_url=None, openapi_url=None)
# Solo se atienden peticiones dirigidas a este ordenador (evita "DNS rebinding").
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.get("/api/estado")
def estado() -> dict[str, str]:
    return {"app": "radar-de-acciones", "estado": "ok"}


@app.get("/api/ajustes")
def ajustes_estado() -> dict:
    return ajustes.estado()


class CorreoSEC(BaseModel):
    correo: str = Field(max_length=200)


@app.put("/api/ajustes/correo")
def ajustes_correo(cuerpo: CorreoSEC, x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    try:
        ajustes.guardar_correo(cuerpo.correo)
    except ajustes.CorreoNoValido as e:
        raise HTTPException(422, str(e)) from None
    except OSError:
        raise HTTPException(500, "No he podido guardar el correo en este equipo. Comprueba que la carpeta del proyecto no es de solo lectura.") from None
    return ajustes.estado()


@app.post("/api/ajustes/aviso")
def ajustes_aviso(x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    try:
        ajustes.aceptar_aviso()
    except OSError:
        raise HTTPException(500, "No he podido guardar que has leído el aviso. Inténtalo de nuevo.") from None
    return ajustes.estado()


@app.post("/api/ajustes/comprobar-claude")
def ajustes_comprobar_claude(x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    return ajustes.comprobar_claude()


@app.post("/api/ajustes/comprobar-yahoo")
def ajustes_comprobar_yahoo(x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    return ajustes.comprobar_yahoo()


@app.get("/api/accion/{ticker}")
def accion(ticker: str) -> dict:
    return _consultar(ticker, precios.ficha)


@app.get("/api/fundamentales/{ticker}")
def datos_fundamentales(ticker: str) -> dict:
    return _consultar(ticker, fundamentales.ficha)


@app.get("/api/buscar")
def por_nombre(q: str = Query(max_length=80)) -> list[dict]:
    try:
        return buscador.buscar(q)
    except precios.SinCupo:
        raise HTTPException(429, "Yahoo Finance ha limitado las consultas por un rato. "
                                 "Espera unos minutos y vuelve a intentarlo.") from None
    except precios.FalloFuente:
        raise HTTPException(502, "No se ha podido buscar en Yahoo Finance. "
                                 "Revisa tu conexión o prueba dentro de un momento.") from None


def _simbolo(ticker: str) -> str:
    simbolo = ticker.strip().upper()
    if not precios.PATRON_TICKER.fullmatch(simbolo):
        raise HTTPException(422, "Ese código no es válido. Usa letras y números, por ejemplo AAPL o SAN.MC.")
    return simbolo


def _desde_la_app(cabecera: str | None) -> None:
    # Otra web abierta en el navegador no puede mandar esta cabecera, así que no puede gastar tu cupo.
    if cabecera != "1":
        raise HTTPException(403, "Petición no permitida.")


@app.get("/api/analistas/{ticker}")
def datos_analistas(ticker: str) -> dict:
    return _consultar(ticker, analistas.ficha)


@app.get("/api/noticias/{ticker}")
def datos_noticias(ticker: str) -> dict:
    return _consultar(ticker, noticias.ficha)


class GrupoElegido(BaseModel):
    miembros: list[str] = Field(max_length=20)


@app.get("/api/competidores/{ticker}")
def datos_competidores(ticker: str) -> dict:
    return _consultar(ticker, competidores.ficha)


@app.put("/api/competidores/{ticker}")
def elegir_competidores(ticker: str, grupo: GrupoElegido, x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    simbolo = _simbolo(ticker)
    try:
        competidores.guardar(simbolo, grupo.miembros)
    except competidores.ListaNoValida as e:
        raise HTTPException(422, str(e)) from None
    return _consultar(simbolo, competidores.ficha)


@app.delete("/api/competidores/{ticker}")
def restaurar_competidores(ticker: str, x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    simbolo = _simbolo(ticker)
    competidores.restaurar(simbolo)
    return _consultar(simbolo, competidores.ficha)


@app.get("/api/historial")
def historial_ficha(tipo: str = "radar"):
    if tipo not in historial.MODOS:
        raise HTTPException(400, "El tipo del historial es radar o chicharros.")
    try:
        return historial.ficha_recordada(tipo)
    except precios.SinCupo:
        raise HTTPException(429, "Yahoo ha pedido esperar un poco. Prueba de nuevo en unos minutos.")
    except precios.FalloFuente as e:
        raise HTTPException(502, f"No se han podido traer los precios para medir las señales: {e}")


@app.get("/api/diario")
def diario_ficha():
    return diario.ficha()


@app.get("/api/chicharros/ultima")
def chicharros_ultima():
    return chicharros.ultima()


@app.post("/api/chicharros", status_code=202)
def chicharros_lanzar(x_radar: str | None = Header(None)):
    _desde_la_app(x_radar)
    try:
        return chicharros.lanzar().publico()
    except chicharros.Ocupado:
        raise HTTPException(409, "Ya hay una búsqueda de Chicharros en marcha. Espera a que termine o cancélala.")


@app.get("/api/chicharros/trabajos/{id_}")
def chicharros_trabajo(id_: str):
    t = chicharros.trabajo(id_)
    if t is None:
        raise HTTPException(404, "Esa búsqueda ya no existe.")
    return t.publico()


@app.delete("/api/chicharros/trabajos/{id_}")
def chicharros_cancelar(id_: str, x_radar: str | None = Header(None)):
    _desde_la_app(x_radar)
    t = chicharros.trabajo(id_)
    if t is None:
        raise HTTPException(404, "Esa búsqueda ya no existe.")
    chicharros.cancelar(t)
    return t.publico()


def _mercado(mercado: str) -> str:
    if mercado not in radar.MERCADOS:
        raise HTTPException(400, "El mercado del Radar es us o es.")
    return mercado


@app.get("/api/radar/ultima")
def radar_ultima(mercado: str = "us") -> dict | None:
    return radar.ultima(_mercado(mercado))


@app.post("/api/radar")
def radar_buscar(mercado: str = "us", x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    try:
        return radar.lanzar(_mercado(mercado)).publico()
    except radar.Ocupado:
        raise HTTPException(409, "Ya hay una búsqueda del Radar en marcha. Espera a que termine o cancélala.") from None


@app.get("/api/radar/trabajos/{id_}")
def radar_estado(id_: str) -> dict:
    t = radar.trabajo(id_)
    if t is None:
        raise HTTPException(404, "Esa búsqueda ya no está en marcha.")
    return t.publico()


@app.delete("/api/radar/trabajos/{id_}")
def radar_cancelar(id_: str, x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    t = radar.trabajo(id_)
    if t is None:
        raise HTTPException(404, "Esa búsqueda ya no está en marcha.")
    radar.cancelar(t)
    return t.publico()


class ArchivoLista(BaseModel):
    texto: str = Field(max_length=seguimiento.MAX_TEXTO)


class Exclusiones(BaseModel):
    excluir: list[str] = Field(default_factory=list, max_length=500)


def _errores_yahoo(f):
    try:
        return f()
    except precios.NoEncontrada as e:
        raise HTTPException(404, f"Yahoo Finance no tiene datos para {e}. Comprueba el código.") from None
    except precios.SinCupo:
        raise HTTPException(429, "Yahoo Finance ha limitado las consultas por un rato. "
                                 "Espera unos minutos y vuelve a intentarlo.") from None
    except precios.FalloFuente:
        raise HTTPException(502, "No se han podido traer los datos de Yahoo Finance. "
                                 "Revisa tu conexión o prueba dentro de un momento.") from None


@app.get("/api/seguimiento")
def seguimiento_tabla() -> dict:
    return _errores_yahoo(seguimiento.tabla)


@app.get("/api/seguimiento/codigos")
def seguimiento_codigos() -> dict:
    return seguimiento.codigos()


@app.get("/api/seguimiento/avisos")
def seguimiento_avisos() -> dict:
    return avisos_lista.recientes()


@app.get("/api/seguimiento/resultados")
def seguimiento_resultados() -> dict:
    return seguimiento.resultados()


@app.post("/api/seguimiento/importar", status_code=202)
def seguimiento_importar(archivo: ArchivoLista, x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    try:
        seguimiento.leer_archivo(archivo.texto)
        return seguimiento.lanzar(archivo.texto).publico()
    except seguimiento.ListaNoValida as e:
        raise HTTPException(422, str(e)) from None
    except seguimiento.Ocupado:
        raise HTTPException(409, "Ya hay una importación en marcha. Espera a que termine o cancélala.") from None


@app.get("/api/seguimiento/importar/{id_}")
def seguimiento_importacion(id_: str) -> dict:
    t = seguimiento.trabajo(id_)
    if t is None:
        raise HTTPException(404, "Esa importación ya no existe.")
    return t.publico()


@app.delete("/api/seguimiento/importar/{id_}")
def seguimiento_cancelar(id_: str, x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    t = seguimiento.trabajo(id_)
    if t is None:
        raise HTTPException(404, "Esa importación ya no existe.")
    seguimiento.cancelar(t)
    return t.publico()


@app.post("/api/seguimiento/importar/{id_}/confirmar")
def seguimiento_confirmar(id_: str, cuerpo: Exclusiones, x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    t = seguimiento.trabajo(id_)
    if t is None:
        raise HTTPException(404, "Esa importación ya no existe. Vuelve a arrastrar el archivo.")
    try:
        r = seguimiento.confirmar(t, cuerpo.excluir)
    except seguimiento.ListaNoValida as e:
        raise HTTPException(409, str(e)) from None
    seguimiento.olvidar_tabla()
    return r


@app.put("/api/seguimiento/{ticker}")
def seguimiento_agregar(ticker: str, x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    r = _errores_yahoo(lambda: seguimiento.agregar_manual(_simbolo(ticker)))
    seguimiento.olvidar_tabla()
    return r


@app.delete("/api/seguimiento/{ticker}")
def seguimiento_quitar(ticker: str, x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    quitada = seguimiento.quitar(_simbolo(ticker))
    seguimiento.olvidar_tabla()
    return {"en_lista": False, "quitada": quitada}


@app.get("/api/informes/{ticker}")
def informes_de(ticker: str) -> list[dict]:
    return informes_guardados.listar(_simbolo(ticker))


@app.post("/api/informes/{ticker}")
def generar_informe(ticker: str, x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    try:
        return informe.lanzar(_simbolo(ticker)).publico()
    except informe.Ocupado as e:
        raise HTTPException(409, f"Ya se está escribiendo el informe de {e}. Espera a que termine o cancélalo.") from None


@app.get("/api/trabajos/{id_}")
def estado_trabajo(id_: str) -> dict:
    t = informe.trabajo(id_)
    if t is None:
        raise HTTPException(404, "Ese informe ya no se está generando.")
    return t.publico()


@app.delete("/api/trabajos/{id_}")
def cancelar_trabajo(id_: str, x_radar: str | None = Header(None)) -> dict:
    _desde_la_app(x_radar)
    t = informe.trabajo(id_)
    if t is None:
        raise HTTPException(404, "Ese informe ya no se está generando.")
    informe.cancelar(t)
    return t.publico()


def _consultar(ticker: str, ficha) -> dict:
    simbolo = ticker.strip().upper()
    if not precios.PATRON_TICKER.fullmatch(simbolo):
        raise HTTPException(422, "Ese código no es válido. Usa letras y números, por ejemplo AAPL o SAN.MC.")
    try:
        return ficha(simbolo)
    except precios.NoEncontrada:
        raise HTTPException(404, f"Yahoo Finance no tiene datos para {simbolo}. Comprueba el código; "
                                 "las españolas acaban en .MC (por ejemplo SAN.MC).") from None
    except precios.SinCupo:
        raise HTTPException(429, "Yahoo Finance ha limitado las consultas por un rato. "
                                 "Espera unos minutos y vuelve a intentarlo.") from None
    except precios.FalloFuente:
        raise HTTPException(502, "No se han podido traer los datos de Yahoo Finance. "
                                 "Revisa tu conexión o prueba dentro de un momento.") from None


if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="web")
