import { LoaderCircle, Radar as IconoRadar, TriangleAlert } from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"

import { Ayuda } from "@/components/Aprender"
import { MarcaLista } from "@/components/MarcaLista"
import { Button } from "@/components/ui/button"
import * as f from "@/lib/formato"
import { type MapaLista, useMiLista } from "@/lib/milista"

type Detalle = { etiqueta: string; puntos: number; maximo: number; texto: string }
type ParteNota = { puntos: number; maximo: number; detalle: Detalle[] }
type Partes = Record<"tecnico" | "catalizador" | "fundamental" | "sector_mercado", ParteNota>

type Resultado = {
  simbolo: string
  nombre: string
  sector: string | null
  moneda: string | null
  capitalizacion: number | null
  precio: number
  nota: number
  horizonte: string
  partes: Partes
  senales: { tipo: string; texto: string }[]
  invalida: { nivel: number; motivo: string }
  fecha_resultados: string | null
  resultados_estimados: boolean | null
  datos_que_faltan: string[]
}

type Mercado = "us" | "es"

type Busqueda = {
  id: number
  mercado?: Mercado
  nombre_mercado?: string
  indice?: string
  creado: string
  universo: number
  pasan_filtro: number
  apartadas: { simbolo: string; nombre: string | null; fecha_resultados: string }[]
  n_apartadas: number
  preseleccionadas: number
  con_fuerza_relativa: number
  analizadas: number
  con_senal: number
  nota_minima: number
  fuente: string
  aviso: string | null
  resultados: Resultado[]
}

type Trabajo = {
  id: string
  fase: "universo" | "historiales" | "analisis" | "listo" | "error" | "cancelado"
  hechas: number
  total: number
  mensaje: string | null
  motivo: string | null
  busqueda: number | null
  segundos: number
}

type Estado =
  | { tipo: "cargando" }
  | { tipo: "reposo"; busqueda: Busqueda | null; aviso?: string }
  | { tipo: "buscando"; trabajo: Trabajo }
  | { tipo: "error"; mensaje: string; sinCupo: boolean; busqueda: Busqueda | null }

const NOMBRES_PARTE: { clave: keyof Partes; nombre: string }[] = [
  { clave: "tecnico", nombre: "Técnico" },
  { clave: "catalizador", nombre: "Catalizador" },
  { clave: "fundamental", nombre: "Fundamental" },
  { clave: "sector_mercado", nombre: "Sector y mercado" },
]

const CABECERA = { "X-Radar": "1" }
const entero = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 0 })
const puntos = new Intl.NumberFormat("es-ES", { maximumFractionDigits: 1 })

const NOMBRE_MERCADO: Record<Mercado, string> = { us: "EE. UU.", es: "España" }

async function pedirUltima(mercado: Mercado, signal: AbortSignal): Promise<Busqueda | null> {
  const r = await fetch(`/api/radar/ultima?mercado=${mercado}`, { signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]) })
  if (!r.ok) throw new Error("ultima")
  return r.json()
}

/** Radar de EE. UU. y de España. Los dos siguen montados para que una búsqueda en marcha no se pierda al cambiar de pestaña. */
export function Radar() {
  const [mercado, setMercado] = useState<Mercado>("us")
  return (
    <div className="flex flex-col gap-4">
      <div role="tablist" aria-label="Mercado del Radar" className="flex gap-1 border-b">
        {(["us", "es"] as const).map((m) => (
          <button
            key={m}
            role="tab"
            aria-selected={mercado === m}
            onClick={() => setMercado(m)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring ${
              mercado === m ? "border-primary font-medium" : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            {NOMBRE_MERCADO[m]}
          </button>
        ))}
      </div>
      <div hidden={mercado !== "us"}><RadarMercado mercado="us" /></div>
      <div hidden={mercado !== "es"}><RadarMercado mercado="es" /></div>
    </div>
  )
}

function RadarMercado({ mercado }: { mercado: Mercado }) {
  const [estado, setEstado] = useState<Estado>({ tipo: "cargando" })
  const ultima = useRef<Busqueda | null>(null)
  const sondeo = useRef<number | undefined>(undefined)
  const vivo = useRef(true)

  const cargarUltima = useCallback(async (aviso?: string) => {
    try {
      const b = await pedirUltima(mercado, new AbortController().signal)
      ultima.current = b
      if (vivo.current) setEstado({ tipo: "reposo", busqueda: b, aviso })
    } catch {
      if (vivo.current)
        setEstado({
          tipo: "error",
          sinCupo: false,
          busqueda: ultima.current,
          mensaje: "No se ha podido leer la última búsqueda. Comprueba que la ventana de Iniciar.bat sigue abierta.",
        })
    }
  }, [mercado])

  const vigilar = useCallback(
    (id: string) => {
      clearInterval(sondeo.current)
      sondeo.current = window.setInterval(async () => {
        try {
          const r = await fetch(`/api/radar/trabajos/${id}`, { signal: AbortSignal.timeout(10000) })
          if (!r.ok) {
            clearInterval(sondeo.current)
            return void cargarUltima("La búsqueda ya no está en marcha.")
          }
          const t: Trabajo = await r.json()
          if (!vivo.current) return
          if (t.fase === "listo") {
            clearInterval(sondeo.current)
            await cargarUltima()
          } else if (t.fase === "cancelado") {
            clearInterval(sondeo.current)
            await cargarUltima("Búsqueda cancelada.")
          } else if (t.fase === "error") {
            clearInterval(sondeo.current)
            setEstado({ tipo: "error", mensaje: t.mensaje ?? "La búsqueda ha fallado.", sinCupo: t.motivo === "cupo", busqueda: ultima.current })
          } else setEstado({ tipo: "buscando", trabajo: t })
        } catch {
          /* un fallo suelto de red no tumba la búsqueda: se reintenta en el siguiente sondeo */
        }
      }, 1500)
    },
    [cargarUltima],
  )

  useEffect(() => {
    vivo.current = true
    cargarUltima()
    return () => {
      vivo.current = false
      clearInterval(sondeo.current)
    }
  }, [cargarUltima])

  async function buscar() {
    try {
      const r = await fetch(`/api/radar?mercado=${mercado}`, { method: "POST", headers: CABECERA, signal: AbortSignal.timeout(15000) })
      const cuerpo = await r.json()
      if (!r.ok) {
        const mensaje = typeof cuerpo.detail === "string" ? cuerpo.detail : "No se ha podido lanzar la búsqueda."
        return setEstado({ tipo: "error", mensaje, sinCupo: false, busqueda: ultima.current })
      }
      setEstado({ tipo: "buscando", trabajo: cuerpo })
      vigilar(cuerpo.id)
    } catch {
      setEstado({
        tipo: "error",
        sinCupo: false,
        busqueda: ultima.current,
        mensaje: "No ha llegado respuesta. Comprueba que la ventana de Iniciar.bat sigue abierta.",
      })
    }
  }

  async function cancelar(id: string) {
    try {
      await fetch(`/api/radar/trabajos/${id}`, { method: "DELETE", headers: CABECERA, signal: AbortSignal.timeout(10000) })
    } catch {
      /* si no llega, el sondeo seguirá mostrando el estado real */
    }
  }

  if (estado.tipo === "cargando")
    return <Aviso icono={<LoaderCircle className="size-6 animate-spin" />}>Leyendo la última búsqueda…</Aviso>

  const buscando = estado.tipo === "buscando"
  const busqueda = estado.tipo === "buscando" ? ultima.current : estado.busqueda
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={buscar} disabled={buscando}>
          <IconoRadar className="size-4" /> {busqueda ? "Buscar de nuevo" : "Buscar oportunidades"}
        </Button>
        <Ayuda id={mercado === "es" ? "radar-espana" : "radar"} nombre={mercado === "es" ? "Radar de España" : "Radar"} />
        <span className="text-xs text-muted-foreground">
          {mercado === "es"
            ? "Empresas de la Bolsa de Madrid con más de 1.000 M € de valor en bolsa, medidas frente al IBEX 35. Sin datos de compras de directivos. "
            : "Empresas de EE. UU. con más de 1.000 M de valor en bolsa. "}
          No gasta tu límite de Claude y tarda menos de un minuto.
        </span>
      </div>

      {estado.tipo === "buscando" && <Progreso t={estado.trabajo} onCancelar={() => cancelar(estado.trabajo.id)} />}
      {estado.tipo === "error" && (
        <div role="alert" className="flex items-start gap-2 rounded-md border border-dashed px-3 py-3 text-xs text-muted-foreground">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" />
          <span>
            <span className="font-medium text-foreground">{estado.sinCupo ? "Sin cupo por ahora. " : "No se ha podido buscar. "}</span>
            {estado.mensaje}
          </span>
        </div>
      )}
      {estado.tipo === "reposo" && estado.aviso && <p className="text-xs text-muted-foreground">{estado.aviso}</p>}

      {!busqueda && !buscando && (
        <Aviso icono={<IconoRadar className="size-6" />}>
          Todavía no has hecho ninguna búsqueda en {mercado === "es" ? "España." : "EE. UU."} Pulsa «Buscar oportunidades» y la app
          revisará {mercado === "es" ? "las empresas grandes de la Bolsa de Madrid" : "cientos de empresas"} con tus filtros. Salen
          como máximo 5, o ninguna si no hay nada claro.
        </Aviso>
      )}
      {busqueda && <Resultados b={busqueda} apagado={buscando} mercado={mercado} />}
    </div>
  )
}

function Progreso({ t, onCancelar }: { t: Trabajo; onCancelar: () => void }) {
  const texto =
    t.fase === "universo"
      ? "Buscando empresas en Yahoo Finance…"
      : t.fase === "historiales"
        ? `Descargando un año de precios de ${t.total} empresas…`
        : `Analizando a fondo ${Math.min(t.hechas, t.total)} de ${t.total}…`
  return (
    <div role="status" className="flex flex-wrap items-center gap-3 rounded-md border px-3 py-3">
      <LoaderCircle className="size-4 animate-spin text-primary" />
      <span className="text-sm">{texto}</span>
      <span className="text-xs tabular-nums text-muted-foreground">{t.segundos} s</span>
      <Button variant="outline" className="ml-auto" onClick={onCancelar}>Cancelar</Button>
    </div>
  )
}

function Resultados({ b, apagado, mercado }: { b: Busqueda; apagado: boolean; mercado: Mercado }) {
  const [ahora] = useState(Date.now)
  const mapa = useMiLista()
  const indice = b.indice ?? (mercado === "es" ? "IBEX 35" : "S&P 500")
  return (
    <div className={apagado ? "flex flex-col gap-4 opacity-50" : "flex flex-col gap-4"}>
      <section className="rounded-md border p-3 text-xs text-muted-foreground">
        <p className="mb-1 font-medium text-foreground">
          Búsqueda del {f.fechaHora(b.creado)} ({f.antiguedad(b.creado, ahora)})
        </p>
        <p>
          De {entero.format(b.universo)} empresas {mercado === "es" ? "de más de 1.000 M € de la Bolsa de Madrid" : "líquidas de EE. UU."},{" "}
          {entero.format(b.pasan_filtro)} cotizan por encima de sus medias de 50 y 200 sesiones{mercado === "es" && " y negocian más de 2 M € al día"}.
          Se miraron de cerca {b.preseleccionadas}, {b.con_fuerza_relativa} superan al {indice} en 3 meses y {b.analizadas} se
          analizaron a fondo. {b.con_senal} tenían al menos una señal.
        </p>
        {b.n_apartadas > 0 && (
          <p className="mt-1">
            Apartadas por presentar resultados en menos de 5 días ({b.n_apartadas}):{" "}
            {b.apartadas.map((a) => `${a.simbolo} (${f.fecha(a.fecha_resultados)})`).join(", ")}
            {b.n_apartadas > b.apartadas.length && "…"}.
          </p>
        )}
        {mercado === "es" && (
          <p className="mt-1">
            En España no hay fuente de compras de directivos: esa parte de la nota no cuenta y el catalizador se calcula solo con
            resultados y estimaciones. El sector se compara con la mediana de sus compañeras de la Bolsa de Madrid.
          </p>
        )}
        {b.aviso && <p className="mt-1">{b.aviso}</p>}
      </section>

      {b.resultados.length === 0 ? (
        <Aviso>
          Hoy no hay nada claro. {b.con_senal > 0 ? `${b.con_senal} empresas tenían alguna señal, pero ninguna llega a ${b.nota_minima} sobre 100.` : "Ninguna empresa reúne las señales necesarias."}{" "}
          Es mejor no tener nada que forzar una idea.
        </Aviso>
      ) : (
        <ol className="flex flex-col gap-4">
          {b.resultados.map((r, i) => <Tarjeta key={r.simbolo} r={r} puesto={i + 1} mapa={mapa} />)}
        </ol>
      )}

      <p className="text-[11px] text-muted-foreground">
        Fuente: {b.fuente}. Son señales, no promesas: ninguna subida está garantizada. Los filtros y los pesos de la nota son
        puntos de partida sin probar; el Historial dirá con el tiempo si aciertan. Cada búsqueda se guarda sin poder editarse.
      </p>
    </div>
  )
}

function Tarjeta({ r, puesto, mapa }: { r: Resultado; puesto: number; mapa: MapaLista }) {
  return (
    <li className="rounded-md border p-4">
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <div className="text-xs text-muted-foreground">
            {puesto}.º · {r.simbolo}
            {r.sector && ` · ${r.sector}`}
            <span className="ml-2"><MarcaLista simbolo={r.simbolo} mapa={mapa} /></span>
          </div>
          <h3 className="text-base font-semibold">{r.nombre}</h3>
          <div className="text-sm tabular-nums">
            {f.dinero(r.precio, r.moneda)}
            {r.capitalizacion !== null && (
              <span className="ml-3 text-xs text-muted-foreground">Valor en bolsa {entero.format(r.capitalizacion / 1e6)} M {r.moneda === "EUR" ? "€" : r.moneda === "USD" ? "$" : (r.moneda ?? "")}</span>
            )}
          </div>
        </div>
        <div className="text-right">
          <div className="text-xs text-muted-foreground">Nota<Ayuda id="nota-radar" nombre="nota del Radar" /></div>
          <div className="text-2xl font-semibold tabular-nums">
            {r.nota}
            <span className="text-sm font-normal text-muted-foreground"> de 100</span>
          </div>
        </div>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-x-6 gap-y-2 md:grid-cols-4">
        {NOMBRES_PARTE.map(({ clave, nombre }) => <Barra key={clave} nombre={nombre} parte={r.partes[clave]} />)}
      </div>

      <h4 className="mt-4 text-xs font-semibold">Señales a favor</h4>
      <ul className="mt-1 flex list-disc flex-col gap-1 pl-5 text-sm">
        {r.senales.map((s, i) => <li key={i}>{s.texto}</li>)}
      </ul>

      <dl className="mt-3 grid gap-x-6 gap-y-1 text-sm md:grid-cols-2">
        <div>
          <dt className="text-xs text-muted-foreground">Qué la invalida<Ayuda id="invalidacion" nombre="invalidación" /></dt>
          <dd className="tabular-nums">
            Si el precio cierra por debajo de {f.dinero(r.invalida.nivel, r.moneda)} ({r.invalida.motivo}), la idea deja de valer.
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Próximos resultados<Ayuda id="resultados" nombre="resultados" /></dt>
          <dd className="tabular-nums">
            {r.fecha_resultados ? `${f.fecha(r.fecha_resultados)}${r.resultados_estimados ? " (fecha estimada)" : ""}` : f.SIN_DATO}
          </dd>
        </div>
      </dl>
      <p className="mt-2 text-xs text-muted-foreground">Horizonte de la idea: {r.horizonte}.</p>

      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">Ver cómo se ha calculado la nota</summary>
        <div className="mt-2 flex flex-col gap-3">
          {NOMBRES_PARTE.map(({ clave, nombre }) => (
            <div key={clave}>
              <div className="text-xs font-semibold">{nombre}: <span className="tabular-nums">{puntos.format(r.partes[clave].puntos)} de {r.partes[clave].maximo}</span></div>
              <ul className="mt-1 flex flex-col gap-0.5 text-xs text-muted-foreground">
                {r.partes[clave].detalle.map((d, i) => (
                  <li key={i}><span className="text-foreground">{d.etiqueta}</span> ({puntos.format(d.puntos)}/{d.maximo}): {d.texto}</li>
                ))}
              </ul>
            </div>
          ))}
          {r.datos_que_faltan.length > 0 && (
            <p className="text-xs text-muted-foreground">Datos que faltan: {r.datos_que_faltan.join(" · ")}</p>
          )}
        </div>
      </details>

      <div className="mt-3">
        <a
          href={`#informes/${encodeURIComponent(r.simbolo)}`}
          className="inline-flex h-9 items-center rounded-md border px-3 text-sm outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
        >
          Ver análisis de {r.simbolo}
        </a>
      </div>
    </li>
  )
}

function Barra({ nombre, parte }: { nombre: string; parte: ParteNota }) {
  const pct = parte.maximo ? Math.min(100, (parte.puntos / parte.maximo) * 100) : 0
  return (
    <div>
      <div className="flex items-baseline justify-between text-xs">
        <span className="text-muted-foreground">{nombre}</span>
        <span className="tabular-nums">{puntos.format(parte.puntos)} / {parte.maximo}</span>
      </div>
      <div className="mt-1 h-1.5 rounded-full bg-muted" role="img" aria-label={`${nombre}: ${Math.round(pct)} %`}>
        <div className="h-full rounded-full bg-primary" style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

function Aviso({ icono, children }: { icono?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-md border border-dashed px-6 py-12 text-center text-muted-foreground">
      {icono}
      <p className="max-w-lg">{children}</p>
    </div>
  )
}
