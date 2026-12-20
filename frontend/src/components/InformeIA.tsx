import { Check, FileText, LoaderCircle, TriangleAlert } from "lucide-react"
import { useEffect, useRef, useState } from "react"

import { PanelAnalistas, type DatosAnalistas } from "@/components/Analistas"
import { Ayuda } from "@/components/Aprender"
import { PanelCompetidores, type DatosCompetidores } from "@/components/Competidores"
import { PanelNoticias, type DatosNoticias } from "@/components/Noticias"
import { Button } from "@/components/ui/button"
import * as f from "@/lib/formato"
import { cn } from "@/lib/utils"

type Caso = { probabilidad: number; explicacion: string }
// Los informes antiguos guardaron estos apartados como un texto; los nuevos, como lectura y lista de puntos.
type Seccion = string | { lectura: string; puntos: { etiqueta: string; texto: string }[] }

type Guardado = {
  id: number
  creado: string
  precio: number
  moneda: string | null
  fuentes: string[]
  analistas?: DatosAnalistas | null
  noticias?: DatosNoticias | null
  competidores?: DatosCompetidores | null
  cifras_dudosas: string[]
  texto: {
    puntuacion: number
    confianza: "baja" | "media" | "alta"
    resumen: string[]
    empresa: string
    fundamentales: Seccion
    valoracion: Seccion
    tecnico_semanal: Seccion
    tecnico_diario: Seccion
    catalizadores: Seccion
    a_favor: string
    en_contra: string
    riesgos: { gravedad: "alta" | "media" | "baja"; titulo: string; explicacion: string }[]
    escenarios: { plazo: string; bajista: Caso; base: Caso; alcista: Caso }[]
    invalidacion: string
    datos_que_faltan: string[]
  }
}

type Trabajo = {
  id: string
  fase: "datos" | "redactando" | "comprobando" | "listo" | "error" | "cancelado"
  mensaje: string | null
  motivo: "sesion" | "cupo" | null
  informe: number | null
}

type Estado =
  | { tipo: "quieto" }
  | { tipo: "trabajando"; trabajo: Trabajo | null; desde: number }
  | { tipo: "error"; mensaje: string; titulo: string }

const CABECERAS = { "X-Radar": "1" }
const SIN_RESPUESTA = "No ha llegado respuesta. Comprueba que la ventana de Iniciar.bat sigue abierta."

const espera = (ms: number) => new Promise((r) => setTimeout(r, ms))

export function InformeIA({ simbolo }: { simbolo: string }) {
  const [guardados, setGuardados] = useState<Guardado[] | null>(null)
  const [falloLista, setFalloLista] = useState(false)
  const [elegido, setElegido] = useState<number | null>(null)
  const [estado, setEstado] = useState<Estado>({ tipo: "quieto" })
  const vivo = useRef(true)

  async function cargar() {
    setFalloLista(false)
    try {
      const r = await fetch(`/api/informes/${encodeURIComponent(simbolo)}`)
      if (!r.ok) throw new Error()
      const lista: Guardado[] = await r.json()
      if (vivo.current) setGuardados(lista)
    } catch {
      if (vivo.current) setFalloLista(true)
    }
  }

  useEffect(() => {
    vivo.current = true
    cargar()
    return () => {
      vivo.current = false
    }
  }, [simbolo])

  async function generar() {
    const desde = Date.now()
    setEstado({ tipo: "trabajando", trabajo: null, desde })
    try {
      let r = await fetch(`/api/informes/${encodeURIComponent(simbolo)}`, { method: "POST", headers: CABECERAS })
      let datos = await r.json()
      if (!r.ok) return setEstado({ tipo: "error", titulo: "No se ha podido empezar", mensaje: String(datos.detail) })
      let t: Trabajo = datos
      while (vivo.current && ["datos", "redactando", "comprobando"].includes(t.fase)) {
        setEstado({ tipo: "trabajando", trabajo: t, desde })
        await espera(1500)
        r = await fetch(`/api/trabajos/${t.id}`)
        datos = await r.json()
        if (!r.ok) return setEstado({ tipo: "error", titulo: "No se ha podido terminar", mensaje: String(datos.detail) })
        t = datos
      }
      if (!vivo.current) return
      if (t.fase === "error")
        return setEstado({
          tipo: "error",
          titulo:
            t.motivo === "sesion" ? "Falta iniciar sesión en Claude" : t.motivo === "cupo" ? "Sin cupo por ahora" : "No se ha podido escribir",
          mensaje: t.mensaje ?? "Vuelve a intentarlo.",
        })
      if (t.fase === "listo") {
        setElegido(t.informe)
        await cargar()
      }
      setEstado({ tipo: "quieto" })
    } catch {
      if (vivo.current) setEstado({ tipo: "error", titulo: "No se ha podido escribir", mensaje: SIN_RESPUESTA })
    }
  }

  if (estado.tipo === "trabajando") return <Progreso trabajo={estado.trabajo} desde={estado.desde} />

  const actual = guardados?.find((g) => g.id === elegido) ?? guardados?.[0]

  return (
    <div className="flex flex-col gap-4">
      {estado.tipo === "error" && (
        <div role="alert" className="rounded-md border bg-card px-4 py-3 text-sm">
          <span className="mb-1 block font-medium">{estado.titulo}</span>
          <span className="text-muted-foreground">{estado.mensaje}</span>
        </div>
      )}
      {falloLista ? (
        <Vacio>
          No se han podido leer los informes guardados. {SIN_RESPUESTA}
          <span className="mt-3 block"><Button variant="outline" onClick={cargar}>Reintentar</Button></span>
        </Vacio>
      ) : guardados === null ? (
        <Vacio icono={<LoaderCircle className="size-6 animate-spin" />}>Buscando informes guardados…</Vacio>
      ) : !actual ? (
        <Vacio icono={<FileText className="size-6" />}>
          Todavía no hay ningún informe de {simbolo}. Claude lo escribirá con el precio, los indicadores y los
          fundamentales que ves en las otras pestañas. Suele tardar un rato y gasta de tu límite de uso de Claude.
          <span className="mt-4 block"><Button onClick={generar}>Generar informe</Button></span>
        </Vacio>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            {guardados.length > 1 && (
              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                Informes guardados
                <select
                  value={actual.id}
                  onChange={(e) => setElegido(Number(e.target.value))}
                  className="h-9 rounded-md border bg-card px-2 text-sm text-foreground"
                >
                  {guardados.map((g) => (
                    <option key={g.id} value={g.id}>{f.fechaHora(g.creado)}</option>
                  ))}
                </select>
              </label>
            )}
            <Button variant="outline" onClick={generar}>Generar uno nuevo</Button>
          </div>
          <Documento informe={actual} />
        </>
      )}
    </div>
  )
}

const FASES = [
  ["datos", "Reuniendo precio y fundamentales"],
  ["redactando", "Claude está escribiendo el informe"],
  ["comprobando", "Comprobando las cifras y guardando"],
] as const

function Progreso({ trabajo, desde }: { trabajo: Trabajo | null; desde: number }) {
  const [ahora, setAhora] = useState(Date.now)
  const [cancelando, setCancelando] = useState(false)
  useEffect(() => {
    const t = setInterval(() => setAhora(Date.now()), 1000)
    return () => clearInterval(t)
  }, [])
  const i = FASES.findIndex(([id]) => id === (trabajo?.fase ?? "datos"))
  const s = Math.max(0, Math.floor((ahora - desde) / 1000))

  async function cancelar() {
    if (!trabajo) return
    setCancelando(true)
    try {
      await fetch(`/api/trabajos/${trabajo.id}`, { method: "DELETE", headers: CABECERAS })
    } catch {
      setCancelando(false)
    }
  }

  return (
    <div role="status" className="rounded-md border bg-card px-4 py-5">
      <ol className="flex flex-col gap-2 text-sm">
        {FASES.map(([id, nombre], k) => (
          <li key={id} className={cn("flex items-center gap-2", k > i && "text-muted-foreground")}>
            {k < i ? <Check className="size-4" /> : k === i ? <LoaderCircle className="size-4 animate-spin" /> : <span className="size-4" />}
            {nombre}
          </li>
        ))}
      </ol>
      <div className="mt-4 flex items-center justify-between">
        <span className="text-xs text-muted-foreground">
          Llevamos {Math.floor(s / 60)}:{String(s % 60).padStart(2, "0")}. Se para solo a los 5 minutos.
        </span>
        <Button variant="outline" onClick={cancelar} disabled={!trabajo || cancelando}>
          {cancelando ? "Cancelando…" : "Cancelar"}
        </Button>
      </div>
    </div>
  )
}

function Documento({ informe }: { informe: Guardado }) {
  const t = informe.texto
  return (
    <article className="flex max-w-3xl flex-col gap-4">
      <div className="text-[11px] text-muted-foreground">
        Escrito por Claude el {f.fechaHora(informe.creado)}, con la acción a {f.dinero(informe.precio, informe.moneda)}.
        Es una ayuda para pensar, no una recomendación.
      </div>
      {informe.cifras_dudosas.length > 0 && (
        <div role="alert" className="flex gap-2 rounded-md border bg-card px-4 py-3 text-sm">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" />
          <span>
            <span className="font-medium">No te fíes de estas cifras sin comprobarlas:</span>{" "}
            <span className="tabular-nums">{informe.cifras_dudosas.join(" · ")}</span>. Aparecen en el texto y la app no
            las encuentra en los datos.
          </span>
        </div>
      )}
      <Apartado titulo="Resumen">
        <div className="mb-3 flex flex-wrap gap-x-8 gap-y-2">
          <div>
            <div className="text-xs text-muted-foreground">Puntuación<Ayuda id="puntuacion" nombre="puntuación" /></div>
            <div className="text-2xl font-semibold tabular-nums">{t.puntuacion}<span className="text-sm font-normal text-muted-foreground"> de 100</span></div>
          </div>
          <div>
            <div className="text-xs text-muted-foreground">Confianza<Ayuda id="confianza" nombre="confianza" /></div>
            <div className="text-2xl font-semibold capitalize">{t.confianza}</div>
          </div>
        </div>
        <ul className="flex flex-col gap-1.5">
          {t.resumen.map((x, i) => <li key={i}>{x}</li>)}
        </ul>
      </Apartado>
      <Apartado titulo="La empresa"><Parrafos texto={t.empresa} /></Apartado>
      <Apartado titulo="Fundamentales"><Contenido seccion={t.fundamentales} /></Apartado>
      <Apartado titulo="Valoración"><Contenido seccion={t.valoracion} /></Apartado>
      {informe.analistas && (
        <section>
          <h3 className="mb-2 text-xs font-semibold">Analistas (datos de cuando se escribió el informe)</h3>
          <PanelAnalistas datos={informe.analistas} />
        </section>
      )}
      {informe.competidores && (
        <section>
          <h3 className="mb-2 text-xs font-semibold">Competidores (datos de cuando se escribió el informe)</h3>
          <PanelCompetidores datos={informe.competidores} />
        </section>
      )}
      <Apartado titulo="Técnico semanal" ayuda="semanal"><Contenido seccion={t.tecnico_semanal} /></Apartado>
      <Apartado titulo="Técnico diario" ayuda="diario"><Contenido seccion={t.tecnico_diario} /></Apartado>
      <Apartado titulo="Catalizadores" ayuda="catalizador"><Contenido seccion={t.catalizadores} /></Apartado>
      {informe.noticias && (
        <section>
          <h3 className="mb-2 text-xs font-semibold">Noticias y hechos oficiales (de cuando se escribió el informe)</h3>
          <PanelNoticias datos={informe.noticias} />
        </section>
      )}
      <Apartado titulo="A favor"><Parrafos texto={t.a_favor} /></Apartado>
      <Apartado titulo="En contra"><Parrafos texto={t.en_contra} /></Apartado>
      <Apartado titulo="Riesgos" ayuda="riesgo">
        <ul className="flex flex-col gap-3">
          {t.riesgos.map((r, i) => (
            <li key={i}>
              <span className="mr-2 inline-block rounded border px-1.5 py-px text-[11px] text-muted-foreground">Gravedad {r.gravedad}</span>
              <span className="font-medium">{r.titulo}</span>
              <p className="mt-1 text-muted-foreground">{r.explicacion}</p>
            </li>
          ))}
        </ul>
      </Apartado>
      <Apartado titulo="Escenarios" ayuda="escenarios">
        <p className="mb-3 text-xs text-muted-foreground">Las probabilidades son una estimación de la IA y no están comprobadas.</p>
        <div className="flex flex-col gap-4">
          {t.escenarios.map((e) => (
            <div key={e.plazo}>
              <h4 className="mb-1 text-xs font-semibold">A {e.plazo}</h4>
              <dl className="divide-y rounded-md border">
                {([["Bajista", e.bajista], ["Base", e.base], ["Alcista", e.alcista]] as const).map(([nombre, c]) => (
                  <div key={nombre} className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 px-3 py-2 md:grid-cols-[5rem_1fr_3.5rem]">
                    <dt className="font-medium">{nombre}</dt>
                    <dd className="text-right font-medium tabular-nums md:order-last">{c.probabilidad} %</dd>
                    <dd className="col-span-2 text-muted-foreground md:col-span-1">{c.explicacion}</dd>
                  </div>
                ))}
              </dl>
            </div>
          ))}
        </div>
      </Apartado>
      <Apartado titulo="Cuándo la idea deja de valer" ayuda="invalidacion"><Parrafos texto={t.invalidacion} /></Apartado>
      <Apartado titulo="Fuentes y datos que faltan">
        <h4 className="mb-1 text-xs font-semibold">Fuentes</h4>
        <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
          {informe.fuentes.map((x, i) => <li key={i}>{x}</li>)}
        </ul>
        {t.datos_que_faltan.length > 0 && (
          <>
            <h4 className="mb-1 mt-3 text-xs font-semibold">Falta</h4>
            <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
              {t.datos_que_faltan.map((x, i) => <li key={i}>{x}</li>)}
            </ul>
          </>
        )}
      </Apartado>
    </article>
  )
}

function Apartado({ titulo, ayuda, children }: { titulo: string; ayuda?: string; children: React.ReactNode }) {
  return (
    <section className="rounded-md border bg-card">
      <h3 className="border-b px-4 py-2 text-xs font-semibold">
        {titulo}
        {ayuda && <Ayuda id={ayuda} nombre={titulo} />}
      </h3>
      <div className="px-4 py-3 text-sm leading-relaxed">{children}</div>
    </section>
  )
}

function Contenido({ seccion }: { seccion: Seccion }) {
  // Los informes antiguos guardaron un texto corrido: se parte en frases para mostrarlo también como lista.
  const lectura = typeof seccion === "string" ? null : seccion.lectura
  const puntos =
    typeof seccion === "string"
      ? seccion.split(/\n+|(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ¿¡0-9+\-−])/).map((t) => t.trim()).filter(Boolean).map((texto) => ({ etiqueta: "", texto }))
      : seccion.puntos
  return (
    <div className="flex flex-col gap-3">
      {lectura && <p className="font-medium">{lectura}</p>}
      <ul className="list-disc space-y-1.5 pl-5 marker:text-muted-foreground">
        {puntos.map((p, i) => (
          <li key={i}>
            {p.etiqueta && <span className="font-medium">{p.etiqueta}: </span>}
            <span className={p.etiqueta ? "text-muted-foreground" : ""}>{p.texto}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function Parrafos({ texto }: { texto: string }) {
  return (
    <div className="flex flex-col gap-2">
      {texto.split(/\n+/).filter(Boolean).map((p, i) => <p key={i}>{p}</p>)}
    </div>
  )
}

function Vacio({ icono, children }: { icono?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-md border border-dashed px-6 py-12 text-center text-muted-foreground">
      {icono}
      <p className="max-w-md">{children}</p>
    </div>
  )
}
