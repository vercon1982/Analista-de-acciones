import { Flame, LoaderCircle, TriangleAlert } from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"

import { Ayuda } from "@/components/Aprender"
import { MarcaLista } from "@/components/MarcaLista"
import { Button } from "@/components/ui/button"
import * as f from "@/lib/formato"
import { type MapaLista, useMiLista } from "@/lib/milista"

type Detalle = { etiqueta: string; puntos: number; maximo: number; texto: string }
type Puntuacion = { puntos: number; detalle: Detalle[] }
type Catalizador = { fecha: string; formulario: string; tipo: string; texto: string; url: string }
type Trampa = { id: string; nombre: string; gravedad: "grave" | "aviso"; texto: string; fuente: string; url: string | null }

type Resultado = {
  simbolo: string
  nombre: string
  sector: string | null
  moneda: string | null
  capitalizacion: number
  precio: number
  volumen_relativo: number
  negociado: number
  cambio_5d: number | null
  potencial: Puntuacion
  peligro: Puntuacion
  catalizadores: Catalizador[]
  trampas: Trampa[]
  invalida: { nivel: number; motivo: string }
  horizonte: string
  datos_que_faltan: string[]
}

type Descartada = {
  simbolo: string
  nombre: string
  precio: number
  moneda: string | null
  tipo: "trampa" | "sin_catalizador" | "sin_datos"
  motivos: string[]
}

type Busqueda = {
  id: number
  creado: string
  universo: number
  pasan_filtro: number
  candidatas: number
  con_catalizador: number
  bajo_minimo: number
  descartadas: Descartada[]
  minimos: { potencial: number; peligro: number }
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
  | { tipo: "reposo"; aviso?: string }
  | { tipo: "buscando"; trabajo: Trabajo }
  | { tipo: "error"; mensaje: string; sinCupo: boolean }

const CABECERA = { "X-Radar": "1" }
const entero = new Intl.NumberFormat("es-ES", { maximumFractionDigits: 0 })
const puntos = new Intl.NumberFormat("es-ES", { maximumFractionDigits: 1 })

export function Chicharros() {
  const [estado, setEstado] = useState<Estado>({ tipo: "cargando" })
  const [busqueda, setBusqueda] = useState<Busqueda | null>(null)
  const sondeo = useRef<number | undefined>(undefined)
  const vivo = useRef(true)

  const cargarUltima = useCallback(async (aviso?: string) => {
    try {
      const r = await fetch("/api/chicharros/ultima", { signal: AbortSignal.timeout(15000) })
      if (!r.ok) throw new Error("ultima")
      const b: Busqueda | null = await r.json()
      if (!vivo.current) return
      setBusqueda(b)
      setEstado({ tipo: "reposo", aviso })
    } catch {
      if (vivo.current)
        setEstado({ tipo: "error", sinCupo: false, mensaje: "No se ha podido leer la última búsqueda. Comprueba que la ventana de Iniciar.bat sigue abierta." })
    }
  }, [])

  const vigilar = useCallback(
    (id: string) => {
      clearInterval(sondeo.current)
      sondeo.current = window.setInterval(async () => {
        try {
          const r = await fetch(`/api/chicharros/trabajos/${id}`, { signal: AbortSignal.timeout(10000) })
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
            setEstado({ tipo: "error", mensaje: t.mensaje ?? "La búsqueda ha fallado.", sinCupo: t.motivo === "cupo" })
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
      const r = await fetch("/api/chicharros", { method: "POST", headers: CABECERA, signal: AbortSignal.timeout(15000) })
      const cuerpo = await r.json()
      if (!r.ok)
        return setEstado({ tipo: "error", sinCupo: false, mensaje: typeof cuerpo.detail === "string" ? cuerpo.detail : "No se ha podido lanzar la búsqueda." })
      setEstado({ tipo: "buscando", trabajo: cuerpo })
      vigilar(cuerpo.id)
    } catch {
      setEstado({ tipo: "error", sinCupo: false, mensaje: "No ha llegado respuesta. Comprueba que la ventana de Iniciar.bat sigue abierta." })
    }
  }

  async function cancelar(id: string) {
    try {
      await fetch(`/api/chicharros/trabajos/${id}`, { method: "DELETE", headers: CABECERA, signal: AbortSignal.timeout(10000) })
    } catch {
      /* si no llega, el sondeo seguirá mostrando el estado real */
    }
  }

  if (estado.tipo === "cargando")
    return <Aviso icono={<LoaderCircle className="size-6 animate-spin" />}>Leyendo la última búsqueda…</Aviso>

  const buscando = estado.tipo === "buscando"
  return (
    <div className="flex flex-col gap-4">
      <div role="note" className="flex items-start gap-2 rounded-md border px-3 py-2 text-xs text-muted-foreground">
        <TriangleAlert className="mt-0.5 size-4 shrink-0" />
        <span>
          <span className="font-medium text-foreground">Riesgo muy alto.</span> Son acciones pequeñas: pueden perder la mitad de su valor
          en un día, tener poca liquidez para salir y caer tras subir por una noticia. Aquí no hay oportunidades seguras, solo señales con
          sus trampas a la vista.
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={buscar} disabled={buscando}>
          <Flame className="size-4" /> {busqueda ? "Buscar de nuevo" : "Buscar chicharros"}
        </Button>
        <Ayuda id="chicharros" nombre="Chicharros" />
        <span className="text-xs text-muted-foreground">
          Acciones de EE. UU. de 20 a 500 M de valor en bolsa. No gasta tu límite de Claude y tarda menos de un minuto.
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
        <Aviso icono={<Flame className="size-6" />}>
          Todavía no has hecho ninguna búsqueda. Pulsa «Buscar chicharros» y la app revisará las acciones pequeñas con más volumen del
          día, comprobará si hay un catalizador oficial y te enseñará las trampas de cada una. Salen como máximo 5, o ninguna.
        </Aviso>
      )}
      {busqueda && <Resultados b={busqueda} apagado={buscando} />}
    </div>
  )
}

function Progreso({ t, onCancelar }: { t: Trabajo; onCancelar: () => void }) {
  const texto =
    t.fase === "universo"
      ? "Buscando acciones pequeñas con mucho volumen en Yahoo Finance…"
      : t.fase === "historiales"
        ? `Descargando los precios de ${t.total} acciones…`
        : `Comprobando catalizadores y trampas en la SEC: ${Math.min(t.hechas, t.total)} de ${t.total}…`
  return (
    <div role="status" className="flex flex-wrap items-center gap-3 rounded-md border px-3 py-3">
      <LoaderCircle className="size-4 animate-spin text-primary" />
      <span className="text-sm">{texto}</span>
      <span className="text-xs tabular-nums text-muted-foreground">{t.segundos} s</span>
      <Button variant="outline" className="ml-auto" onClick={onCancelar}>Cancelar</Button>
    </div>
  )
}

function Resultados({ b, apagado }: { b: Busqueda; apagado: boolean }) {
  const [ahora] = useState(Date.now)
  const mapa = useMiLista()
  const trampas = b.descartadas.filter((d) => d.tipo === "trampa")
  const otras = b.descartadas.filter((d) => d.tipo !== "trampa")
  return (
    <div className={apagado ? "flex flex-col gap-5 opacity-50" : "flex flex-col gap-5"}>
      <section className="rounded-md border p-3 text-xs text-muted-foreground">
        <p className="mb-1 font-medium text-foreground">
          Búsqueda del {f.fechaHora(b.creado)} ({f.antiguedad(b.creado, ahora)})
        </p>
        <p>
          De {entero.format(b.universo)} acciones pequeñas de EE. UU. con volumen alto, {b.pasan_filtro} se negocian al menos 3 veces
          lo normal y mueven más de 1 M$ al día. Se revisaron las {b.candidatas} con más volumen relativo: {b.con_catalizador} tenían un
          catalizador oficial reciente, {trampas.length} cayeron por una trampa grave y {b.bajo_minimo} no llegaron al mínimo
          (potencial de {b.minimos.potencial} o más y peligro de {b.minimos.peligro} o menos).
        </p>
        {b.aviso && <p className="mt-1">{b.aviso}</p>}
      </section>

      {b.resultados.length === 0 ? (
        <Aviso>
          Hoy no hay nada claro. Ninguna acción reúne catalizador oficial, volumen alto y trampas aceptables. Es mejor no tener nada
          que forzar una idea; abajo puedes ver qué se descartó y por qué.
        </Aviso>
      ) : (
        <ol className="flex flex-col gap-4">
          {b.resultados.map((r, i) => <Tarjeta key={r.simbolo} r={r} puesto={i + 1} mapa={mapa} />)}
        </ol>
      )}

      <section aria-label="Descartadas">
        <h2 className="mb-1 text-sm font-semibold">Descartadas ({b.descartadas.length})<Ayuda id="descartadas" nombre="descartadas" /></h2>
        <p className="mb-3 text-xs text-muted-foreground">Lo que se ha evitado, con su motivo. Una trampa grave la descarta, aunque tenga mucho volumen.</p>
        {b.descartadas.length === 0 ? (
          <p className="text-sm text-muted-foreground">No se ha descartado ninguna.</p>
        ) : (
          <div className="flex flex-col gap-4">
            {trampas.length > 0 && (
              <div>
                <h3 className="mb-1 text-xs font-semibold">Por una trampa grave ({trampas.length})</h3>
                <ul className="flex flex-col gap-2">
                  {trampas.map((d) => (
                    <li key={d.simbolo} className="rounded-md border p-3 text-sm">
                      <div>
                        <span className="font-semibold">{d.simbolo}</span> <span className="text-muted-foreground">{d.nombre}</span>
                        <span className="ml-2"><MarcaLista simbolo={d.simbolo} mapa={mapa} /></span>
                        <span className="ml-3 text-xs tabular-nums text-muted-foreground">{f.dinero(d.precio, d.moneda)}</span>
                      </div>
                      <ul className="mt-1 flex list-disc flex-col gap-1 pl-5 text-xs text-muted-foreground">
                        {d.motivos.map((m, i) => <li key={i}>{m}</li>)}
                      </ul>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {otras.length > 0 && (
              <div>
                <h3 className="mb-1 text-xs font-semibold">Sin catalizador oficial comprobable ({otras.length})</h3>
                <ul className="flex flex-col gap-1 text-xs">
                  {otras.map((d) => (
                    <li key={d.simbolo} className="rounded-md border px-3 py-2">
                      <span className="font-semibold">{d.simbolo}</span> <span className="text-muted-foreground">{d.nombre} · {f.dinero(d.precio, d.moneda)}</span>
                      <span className="ml-2"><MarcaLista simbolo={d.simbolo} mapa={mapa} /></span>
                      <div className="mt-0.5 text-muted-foreground">{d.motivos[0]}</div>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </section>

      <p className="text-[11px] text-muted-foreground">
        Fuente: {b.fuente}. Son señales, no promesas: ninguna subida está garantizada. Los filtros y las puntuaciones son puntos de
        partida sin probar; el Historial dirá con el tiempo si aciertan. Cada búsqueda se guarda sin poder editarse.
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
            <span className="ml-3 text-xs text-muted-foreground">Valor en bolsa {entero.format(r.capitalizacion / 1e6)} M {r.moneda ?? ""}</span>
          </div>
          <div className="mt-0.5 text-xs tabular-nums text-muted-foreground">
            Volumen {puntos.format(r.volumen_relativo)} veces lo normal · {puntos.format(r.negociado / 1e6)} M$ negociados hoy
            {r.cambio_5d !== null && ` · ${f.conSigno(r.cambio_5d, " %")} en 5 sesiones`}
          </div>
        </div>
        <div className="flex gap-6 text-right">
          <Medidor nombre="Potencial" ayuda="potencial-peligro" valor={r.potencial.puntos} />
          <Medidor nombre="Peligro" ayuda="potencial-peligro" valor={r.peligro.puntos} neutro />
        </div>
      </div>

      <h4 className="mt-4 text-xs font-semibold">Catalizador oficial (SEC)<Ayuda id="catalizador-oficial" nombre="catalizador oficial" /></h4>
      <ul className="mt-1 flex flex-col gap-1 text-sm">
        {r.catalizadores.map((c, i) => (
          <li key={i} className="tabular-nums">
            {f.fecha(c.fecha)} · {c.formulario}: {c.texto}{" "}
            <a href={c.url} target="_blank" rel="noreferrer" className="text-xs underline underline-offset-2 hover:text-foreground">Ver documento</a>
          </li>
        ))}
      </ul>
      <p className="mt-1 text-xs text-muted-foreground">La app no lee el contenido del documento: ábrelo para comprobar qué anuncia realmente.</p>

      <h4 className="mt-4 text-xs font-semibold">Trampas revisadas<Ayuda id="trampas-chicharros" nombre="trampas" /></h4>
      {r.trampas.length === 0 ? (
        <p className="mt-1 text-sm">Ninguna de las trampas revisadas salta en esta acción. Eso no la hace segura.</p>
      ) : (
        <ul className="mt-1 flex flex-col gap-2 text-sm">
          {r.trampas.map((t) => (
            <li key={t.id}>
              <span className="font-medium">{t.nombre}</span>: {t.texto}{" "}
              <span className="text-xs text-muted-foreground">
                ({t.fuente}
                {t.url && <>, <a href={t.url} target="_blank" rel="noreferrer" className="underline underline-offset-2 hover:text-foreground">documento</a></>})
              </span>
            </li>
          ))}
        </ul>
      )}

      <dl className="mt-3 grid gap-x-6 gap-y-1 text-sm md:grid-cols-2">
        <div>
          <dt className="text-xs text-muted-foreground">Qué la invalida<Ayuda id="invalidacion" nombre="invalidación" /></dt>
          <dd className="tabular-nums">
            Si el precio cierra por debajo de {f.dinero(r.invalida.nivel, r.moneda)} ({r.invalida.motivo}), la idea deja de valer.
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Horizonte de la idea</dt>
          <dd>{r.horizonte}</dd>
        </div>
      </dl>

      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">Ver cómo se han calculado potencial y peligro</summary>
        <div className="mt-2 flex flex-col gap-3">
          {([["Potencial", r.potencial], ["Peligro", r.peligro]] as const).map(([nombre, p]) => (
            <div key={nombre}>
              <div className="text-xs font-semibold">{nombre}: <span className="tabular-nums">{p.puntos} de 10</span></div>
              <ul className="mt-1 flex flex-col gap-0.5 text-xs text-muted-foreground">
                {p.detalle.map((d, i) => (
                  <li key={i}>
                    <span className="text-foreground">{d.etiqueta}</span>
                    {d.maximo > 0 && ` (${puntos.format(d.puntos)}/${d.maximo})`}: {d.texto}
                  </li>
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

function Medidor({ nombre, ayuda, valor, neutro = false }: { nombre: string; ayuda: string; valor: number; neutro?: boolean }) {
  return (
    <div className="w-24">
      <div className="text-xs text-muted-foreground">{nombre}<Ayuda id={ayuda} nombre={nombre.toLowerCase()} /></div>
      <div className="text-2xl font-semibold tabular-nums">
        {valor}
        <span className="text-sm font-normal text-muted-foreground"> de 10</span>
      </div>
      <div className="mt-1 h-1.5 rounded-full bg-muted" role="img" aria-label={`${nombre}: ${valor} de 10`}>
        <div className={`h-full rounded-full ${neutro ? "bg-muted-foreground" : "bg-primary"}`} style={{ width: `${valor * 10}%` }} />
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
