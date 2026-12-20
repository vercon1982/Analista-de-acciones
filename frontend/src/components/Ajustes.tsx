import { CircleCheck, LoaderCircle, TriangleAlert } from "lucide-react"
import { useState, type FormEvent, type ReactNode } from "react"

import { Ayuda } from "@/components/Aprender"
import { Button } from "@/components/ui/button"
import { useAjustes } from "@/lib/ajustes"

const CABECERA = { "X-Radar": "1" }

type Resultado = { ok: boolean; texto: string }

async function pedir(ruta: string, metodo: "POST" | "PUT", cuerpo?: unknown) {
  try {
    const r = await fetch(ruta, {
      method: metodo,
      headers: cuerpo ? { ...CABECERA, "Content-Type": "application/json" } : CABECERA,
      body: cuerpo ? JSON.stringify(cuerpo) : undefined,
      signal: AbortSignal.timeout(40000),
    })
    const datos = await r.json().catch(() => ({}))
    if (!r.ok) throw new Error(typeof datos.detail === "string" ? datos.detail : "No ha funcionado. Inténtalo de nuevo.")
    return datos
  } catch (e) {
    if (e instanceof Error && e.name !== "TimeoutError" && e.name !== "TypeError") throw e
    throw new Error("No ha llegado respuesta. Comprueba que la ventana de Iniciar.bat sigue abierta e inténtalo de nuevo.")
  }
}

function fechaMadrid(iso: string) {
  return new Intl.DateTimeFormat("es-ES", { timeZone: "Europe/Madrid", day: "2-digit", month: "2-digit", year: "numeric" }).format(new Date(iso))
}

function Estado({ ok, texto }: { ok: boolean | null; texto: string }) {
  const Icono = ok ? CircleCheck : TriangleAlert
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
      {ok !== null && <Icono className="size-4" aria-hidden />}
      {texto}
    </span>
  )
}

function Bloque({ titulo, ayuda, estado, children }: { titulo: string; ayuda?: { id: string; nombre: string }; estado: ReactNode; children: ReactNode }) {
  return (
    <section className="rounded-lg border bg-card p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center text-sm font-semibold">
          {titulo}
          {ayuda && <Ayuda id={ayuda.id} nombre={ayuda.nombre} />}
        </h2>
        {estado}
      </div>
      <div className="space-y-3 text-sm">{children}</div>
    </section>
  )
}

function Mensaje({ r }: { r: Resultado | null }) {
  if (!r) return null
  const Icono = r.ok ? CircleCheck : TriangleAlert
  return (
    <p role="status" className="flex items-start gap-2 text-sm">
      <Icono className="mt-0.5 size-4 shrink-0" aria-hidden />
      <span>{r.texto}</span>
    </p>
  )
}

const AVISO = [
  "Radar de Acciones es una herramienta de análisis personal. No es asesoramiento financiero ni una recomendación de comprar o vender nada.",
  "Las notas y las señales son un punto de partida que todavía no está probado: pueden fallar, y ninguna subida está garantizada.",
  "Los datos salen de fuentes gratuitas (Yahoo Finance no es oficial) y pueden llegar con retraso o con errores. Compruébalos antes de decidir.",
  "Las acciones pequeñas (los chicharros) pueden perder gran parte de su valor en un solo día.",
  "La app no se conecta a ningún bróker ni ejecuta órdenes. Las decisiones y el riesgo son tuyos.",
]

export function Ajustes() {
  const { estado, error, leer } = useAjustes()
  const [correo, setCorreo] = useState("")
  const [guardando, setGuardando] = useState(false)
  const [resCorreo, setResCorreo] = useState<Resultado | null>(null)
  const [comprobando, setComprobando] = useState<"claude" | "yahoo" | null>(null)
  const [resClaude, setResClaude] = useState<(Resultado & { sesion: boolean | null }) | null>(null)
  const [resYahoo, setResYahoo] = useState<Resultado | null>(null)
  const [aceptando, setAceptando] = useState(false)
  const [resAviso, setResAviso] = useState<Resultado | null>(null)

  if (error && !estado) {
    return (
      <div className="flex flex-col items-start gap-3">
        <p className="text-sm">No se han podido leer los ajustes. Comprueba que la ventana de Iniciar.bat sigue abierta.</p>
        <Button variant="outline" onClick={leer}>Reintentar</Button>
      </div>
    )
  }
  if (!estado) {
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <LoaderCircle className="size-4 animate-spin" aria-hidden /> Leyendo los ajustes…
      </p>
    )
  }

  async function guardarCorreo(e: FormEvent) {
    e.preventDefault()
    if (guardando) return
    setGuardando(true)
    setResCorreo(null)
    try {
      await pedir("/api/ajustes/correo", "PUT", { correo })
      setCorreo("")
      setResCorreo({ ok: true, texto: "Correo guardado en este equipo." })
      window.dispatchEvent(new Event("ajustes-cambiados"))
    } catch (err) {
      setResCorreo({ ok: false, texto: err instanceof Error ? err.message : "No se ha podido guardar." })
    } finally {
      setGuardando(false)
    }
  }

  async function comprobar(cual: "claude" | "yahoo") {
    if (comprobando) return
    setComprobando(cual)
    try {
      const d = await pedir(`/api/ajustes/comprobar-${cual}`, "POST")
      if (cual === "claude") setResClaude({ ok: d.sesion === true, sesion: d.sesion, texto: String(d.mensaje) })
      else setResYahoo({ ok: d.ok === true, texto: String(d.mensaje) })
    } catch (err) {
      const texto = err instanceof Error ? err.message : "No se ha podido comprobar."
      if (cual === "claude") setResClaude({ ok: false, sesion: null, texto })
      else setResYahoo({ ok: false, texto })
    } finally {
      setComprobando(null)
    }
  }

  async function aceptarAviso() {
    if (aceptando) return
    setAceptando(true)
    setResAviso(null)
    try {
      await pedir("/api/ajustes/aviso", "POST")
      window.dispatchEvent(new Event("ajustes-cambiados"))
    } catch (err) {
      setResAviso({ ok: false, texto: err instanceof Error ? err.message : "No se ha podido guardar." })
    } finally {
      setAceptando(false)
    }
  }

  const claudeEstado = !estado.claude.instalado ? false : resClaude ? resClaude.ok : null

  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-4">
      <p className="text-sm text-muted-foreground">
        Todo se guarda en este equipo: no hay cuenta ni usuario, y nada sale de aquí salvo lo que se explica en cada apartado.
        <Ayuda id="ajustes" nombre="ajustes" />
      </p>

      <Bloque
        titulo="Correo para la SEC"
        estado={estado.correo.configurado ? <Estado ok texto={`Listo · ${estado.correo.enmascarado}`} /> : <Estado ok={false} texto="Falta" />}
      >
        <p>
          La SEC, el organismo que vigila la bolsa de EE. UU., pide que quien consulta sus datos se identifique con un correo.
          Es lo único que se le manda. Sin él, la app funciona, pero sin sus documentos oficiales (cuentas, noticias, compras de directivos).
        </p>
        <form onSubmit={guardarCorreo} className="flex flex-col gap-2 sm:flex-row">
          <label className="min-w-0 flex-1">
            <span className="sr-only">Tu correo</span>
            <input
              type="email"
              inputMode="email"
              autoComplete="email"
              placeholder={estado.correo.configurado ? "Escribe otro para cambiarlo" : "nombre@dominio.com"}
              value={correo}
              onChange={(e) => setCorreo(e.target.value)}
              maxLength={120}
              className="h-9 w-full rounded-md border bg-background px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
            />
          </label>
          <Button type="submit" disabled={guardando || correo.trim() === ""}>
            {guardando && <LoaderCircle className="animate-spin" aria-hidden />}
            {estado.correo.configurado ? "Cambiar correo" : "Guardar correo"}
          </Button>
        </form>
        <Mensaje r={resCorreo} />
        <p className="text-xs text-muted-foreground">
          Usa uno tuyo y real. La app no puede comprobar desde aquí que exista, solo que esté bien escrito. Se guarda en el archivo .env de esta carpeta, que no se comparte.
        </p>
      </Bloque>

      <Bloque
        titulo="Claude Code, para los informes con IA"
        estado={<Estado ok={claudeEstado} texto={!estado.claude.instalado ? "No instalado" : resClaude ? (resClaude.ok ? "Listo" : "Revisar") : "Sin comprobar"} />}
      >
        <p>
          Los informes los escribe Claude Code, un programa aparte que se instala en el ordenador y se abre con tu cuenta de Claude.
          Sin él todo lo demás funciona, pero no habrá informes con IA. Comprobarlo no gasta nada de tu límite.
        </p>
        {!estado.claude.instalado && (
          <p className="text-muted-foreground">
            No lo encuentro en este ordenador. Se puede instalar con el comando <code className="rounded bg-muted px-1 py-0.5 text-xs">winget install Anthropic.ClaudeCode</code>,
            y después hay que abrir una terminal, escribir <code className="rounded bg-muted px-1 py-0.5 text-xs">claude</code> e iniciar sesión.
          </p>
        )}
        <div>
          <Button variant="outline" onClick={() => comprobar("claude")} disabled={comprobando !== null}>
            {comprobando === "claude" && <LoaderCircle className="animate-spin" aria-hidden />}
            Comprobar
          </Button>
        </div>
        <Mensaje r={resClaude} />
      </Bloque>

      <Bloque
        titulo="Yahoo Finance, para los precios"
        estado={<Estado ok={resYahoo ? resYahoo.ok : null} texto={resYahoo ? (resYahoo.ok ? "Listo" : "Revisar") : "Sin comprobar"} />}
      >
        <p>
          Los precios salen de Yahoo Finance a través de una herramienta gratuita que no es oficial y a veces falla.
          Esta prueba pide un solo dato (el S&amp;P 500) para ver si hay conexión.
        </p>
        <div>
          <Button variant="outline" onClick={() => comprobar("yahoo")} disabled={comprobando !== null}>
            {comprobando === "yahoo" && <LoaderCircle className="animate-spin" aria-hidden />}
            Comprobar conexión
          </Button>
        </div>
        <Mensaje r={resYahoo} />
      </Bloque>

      <Bloque
        titulo="Aviso de uso"
        estado={estado.aviso.aceptado && estado.aviso.fecha ? <Estado ok texto={`Leído el ${fechaMadrid(estado.aviso.fecha)}`} /> : <Estado ok={false} texto="Pendiente" />}
      >
        <ul className="list-disc space-y-1.5 pl-5">
          {AVISO.map((frase) => (
            <li key={frase}>{frase}</li>
          ))}
        </ul>
        {!estado.aviso.aceptado && (
          <div>
            <Button onClick={aceptarAviso} disabled={aceptando}>
              {aceptando && <LoaderCircle className="animate-spin" aria-hidden />}
              Lo he leído
            </Button>
          </div>
        )}
        <Mensaje r={resAviso} />
      </Bloque>
    </div>
  )
}
