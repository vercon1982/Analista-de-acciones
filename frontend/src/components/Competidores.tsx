import { ArrowDown, ArrowUp, LoaderCircle, Minus, RotateCcw, X } from "lucide-react"
import { useCallback, useEffect, useState } from "react"

import { Aviso } from "@/components/Analistas"
import { Ayuda } from "@/components/Aprender"
import { Buscador } from "@/components/Buscador"
import { Button } from "@/components/ui/button"
import * as f from "@/lib/formato"
import { cn } from "@/lib/utils"

type Metrica = "per" | "margen_operativo" | "margen_neto" | "crecimiento_ventas" | "deuda_capital" | "roe" | "sube_3m" | "sube_1a"
type Posicion = "encima" | "debajo" | "igual" | null

export type FilaCompetidor = {
  simbolo: string
  nombre: string | null
  error: string | null
  moneda?: string | null
  capitalizacion?: number | null
  con_perdidas?: boolean
} & Partial<Record<Metrica, number | null>>

export type DatosCompetidores = {
  simbolo: string
  industria: string | null
  origen: "tuyo" | "propuesto"
  empresa: FilaCompetidor
  competidores: FilaCompetidor[]
  descartadas: { simbolo: string; nombre: string | null }[]
  comparables: number
  medianas: Record<Metrica, number | null>
  posicion: Record<Metrica, Posicion>
  financiera: boolean
  fuente: string
  consultado: string
}

const uno = new Intl.NumberFormat("es-ES", { minimumFractionDigits: 1, maximumFractionDigits: 1, useGrouping: "always" } as unknown as Intl.NumberFormatOptions)
const entero = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 0 })

// Con signo y un decimal; el signo menos es el matemático (−), como en el resto de la app.
const conSigno1 = (x: number) => `${x > 0.04 ? "+" : x < -0.04 ? "−" : ""}${uno.format(Math.abs(x))} %`

const sinDato = (x: number | null | undefined) => x === null || x === undefined

const COLUMNAS: { clave: Metrica; titulo: string; ayuda: string; formato: (x: number) => string }[] = [
  { clave: "per", titulo: "PER", ayuda: "per", formato: (x) => uno.format(x) },
  { clave: "margen_operativo", titulo: "Margen operativo", ayuda: "margen-operativo", formato: (x) => `${uno.format(x)} %` },
  { clave: "margen_neto", titulo: "Margen neto", ayuda: "margen-neto", formato: (x) => `${uno.format(x)} %` },
  { clave: "crecimiento_ventas", titulo: "Ventas (último año)", ayuda: "crecimiento", formato: conSigno1 },
  { clave: "deuda_capital", titulo: "Deuda / capital", ayuda: "deuda-capital", formato: (x) => `${uno.format(x)} %` },
  { clave: "roe", titulo: "ROE", ayuda: "roe", formato: (x) => `${uno.format(x)} %` },
  { clave: "sube_3m", titulo: "Precio 3 meses", ayuda: "variacion-precio", formato: conSigno1 },
  { clave: "sube_1a", titulo: "Precio 1 año", ayuda: "variacion-precio", formato: conSigno1 },
]

function valor(fila: FilaCompetidor, c: (typeof COLUMNAS)[number]) {
  const x = fila[c.clave]
  if (sinDato(x)) return c.clave === "per" && fila.con_perdidas ? "Pérdidas" : f.SIN_DATO
  return c.formato(x as number)
}

function capitalizacion(fila: FilaCompetidor) {
  if (sinDato(fila.capitalizacion)) return f.SIN_DATO
  return `${entero.format((fila.capitalizacion as number) / 1e6)} M ${fila.moneda ?? ""}`.trim()
}

type Estado =
  | { tipo: "cargando" }
  | { tipo: "error"; mensaje: string; sinCupo: boolean }
  | { tipo: "ok"; datos: DatosCompetidores }

async function respuesta(r: Response): Promise<{ datos?: DatosCompetidores; mensaje?: string; sinCupo: boolean }> {
  const cuerpo = await r.json().catch(() => null)
  if (r.ok) return { datos: cuerpo, sinCupo: false }
  const mensaje = typeof cuerpo?.detail === "string" ? cuerpo.detail : "No se ha podido hacer la consulta."
  return { mensaje, sinCupo: r.status === 429 }
}

export function Competidores({ simbolo }: { simbolo: string }) {
  const [estado, setEstado] = useState<Estado>({ tipo: "cargando" })
  const [intento, setIntento] = useState(0)
  const [guardando, setGuardando] = useState(false)
  const [fallo, setFallo] = useState<string | null>(null)
  const reintentar = useCallback(() => setIntento((n) => n + 1), [])

  useEffect(() => {
    const ctrl = new AbortController()
    setEstado({ tipo: "cargando" })
    fetch(`/api/competidores/${encodeURIComponent(simbolo)}`, {
      signal: AbortSignal.any([ctrl.signal, AbortSignal.timeout(90000)]),
    })
      .then(async (r) => {
        const res = await respuesta(r)
        setEstado(res.datos ? { tipo: "ok", datos: res.datos } : { tipo: "error", mensaje: res.mensaje!, sinCupo: res.sinCupo })
      })
      .catch(() => {
        if (!ctrl.signal.aborted)
          setEstado({
            tipo: "error",
            sinCupo: false,
            mensaje: "No ha llegado respuesta. Comprueba que la ventana de Iniciar.bat sigue abierta y tu conexión.",
          })
      })
    return () => ctrl.abort()
  }, [simbolo, intento])

  async function cambiar(metodo: "PUT" | "DELETE", miembros?: string[]) {
    setGuardando(true)
    setFallo(null)
    try {
      const r = await fetch(`/api/competidores/${encodeURIComponent(simbolo)}`, {
        method: metodo,
        headers: { "X-Radar": "1", ...(miembros ? { "Content-Type": "application/json" } : {}) },
        body: miembros ? JSON.stringify({ miembros }) : undefined,
        signal: AbortSignal.timeout(90000),
      })
      const res = await respuesta(r)
      if (res.datos) setEstado({ tipo: "ok", datos: res.datos })
      else setFallo(res.mensaje ?? "No se ha podido guardar.")
    } catch {
      setFallo("No ha llegado respuesta al guardar la lista.")
    } finally {
      setGuardando(false)
    }
  }

  if (estado.tipo === "cargando")
    return <Aviso icono={<LoaderCircle className="size-6 animate-spin" />}>Comparando con empresas parecidas… puede tardar unos segundos.</Aviso>
  if (estado.tipo === "error")
    return (
      <Aviso>
        <span className="mb-1 block font-medium text-foreground">
          {estado.sinCupo ? "Sin cupo por ahora" : "No se ha podido mostrar"}
        </span>
        {estado.mensaje}
        <span className="mt-3 block"><Button variant="outline" onClick={reintentar}>Reintentar</Button></span>
      </Aviso>
    )
  const datos = estado.datos
  const miembros = datos.competidores.map((c) => c.simbolo)
  return (
    <div className="flex flex-col gap-4">
      <Editor
        datos={datos}
        guardando={guardando}
        fallo={fallo}
        onQuitar={(s) => cambiar("PUT", miembros.filter((m) => m !== s))}
        onAnadir={(s) => {
          const codigo = s.trim().toUpperCase()
          if (codigo === simbolo) return setFallo("Esa es la propia acción: elige otra para compararla.")
          if (miembros.includes(codigo)) return setFallo(`${codigo} ya está en la lista.`)
          cambiar("PUT", [...miembros, codigo])
        }}
        onRestaurar={() => cambiar("DELETE")}
      />
      <PanelCompetidores datos={datos} />
    </div>
  )
}

function Editor({
  datos,
  guardando,
  fallo,
  onQuitar,
  onAnadir,
  onRestaurar,
}: {
  datos: DatosCompetidores
  guardando: boolean
  fallo: string | null
  onQuitar: (s: string) => void
  onAnadir: (s: string) => void
  onRestaurar: () => void
}) {
  return (
    <section className="flex flex-col gap-3 rounded-md border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold">
          Empresas con las que se compara
          <Ayuda id="competidores" nombre="comparación con otras empresas" />
        </h3>
        {datos.origen === "tuyo" && (
          <Button variant="outline" disabled={guardando} onClick={onRestaurar}>
            <RotateCcw className="size-3.5" /> Volver a la propuesta de Yahoo
          </Button>
        )}
      </div>
      <p className="text-xs text-muted-foreground">
        {datos.origen === "tuyo"
          ? "Lista elegida por ti."
          : "Lista propuesta por Yahoo: las mayores empresas de la misma industria y de un tamaño parecido. No siempre son competidores directos, así que cámbiala si hace falta."}
      </p>
      <ul className="flex flex-wrap gap-2">
        {datos.competidores.length === 0 && (
          <li className="text-xs text-muted-foreground">Ninguna todavía. Añade empresas con el buscador.</li>
        )}
        {datos.competidores.map((c) => (
          <li key={c.simbolo} className={cn("flex items-center gap-1 rounded-md border py-0.5 pl-2 pr-0.5 text-xs", c.error && "border-dashed")}>
            <span>{c.nombre ?? c.simbolo} <span className="text-muted-foreground">({c.simbolo})</span></span>
            <button
              type="button"
              disabled={guardando}
              onClick={() => onQuitar(c.simbolo)}
              aria-label={`Quitar ${c.nombre ?? c.simbolo} de la lista`}
              className="inline-flex size-6 items-center justify-center rounded-md text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
            >
              <X className="size-3.5" />
            </button>
          </li>
        ))}
      </ul>
      {datos.descartadas.length > 0 && (
        <p className="text-xs text-muted-foreground">
          Yahoo proponía también {datos.descartadas.map((d) => d.nombre ?? d.simbolo).join(", ")}, pero su tamaño es muy distinto
          (más de 50 veces mayor o menor) y compararlas engañaría. Si quieres, añádelas tú.
        </p>
      )}
      <Buscador onElegir={onAnadir} boton="Añadir" vaciar ocupado={guardando} />
      {guardando && <p className="text-xs text-muted-foreground">Guardando y volviendo a comparar…</p>}
      {fallo && <p role="alert" className="text-xs text-baja">{fallo}</p>}
    </section>
  )
}

export function PanelCompetidores({ datos }: { datos: DatosCompetidores }) {
  const [ahora] = useState(Date.now)
  const filas = datos.competidores
  const hayMediana = datos.comparables >= 2
  return (
    <div className="flex flex-col gap-4">
      {datos.comparables === 0 && (
        <Aviso>
          No hay empresas con cifras para comparar. {datos.origen === "propuesto" ? "Yahoo no ha propuesto ninguna de un tamaño parecido; añade tú las que quieras." : "Revisa la lista."}
        </Aviso>
      )}
      {datos.comparables === 1 && (
        <p className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
          Con una sola empresa no se calcula la mediana. Añade al menos otra para poder comparar.
        </p>
      )}
      {datos.financiera && (
        <p className="rounded-md border border-dashed px-3 py-2 text-xs text-muted-foreground">
          Es un banco o una financiera: sus márgenes, su deuda y su ROE no se leen igual que en otras empresas.
        </p>
      )}
      {(datos.comparables > 0 || filas.length > 0) && (
        <>
          <Tabla datos={datos} hayMediana={hayMediana} />
          <Tarjetas datos={datos} hayMediana={hayMediana} />
        </>
      )}
      <p className="text-[11px] text-muted-foreground">
        Fuente: {datos.fuente}. Consultado {f.antiguedad(datos.consultado, ahora)}. La mediana es el valor del medio y no
        cuenta la propia empresa; hacen falta al menos 2 empresas. Comparar con una lista distinta da conclusiones distintas.
      </p>
    </div>
  )
}

function Flecha({ pos }: { pos: Posicion }) {
  if (!pos) return <span className="text-muted-foreground">{f.SIN_DATO}</span>
  const Icono = pos === "encima" ? ArrowUp : pos === "debajo" ? ArrowDown : Minus
  return (
    <span className="inline-flex items-center gap-0.5 text-muted-foreground">
      <Icono className="size-3.5" />
      {pos === "encima" ? "Más alto" : pos === "debajo" ? "Más bajo" : "Igual"}
    </span>
  )
}

function Nombre({ fila, propia }: { fila: FilaCompetidor; propia?: boolean }) {
  return (
    <div>
      <div className={cn("truncate", propia && "font-semibold")}>{fila.nombre ?? fila.simbolo}</div>
      <div className="text-[11px] text-muted-foreground">
        {fila.simbolo}
        {propia && " · esta acción"}
      </div>
    </div>
  )
}

function Tabla({ datos, hayMediana }: { datos: DatosCompetidores; hayMediana: boolean }) {
  const todas = [datos.empresa, ...datos.competidores]
  return (
    <div className="hidden overflow-x-auto md:block">
      <table className="w-full min-w-[44rem] border-collapse text-sm">
        <thead>
          <tr className="border-b text-xs text-muted-foreground">
            <th scope="col" className="py-1.5 pr-3 text-left font-normal">Empresa</th>
            <th scope="col" className="px-1.5 py-1.5 text-right font-normal">Valor en bolsa<Ayuda id="capitalizacion" nombre="valor en bolsa" /></th>
            {COLUMNAS.map((c) => (
              <th key={c.clave} scope="col" className="px-1.5 py-1.5 text-right font-normal">
                {c.titulo}<Ayuda id={c.ayuda} nombre={c.titulo} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="tabular-nums">
          {todas.map((fila, i) => (
            <tr key={fila.simbolo} className={cn("border-b", i === 0 && "bg-accent/40")}>
              <th scope="row" className="max-w-[14rem] py-1.5 pr-3 text-left font-normal"><Nombre fila={fila} propia={i === 0} /></th>
              {fila.error ? (
                <td colSpan={COLUMNAS.length + 1} className="px-1.5 py-1.5 text-right text-xs text-muted-foreground">{fila.error}</td>
              ) : (
                <>
                  <td className="whitespace-nowrap px-1.5 py-1.5 text-right">{capitalizacion(fila)}</td>
                  {COLUMNAS.map((c) => <td key={c.clave} className="whitespace-nowrap px-1.5 py-1.5 text-right">{valor(fila, c)}</td>)}
                </>
              )}
            </tr>
          ))}
          <tr className="border-b font-medium">
            <th scope="row" className="py-1.5 pr-3 text-left font-medium">Mediana del grupo</th>
            <td className="px-1.5 py-1.5" />
            {COLUMNAS.map((c) => (
              <td key={c.clave} className="whitespace-nowrap px-1.5 py-1.5 text-right">
                {hayMediana && datos.medianas[c.clave] !== null ? c.formato(datos.medianas[c.clave] as number) : f.SIN_DATO}
              </td>
            ))}
          </tr>
          <tr>
            <th scope="row" className="py-1.5 pr-3 text-left font-normal text-muted-foreground">Esta acción frente a la mediana</th>
            <td className="px-1.5 py-1.5" />
            {COLUMNAS.map((c) => <td key={c.clave} className="whitespace-nowrap px-1.5 py-1.5 text-right text-xs"><Flecha pos={hayMediana ? datos.posicion[c.clave] : null} /></td>)}
          </tr>
        </tbody>
      </table>
    </div>
  )
}

function Tarjetas({ datos, hayMediana }: { datos: DatosCompetidores; hayMediana: boolean }) {
  const todas = [datos.empresa, ...datos.competidores]
  return (
    <ul className="flex flex-col gap-3 md:hidden">
      {todas.map((fila, i) => (
        <li key={fila.simbolo} className={cn("rounded-md border p-3", i === 0 && "bg-accent/40")}>
          <Nombre fila={fila} propia={i === 0} />
          {fila.error ? (
            <p className="mt-2 text-xs text-muted-foreground">{fila.error}</p>
          ) : (
            <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm tabular-nums">
              <Dato titulo="Valor en bolsa" texto={capitalizacion(fila)} />
              {COLUMNAS.map((c) => (
                <Dato
                  key={c.clave}
                  titulo={c.titulo}
                  texto={valor(fila, c)}
                  pos={i === 0 && hayMediana ? datos.posicion[c.clave] : undefined}
                />
              ))}
            </dl>
          )}
        </li>
      ))}
      <li className="rounded-md border border-dashed p-3">
        <div className="font-medium">Mediana del grupo</div>
        <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5 text-sm tabular-nums">
          {COLUMNAS.map((c) => (
            <Dato
              key={c.clave}
              titulo={c.titulo}
              texto={hayMediana && datos.medianas[c.clave] !== null ? c.formato(datos.medianas[c.clave] as number) : f.SIN_DATO}
            />
          ))}
        </dl>
      </li>
    </ul>
  )
}

function Dato({ titulo, texto, pos }: { titulo: string; texto: string; pos?: Posicion }) {
  return (
    <div>
      <dt className="text-[11px] text-muted-foreground">{titulo}</dt>
      <dd>
        {texto}
        {pos !== undefined && pos !== null && <span className="ml-1.5 text-[11px]"><Flecha pos={pos} /></span>}
      </dd>
    </div>
  )
}
