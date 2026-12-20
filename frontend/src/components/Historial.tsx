import { CircleCheck, History, LoaderCircle, MoonStar, TriangleAlert } from "lucide-react"
import { useCallback, useEffect, useState } from "react"

import { Ayuda } from "@/components/Aprender"
import { Button } from "@/components/ui/button"
import * as f from "@/lib/formato"

type Plazo =
  | { estado: "medida"; rentabilidad: number; indice: number; exceso: number; acierto: boolean }
  | { estado: "pendiente"; faltan: number }
  | { estado: "sin_datos" }

type Caso = {
  id: number
  simbolo: string
  nombre: string | null
  fecha: string
  nota: number
  precio: number
  moneda: string | null
  tipos: string[]
  invalidada: { sesion: number; fecha: string } | null
  repeticiones: number
  plazos: Record<string, Plazo>
}

type Resumen = {
  medidas: number
  sin_datos: number
  pendientes: number
  faltan_min: number | null
  aciertos: number
  pct_acierto: number | null
  pct_positivas: number | null
  rent_media: number | null
  rent_mediana: number | null
  exceso_medio: number | null
  muestra_pequena: boolean
}

type Grupo = { clave: string; nombre: string; casos: number; plazos: Record<string, Resumen> }

type Tipo = "radar" | "radar_es" | "chicharros"

type Ficha = {
  modo: Tipo
  horizontes: number[]
  indice: string
  etiqueta_tramos: string
  fuente: string
  consultado: string
  muestra_minima: number
  ventana_sesiones: number
  guardadas: number
  repetidas: number
  vacio: boolean
  casos: Caso[]
  resumen: Record<string, Resumen> | null
  por_senal: Grupo[]
  por_nota: Grupo[]
}

type Estado =
  | { tipo: "cargando" }
  | { tipo: "error"; mensaje: string; sinCupo: boolean }
  | { tipo: "listo"; ficha: Ficha }

const DE = { radar: "del Radar de EE. UU.", radar_es: "del Radar de España", chicharros: "de Chicharros" }
const NOMBRE_TIPO: Record<Tipo, string> = { radar: "Radar EE. UU.", radar_es: "Radar España", chicharros: "Chicharros" }
const PLAZO_CASO = 5
const pct = (x: number | null) => (x === null ? f.SIN_DATO : `${f.numero(x).replace(/,00$/, "")} %`)

export function Historial() {
  const [tipo, setTipo] = useState<Tipo>("radar")
  return (
    <div className="flex flex-col gap-4">
      <div role="tablist" aria-label="Qué señales medir" className="flex gap-1 border-b">
        {(["radar", "radar_es", "chicharros"] as const).map((t) => (
          <button
            key={t}
            role="tab"
            aria-selected={tipo === t}
            onClick={() => setTipo(t)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring ${
              tipo === t ? "border-primary font-medium" : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            {NOMBRE_TIPO[t]}
          </button>
        ))}
      </div>
      <Vista key={tipo} tipo={tipo} />
      <BusquedaDiaria />
    </div>
  )
}

type Ejecucion = { creado: string; dia: string; clave: string; resultado: "hecha" | "cerrado" | "ya_hecha" | "error"; senales: number | null; detalle: string | null }
type FichaDiario = { tareas: { clave: string; nombre: string; hora: string; indice: string }[]; ejecuciones: Ejecucion[] }

const RESULTADO = { hecha: "Hecha", cerrado: "Mercado cerrado", ya_hecha: "Ya estaba hecha", error: "Error" }

function BusquedaDiaria() {
  const [d, setD] = useState<FichaDiario | null | "error">(null)
  useEffect(() => {
    const c = new AbortController()
    fetch("/api/diario", { signal: c.signal })
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then(setD)
      .catch(() => !c.signal.aborted && setD("error"))
    return () => c.abort()
  }, [])
  if (d === null) return null
  if (d === "error")
    return <p className="text-xs text-muted-foreground">No se ha podido leer el registro de la búsqueda diaria.</p>
  const nombre = Object.fromEntries(d.tareas.map((t) => [t.clave, t.nombre]))
  return (
    <section aria-label="Búsqueda diaria" className="rounded-md border p-3">
      <h2 className="flex items-center gap-1 text-sm font-semibold">Búsqueda diaria automática<Ayuda id="busqueda-diaria" nombre="búsqueda diaria" /></h2>
      <p className="mt-1 text-xs text-muted-foreground">
        Si la tarea de Windows está instalada, lanza sola estas búsquedas los días de mercado abierto (hora de Madrid, con el PC encendido y la sesión iniciada):{" "}
        {d.tareas.map((t) => `${t.nombre} a las ${t.hora}`).join("; ")}. Aquí se ve qué pasó en cada una.
      </p>
      {d.ejecuciones.length === 0 ? (
        <p className="mt-2 text-sm text-muted-foreground">Todavía no se ha ejecutado ninguna búsqueda automática.</p>
      ) : (
        <ul className="mt-2 flex flex-col divide-y text-sm">
          {d.ejecuciones.slice(0, 12).map((e, i) => (
            <li key={i} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-1.5">
              <span className="w-32 text-xs tabular-nums text-muted-foreground">{f.fechaHora(e.creado)}</span>
              <span className="min-w-28 font-medium">{nombre[e.clave] ?? e.clave}</span>
              <span className="inline-flex items-center gap-1">
                {e.resultado === "error" ? <TriangleAlert className="size-3.5" aria-hidden /> : e.resultado === "cerrado" ? <MoonStar className="size-3.5" aria-hidden /> : <CircleCheck className="size-3.5" aria-hidden />}
                {RESULTADO[e.resultado]}
                {e.resultado === "hecha" && e.senales !== null && <span className="text-muted-foreground">, {e.senales} {e.senales === 1 ? "señal" : "señales"}</span>}
              </span>
              {e.detalle && <span className="basis-full text-xs text-muted-foreground sm:basis-auto">{e.detalle}</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function Vista({ tipo }: { tipo: Tipo }) {
  const [estado, setEstado] = useState<Estado>({ tipo: "cargando" })

  const cargar = useCallback(async (signal?: AbortSignal) => {
    setEstado({ tipo: "cargando" })
    try {
      const r = await fetch(`/api/historial?tipo=${tipo}`, { signal: AbortSignal.any([...(signal ? [signal] : []), AbortSignal.timeout(90000)]) })
      if (!r.ok) {
        const cuerpo = await r.json().catch(() => ({}))
        return setEstado({
          tipo: "error",
          sinCupo: r.status === 429,
          mensaje: typeof cuerpo.detail === "string" ? cuerpo.detail : "No se ha podido calcular el historial.",
        })
      }
      setEstado({ tipo: "listo", ficha: await r.json() })
    } catch (e) {
      if (signal?.aborted) return
      setEstado({ tipo: "error", sinCupo: false, mensaje: e instanceof Error && e.name === "TimeoutError" ? "Yahoo tarda demasiado en responder." : "No ha llegado respuesta. Comprueba que la ventana de Iniciar.bat sigue abierta." })
    }
  }, [tipo])

  useEffect(() => {
    const c = new AbortController()
    cargar(c.signal)
    return () => c.abort()
  }, [cargar])

  if (estado.tipo === "cargando")
    return <Aviso icono={<LoaderCircle className="size-6 animate-spin" />}>Comprobando qué pasó con cada señal…</Aviso>
  if (estado.tipo === "error")
    return (
      <Aviso icono={<TriangleAlert className="size-6" />}>
        <span className="font-medium text-foreground">{estado.sinCupo ? "Sin cupo por ahora. " : "No se ha podido calcular. "}</span>
        {estado.mensaje}
        <span className="mt-3 block"><Button variant="outline" onClick={() => cargar()}>Reintentar</Button></span>
      </Aviso>
    )
  const ficha = estado.ficha
  if (ficha.vacio || !ficha.resumen)
    return (
      <Aviso icono={<History className="size-6" />}>
        {tipo === "radar"
          ? "Todavía no hay señales guardadas. Cada vez que hagas una búsqueda en el Radar de EE. UU. y salga alguna empresa, quedará aquí y se medirá a 5, 20 y 60 sesiones frente al S&P 500."
          : tipo === "radar_es"
          ? "Todavía no hay señales guardadas. Cada vez que hagas una búsqueda en el Radar de España y salga alguna empresa, quedará aquí y se medirá a 5, 20 y 60 sesiones frente al IBEX 35."
          : "Todavía no hay señales guardadas. Cada vez que hagas una búsqueda en Chicharros y salga alguna empresa, quedará aquí y se medirá a 1, 5 y 20 sesiones frente al Russell 2000 (empresas pequeñas de EE. UU.)."}
      </Aviso>
    )
  return <Contenido ficha={ficha} resumen={ficha.resumen} recargar={() => cargar()} />
}

function Contenido({ ficha, resumen, recargar }: { ficha: Ficha; resumen: Record<string, Resumen>; recargar: () => void }) {
  const [ahora] = useState(Date.now)
  const total = ficha.casos.length
  const plazos = ficha.horizontes.map(String)
  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm">
          <span className="font-semibold tabular-nums">{total}</span> {total === 1 ? "caso" : "casos"} {DE[ficha.modo]}
          {ficha.repetidas > 0 && (
            <span className="text-muted-foreground"> ({ficha.guardadas} señales guardadas, {ficha.repetidas} {ficha.repetidas === 1 ? "repetida" : "repetidas"})</span>
          )}
        </p>
        <Ayuda id="historial" nombre="Historial" />
        <Button variant="outline" className="ml-auto" onClick={recargar}>Volver a medir</Button>
      </div>
      <p className="-mt-3 text-xs text-muted-foreground">
        Acierta quien supera al {ficha.indice} en el mismo plazo. Las empresas de las que Yahoo ya no da precios cuentan como fallo.
        Si una empresa vuelve a salir antes de {ficha.ventana_sesiones} sesiones, cuenta como el mismo caso: se mide la primera señal y
        las demás quedan anotadas como repeticiones. Medido {f.antiguedad(ficha.consultado, ahora)}.
      </p>

      <section aria-label="Resumen por plazo">
        <h2 className="mb-2 text-sm font-semibold">Resumen por plazo</h2>
        <TablaResumen filas={[{ nombre: "Todas las señales", plazos: resumen }]} minimo={ficha.muestra_minima} plazos={plazos} indice={ficha.indice} />
      </section>

      {ficha.por_senal.length > 0 && (
        <section aria-label="Por tipo de señal">
          <h2 className="mb-2 text-sm font-semibold">{ficha.modo === "chicharros" ? "Por tipo de catalizador" : "Por tipo de señal"}<Ayuda id="historial-desglose" nombre="desglose" /></h2>
          <TablaResumen filas={ficha.por_senal.map((g) => ({ nombre: `${g.nombre} (${g.casos})`, plazos: g.plazos }))} minimo={ficha.muestra_minima} plazos={plazos} indice={ficha.indice} compacta />
        </section>
      )}
      {ficha.por_nota.length > 0 && (
        <section aria-label="Por tramo de nota">
          <h2 className="mb-2 text-sm font-semibold">{ficha.etiqueta_tramos}</h2>
          <TablaResumen filas={ficha.por_nota.map((g) => ({ nombre: `${g.nombre} (${g.casos})`, plazos: g.plazos }))} minimo={ficha.muestra_minima} plazos={plazos} indice={ficha.indice} compacta />
        </section>
      )}

      <section aria-label="Casos">
        <h2 className="mb-2 text-sm font-semibold">Cada señal</h2>
        <ul className="flex flex-col gap-2">
          {ficha.casos.map((c) => <FilaCaso key={c.id} c={c} plazos={plazos} indice={ficha.indice} />)}
        </ul>
      </section>

      <p className="text-[11px] text-muted-foreground">
        Fuente: {ficha.fuente}. El precio de partida es el cierre del día de la señal. Con pocos casos los porcentajes engañan:
        con menos de {ficha.muestra_minima} medidos en un plazo, se marca como muestra pequeña. Las señales no se pueden editar
        ni borrar; las mediciones se recalculan con los precios de Yahoo cada vez.{ficha.modo === "chicharros" && " Las acciones pequeñas pueden perder la mitad de su valor en un día: una media positiva no quita ese riesgo."}
      </p>
    </div>
  )
}

function TablaResumen({ filas, minimo, plazos: PLAZOS, indice, compacta = false }: { filas: { nombre: string; plazos: Record<string, Resumen> }[]; minimo: number; plazos: string[]; indice: string; compacta?: boolean }) {
  return (
    <div className="overflow-x-auto rounded-md border">
      <table className="w-full min-w-[40rem] text-sm">
        <thead>
          <tr className="border-b text-xs text-muted-foreground">
            <th className="px-3 py-2 text-left font-normal">{compacta ? "" : "Plazo"}</th>
            {compacta
              ? PLAZOS.map((p) => <th key={p} className="px-3 py-2 text-right font-normal">A {p} {p === "1" ? "sesión" : "sesiones"}</th>)
              : ["Medidas", `Superan al ${indice}`, "Positivas", "Rentabilidad media", "Mediana", "Diferencia media"].map((h) => (
                  <th key={h} className="px-3 py-2 text-right font-normal">{h}</th>
                ))}
          </tr>
        </thead>
        <tbody>
          {compacta
            ? filas.map((fila) => (
                <tr key={fila.nombre} className="border-b last:border-0">
                  <td className="px-3 py-2">{fila.nombre}</td>
                  {PLAZOS.map((p) => <td key={p} className="px-3 py-2 text-right tabular-nums"><Celda r={fila.plazos[p]} minimo={minimo} /></td>)}
                </tr>
              ))
            : PLAZOS.map((p) => {
                const r = filas[0].plazos[p]
                return (
                  <tr key={p} className="border-b last:border-0">
                    <td className="px-3 py-2">A {p} {p === "1" ? "sesión" : "sesiones"}</td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {r.medidas}
                      <Pendientes r={r} />
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {pct(r.pct_acierto)}
                      {r.muestra_pequena && r.pct_acierto !== null && <Pequena minimo={minimo} />}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">{pct(r.pct_positivas)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{f.conSigno(r.rent_media, " %")}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{f.conSigno(r.rent_mediana, " %")}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{f.conSigno(r.exceso_medio, " pts")}</td>
                  </tr>
                )
              })}
        </tbody>
      </table>
    </div>
  )
}

function Pendientes({ r }: { r: Resumen }) {
  const partes = []
  if (r.pendientes) partes.push(`${r.pendientes} pendientes${r.faltan_min ? `, la próxima en ${r.faltan_min} ${r.faltan_min === 1 ? "sesión" : "sesiones"}` : ""}`)
  if (r.sin_datos) partes.push(`${r.sin_datos} sin datos`)
  return partes.length ? <span className="block text-[11px] font-normal text-muted-foreground">{partes.join(" · ")}</span> : null
}

function Pequena({ minimo }: { minimo: number }) {
  return <span className="block text-[11px] font-normal text-muted-foreground">muestra pequeña (menos de {minimo})</span>
}

function Celda({ r, minimo }: { r: Resumen; minimo: number }) {
  if (r.pct_acierto === null)
    return <span className="text-muted-foreground">{r.pendientes ? `${r.pendientes} pendientes` : f.SIN_DATO}</span>
  return (
    <>
      {pct(r.pct_acierto)} <span className="text-xs text-muted-foreground">({r.aciertos} de {r.medidas + r.sin_datos})</span>
      {r.muestra_pequena && <Pequena minimo={minimo} />}
    </>
  )
}

function FilaCaso({ c, plazos, indice }: { c: Caso; plazos: string[]; indice: string }) {
  return (
    <li className="rounded-md border p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <div className="min-w-0">
          <span className="font-semibold">{c.simbolo}</span>{" "}
          <span className="text-sm text-muted-foreground">{c.nombre}</span>
          <div className="text-xs text-muted-foreground tabular-nums">
            {f.fecha(c.fecha)} · precio {f.dinero(c.precio, c.moneda)} · nota {c.nota}
            {c.repeticiones > 0 && ` · volvió a salir ${c.repeticiones} ${c.repeticiones === 1 ? "vez" : "veces"} en las ${PLAZO_CASO} sesiones siguientes (no cuenta aparte)`}
          </div>
        </div>
        {c.invalidada && (
          <span className="text-xs text-muted-foreground">
            Cerró por debajo del nivel que invalidaba la idea, en la sesión {c.invalidada.sesion} ({f.fecha(c.invalidada.fecha)})
          </span>
        )}
      </div>
      <div className="mt-2 grid grid-cols-3 gap-x-4 text-sm">
        {plazos.map((p) => <CeldaPlazo key={p} n={p} plazo={c.plazos[p]} indice={indice} />)}
      </div>
    </li>
  )
}

function CeldaPlazo({ n, plazo, indice }: { n: string; plazo: Plazo; indice: string }) {
  return (
    <div>
      <div className="text-xs text-muted-foreground">A {n} {n === "1" ? "sesión" : "sesiones"}</div>
      {plazo.estado === "medida" ? (
        <div className="tabular-nums">
          <span>{f.conSigno(plazo.rentabilidad, " %")}</span>
          <span className="block text-[11px] text-muted-foreground">
            {indice} {f.conSigno(plazo.indice, " %")} · {plazo.acierto ? "supera al índice" : "no supera al índice"}
          </span>
        </div>
      ) : plazo.estado === "pendiente" ? (
        <div className="text-muted-foreground">Pendiente ({plazo.faltan} {plazo.faltan === 1 ? "sesión" : "sesiones"})</div>
      ) : (
        <div className="text-muted-foreground">{f.SIN_DATO}</div>
      )}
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
