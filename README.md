# Radar de Acciones

App web **local y privada**, para una sola persona, que ayuda a analizar acciones. Funciona en tu ordenador, con tus datos, y solo en **Windows**.

Es una herramienta de análisis personal. No es asesoramiento financiero ni una recomendación de comprar o vender nada.

## Qué hace

- **Informes:** busca una empresa por nombre o por código y enseña su precio, gráfico, indicadores técnicos, fundamentales, analistas, noticias, documentos oficiales y competidores. Opcionalmente, Claude Code escribe un informe con escenarios a partir de esas cifras.
- **Seguimiento:** tu lista de valores en una tabla, que puedes importar del archivo de seguimiento de Trader Workstation o ir llenando con una estrella.
- **Radar:** empresas líquidas con señales a favor de subida a 2-12 semanas, en EE. UU. y en España.
- **Chicharros:** acciones pequeñas de EE. UU. con un catalizador oficial a 1-20 días, con sus trampas a la vista (ampliaciones de capital, poca caja, contrasplits...) y las descartadas con su motivo.
- **Historial:** guarda cada señal sin poder editarla y comprueba después si acertó frente a un índice. Con menos de 50 casos avisa de que la muestra es pequeña.
- **Aprender:** explica sin jerga cada sigla y cada dato.
- **Búsqueda diaria automática (opcional):** una tarea de Windows que lanza las búsquedas cada día de mercado y las guarda en el Historial.

## Qué no hace

- No se conecta a ningún bróker ni ejecuta órdenes.
- No inventa datos: cuando falta uno, la pantalla dice "Sin dato".
- No promete subidas. Habla de señales, probabilidad y riesgo.
- No tiene usuarios ni contraseñas: está pensada para ejecutarse solo en tu ordenador.

## Avisos importantes

- Las notas, los umbrales y los filtros son **puntos de partida sin probar**. Pueden fallar. El Historial existe para comprobar con el tiempo si valen algo.
- Los precios salen de Yahoo Finance con una librería **no oficial** ([yfinance](https://github.com/ranaroussi/yfinance)), pensada para uso personal. Puede fallar o dejar de funcionar sin aviso.
- Las acciones pequeñas pueden perder gran parte de su valor en un día.
- Es un proyecto personal, publicado tal cual y **sin soporte**.

## Requisitos

- Windows 10 u 11.
- **Python 3.12.** Descárgalo de <https://www.python.org/downloads/> y marca la casilla "Add python.exe to PATH". Es la versión con la que se ha probado.
- **Node.js** (versión LTS): <https://nodejs.org/>.
- Conexión a internet.
- Opcional, solo para los informes con IA: **Claude Code** con la sesión iniciada. Sin él todo lo demás funciona.

## Cómo arrancarla

1. Descarga o clona este repositorio en una carpeta tuya.
2. Haz doble clic en **`Iniciar.bat`**. La primera vez prepara todo (unos minutos): crea un entorno de Python, instala las dependencias y compila la parte visual. Las veces siguientes arranca enseguida.
3. Se abre el navegador en <http://127.0.0.1:8765>. Para apagar la app, cierra la ventana negra.
4. Entra en **Ajustes** (el engranaje de arriba a la derecha):
   - Escribe tu correo para la SEC. Se guarda en un archivo `.env` de esta carpeta y solo se manda a la SEC, que pide identificarse a quien consulta sus datos.
   - Comprueba Claude Code y Yahoo Finance.
   - Lee el aviso de uso.

Si algo falla al arrancar, copia el texto de la ventana negra: casi siempre dice qué falta.

## Tus datos

Todo se guarda en esta carpeta:

- `datos/`: tus informes, tu lista de seguimiento, tus búsquedas y el Historial.
- `.env`: tu correo para la SEC.

Ninguna de las dos cosas se comparte ni entra en Git. Haz tú una copia de seguridad de ambas si te importan.

Qué sale de tu ordenador y adónde:

| Servicio | Qué recibe |
|---|---|
| Yahoo Finance | Los códigos de las acciones que consultas o que tienes en tu lista, para pedir sus precios, y los nombres que buscas |
| SEC (EDGAR) | Tu correo, para identificarte, y el código de la empresa |
| CNMV | El nombre oficial de la empresa española, para listar las notificaciones de sus directivos |
| Claude | Solo si pides un informe: los datos de esa empresa que la app ha reunido |

## Criterios de partida

Son los puntos de partida del Radar y de Chicharros. **No están probados**: cámbialos si te parece, y mira el Historial para saber si funcionan.

**Radar (EE. UU.):** capitalización de más de 1.000 M; precio por encima de las medias de 50 y 200 sesiones; fuerza relativa positiva frente al índice; y al menos una señal (ruptura con volumen, retroceso a un soporte, sorpresa en resultados, estimaciones al alza o compras de directivos). Se aparta lo que presenta resultados en menos de 5 días. La nota va de 0 a 100: técnico 35, catalizador 25, fundamental 25, sector y mercado 15. El Radar de España lo adapta: liquidez en euros, el sector se compara con el de las demás empresas de Madrid y no tiene compras de directivos.

**Chicharros:** capitalización de 20 a 500 M; volumen de hoy de al menos 3 veces el normal; más de 1 M negociado al día; y un catalizador comprobable en un documento oficial reciente. Enseña POTENCIAL y PELIGRO por separado, de 1 a 10. Revisa siempre las trampas (ampliaciones de capital, warrants o convertibles, caja para menos de 6 meses, contrasplits, riesgo de exclusión, promoción sin noticia oficial, horquilla de precios de más del 3 % y dudas de auditoría), y una trampa grave la manda a "Descartadas" con su motivo.

Cada lista enseña como máximo 5 resultados, y si no hay nada bueno, lo dice.

## Búsqueda diaria automática (opcional)

Para que las búsquedas del Radar y de Chicharros se lancen solas, abre PowerShell en esta carpeta y ejecuta:

```powershell
.\instalar_busqueda_diaria.ps1
```

Crea tres tareas de Windows, de lunes a viernes, con tu usuario y sin permisos de administrador. Solo funcionan con la sesión iniciada y con el ordenador encendido a esa hora:

| Tarea | Hora (reloj de este PC) | Qué lanza |
|---|---|---|
| `RadarDeAcciones-Espana` | 18:30 | Radar de España |
| `RadarDeAcciones-EEUU` | 22:30 | Radar de EE. UU. |
| `RadarDeAcciones-Chicharros` | 22:45 | Chicharros |

Las horas están pensadas para la zona horaria de Madrid. Si tu ordenador va en otra, cámbialas en el script antes de ejecutarlo. No busca en fines de semana ni en festivos, y si un día el ordenador está apagado, esa búsqueda no se recupera. El Historial tiene un bloque que muestra qué pasó cada día.

Para quitar las tareas:

```powershell
'Espana','EEUU','Chicharros' | ForEach-Object { Unregister-ScheduledTask -TaskName "RadarDeAcciones-$_" -Confirm:$false }
```

## Seguridad

- El servidor escucha **solo en `127.0.0.1`**, es decir, en tu propio ordenador. Nadie de tu red ni de internet puede abrirlo.
- **No lo expongas a internet** (ni con un túnel, ni abriendo un puerto del router). No tiene usuario ni contraseña, y quien lo alcanzara podría lanzar búsquedas con tu correo y gastar tu cuenta de Claude.
- Las acciones que cambian algo exigen que la petición venga de la propia página de la app, para que otra web abierta en tu navegador no pueda usarla.

## Cómo actualizarla

Si la clonaste con Git, `git pull` y vuelve a abrir `Iniciar.bat`. Si la descargaste como ZIP, copia los archivos nuevos encima de los antiguos **sin tocar `datos/` ni `.env`**.

## Para quien quiera tocar el código

- Backend: Python con FastAPI y SQLite, en `backend/`. Los indicadores y cálculos están en código con pruebas automáticas, nunca los calcula una IA.
- Frontend: React, TypeScript, Vite y Tailwind, en `frontend/`.
- Pruebas: `.venv\Scripts\python -m pytest` desde la carpeta `backend`.

## Créditos y licencias

- Gráficos de precio: **TradingView Lightweight Charts™**, con licencia Apache-2.0. Copyright (с) 2025 TradingView, Inc. <https://www.tradingview.com/>
- Precios: [yfinance](https://github.com/ranaroussi/yfinance) (Apache-2.0). No está afiliada a Yahoo, Inc.
- Documentos oficiales: SEC EDGAR y CNMV, que son fuentes públicas.
- Otras dependencias directas, todas con licencias permisivas: FastAPI (MIT), Uvicorn (BSD-3-Clause), httpx (BSD-3-Clause), pytest (MIT), React (MIT), Vite (MIT), Tailwind CSS (MIT), lucide-react (ISC), Radix UI (MIT), class-variance-authority (Apache-2.0), clsx (MIT), tailwind-merge (MIT) y TypeScript (Apache-2.0).

## Licencia

Este proyecto se distribuye con la **licencia MIT**: puedes usarlo, copiarlo, modificarlo y compartirlo, también con fines comerciales, conservando el aviso de copyright que figura en el archivo [LICENSE](LICENSE). Se ofrece tal cual, sin garantía de ningún tipo.

Los componentes de terceros que se citan en "Créditos y licencias" mantienen sus propias licencias.
