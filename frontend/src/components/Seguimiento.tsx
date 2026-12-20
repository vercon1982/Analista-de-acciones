import { ArrowDown, ArrowUp, ArrowUpDown, FileUp, ListChecks, LoaderCircle, RefreshCw, Search, TriangleAlert, X } from "lucide-react"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"

import { Ayuda } from "@/components/Aprender"
import { Button } from "@/components/ui/button"
import * as f from "@/lib/formato"
import { cn } from "@/lib/utils"

type Otra = { simbolo: string; bolsa: string | null }

type Fila = {
  simbolo: string
  nombre: string | null
  tipo: "accion" | "fondo"
  moneda: string | null
  bolsa: string | null
  tambien: Otra[]
  origen: string
  precio: number | null
  cambio_pct: number | null
  vs_media_50: number | null
  vs_media_200: number | null
  rsi: number | null
  fecha: string | null
}

type Tabla = { filas: Fila[]; total: number; sin_dato: number; consultado: string; fuente: string }
type Resultados = { fechas: Record<string, string | null>; incompleto: boolean }
type AvisoLista = { lista: string; nombre_lista: string; simbolo: string; fecha: string; nota: number; tipo_nota: "nota" | "potencial" }
type Avisos = { avisos: Record<string, AvisoLista[]>; desde: string; hasta: string; sesiones: number; fuente: string }

type Entrada = { simbolo: string; nombre: string | null; tipo: "accion" | "fondo"; moneda: string | null; bolsa: string | null; tambien: Otra[] }
type SinResolver = { codigo: string; bolsa: string; motivo: string }
type Vista = { lineas: number; entradas: Entrada[]; sin_resolver: SinResolver[]; repetidas: number; aviso: string | null }
type Trabajo = {
  id: string
  fase: "traduciendo" | "nombres" | "listo" | "guardado" | "error" | "cancelado"
  hechas: number
  total: number
  mensaje: string | null
  motivo: string | null
  vista: Vista | null
  segundos: number
}

type Carga = { tipo: "cargando" } | { tipo: "error"; mensaje: string; sinCupo: boolean } | { tipo: "ok"; tabla: Tabla }
type Importacion =
  | { tipo: "ninguna"; aviso?: string }
  | { tipo: "leyendo"; trabajo: Trabajo | null }
  | { tipo: "vista"; trabajo: Trabajo; excluidas: Set<string>; guardando: boolean; error?: string }
  | { tipo: "error"; mensaje: string }

const CABECERA = { "X-Radar": "1" }
const MAX_BYTES = 300_000

type Columna = "nombre" | "cambio_pct" | "vs_media_50" | "vs_media_200" | "rsi" | "resultados"

export function Seguimiento({ visible }: { visible: boolean }) {
  const [carga, setCarga] = useState<Carga>({ tipo: "cargando" })
  const [resultados, setResultados] = useState<Resultados | "pendiente" | "error">("pendiente")
  const [avisos, setAvisos] = useState<Avisos | null>(null)
  const [importacion, setImportacion] = useState<Importacion>({ tipo: "ninguna" })
  const [filtro, setFiltro] = useState("")
  const [orden, setOrden] = useState<{ col: Columna; asc: boolean } | null>(null)
  const [arrastrando, setArrastrando] = useState(false)
  const entrada = useRef<HTMLInputElement>(null)
  const sondeo = useRef<number | undefined>(undefined)
  const vivo = useRef(true)
  const sucio = useRef(false)
  const cargado = useRef(false)

  const cargarResultados = useCallback(async () => {
    setResultados("pendiente")
    try {
      const r = await fetch("/api/seguimiento/resultados", { signal: AbortSignal.timeout(120000) })
      if (!r.ok) throw new Error("resultados")
      const d: Resultados = await r.json()
      if (vivo.current) setResultados(d)
    } catch {
      if (vivo.current) setResultados("error")
    }
  }, [])

  // Qué valores de la lista han salido en el Radar o en Chicharros. Es un extra: si falla, no se enseña nada.
  const cargarAvisos = useCallback(async () => {
    try {
      const r = await fetch("/api/seguimiento/avisos", { signal: AbortSignal.timeout(15000) })
      if (!r.ok) throw new Error("avisos")
      const d: Avisos = await r.json()
      if (vivo.current) setAvisos(d)
    } catch {
      if (vivo.current) setAvisos(null)
    }
  }, [])

  const cargar = useCallback(async () => {
    setCarga((c) => (c.tipo === "ok" ? c : { tipo: "cargando" }))
    sucio.current = false
    try {
      const r = await fetch("/api/seguimiento", { signal: AbortSignal.timeout(90000) })
      const d = await r.json()
      if (!vivo.current) return
      if (r.ok) {
        cargado.current = true
        setCarga({ tipo: "ok", tabla: d })
        if (d.total > 0) {
          cargarResultados()
          cargarAvisos()
        }
      } else
        setCarga({
          tipo: "error",
          sinCupo: r.status === 429,
          mensaje: typeof d.detail === "string" ? d.detail : "No se ha podido leer tu lista.",
        })
    } catch {
      if (vivo.current)
        setCarga({
          tipo: "error",
          sinCupo: false,
          mensaje: "No ha llegado respuesta. Comprueba que la ventana de Iniciar.bat sigue abierta y tu conexión.",
        })
    }
  }, [cargarResultados, cargarAvisos])

  useEffect(() => {
    vivo.current = true
    // La lista cambia desde la estrella de Informes: se recarga cuando el usuario vuelve a verla.
    const marcar = () => (sucio.current = true)
    window.addEventListener("seguimiento-cambiado", marcar)
    return () => {
      vivo.current = false
      clearInterval(sondeo.current)
      window.removeEventListener("seguimiento-cambiado", marcar)
    }
  }, [])

  useEffect(() => {
    if (visible && (!cargado.current || sucio.current)) cargar()
  }, [visible, cargar])

  async function elegirArchivo(archivo: File | undefined) {
    if (!archivo) return
    if (archivo.size > MAX_BYTES) {
      return setImportacion({ tipo: "error", mensaje: "Ese archivo es demasiado grande para ser una lista de seguimiento." })
    }
    setImportacion({ tipo: "leyendo", trabajo: null })
    try {
      const texto = await archivo.text()
      const r = await fetch("/api/seguimiento/importar", {
        method: "POST",
        headers: { ...CABECERA, "Content-Type": "application/json" },
        body: JSON.stringify({ texto }),
        signal: AbortSignal.timeout(20000),
      })
      const d = await r.json()
      if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "No se ha podido leer el archivo.")
      vigilar(d)
    } catch (e) {
      setImportacion({ tipo: "error", mensaje: e instanceof Error && e.name !== "TimeoutError" ? e.message : "No ha llegado respuesta del motor." })
    }
  }

  function vigilar(inicial: Trabajo) {
    clearInterval(sondeo.current)
    const tratar = (t: Trabajo) => {
      if (!vivo.current) return
      if (t.fase === "listo" && t.vista) {
        clearInterval(sondeo.current)
        setImportacion({ tipo: "vista", trabajo: t, excluidas: new Set(), guardando: false })
      } else if (t.fase === "cancelado") {
        clearInterval(sondeo.current)
        setImportacion({ tipo: "ninguna", aviso: "Importación cancelada. No se ha guardado nada." })
      } else if (t.fase === "error") {
        clearInterval(sondeo.current)
        setImportacion({ tipo: "error", mensaje: t.mensaje ?? "La importación ha fallado." })
      } else setImportacion({ tipo: "leyendo", trabajo: t })
    }
    tratar(inicial)
    if (inicial.fase === "listo" || inicial.fase === "error") return
    sondeo.current = window.setInterval(async () => {
      try {
        const r = await fetch(`/api/seguimiento/importar/${inicial.id}`, { signal: AbortSignal.timeout(10000) })
        if (!r.ok) {
          clearInterval(sondeo.current)
          return setImportacion({ tipo: "error", mensaje: "La importación ya no está en marcha. Vuelve a elegir el archivo." })
        }
        tratar(await r.json())
      } catch {
        /* un fallo suelto de red no tumba la importación: se reintenta en el siguiente sondeo */
      }
    }, 1000)
  }

  async function cancelarImportacion() {
    if (importacion.tipo === "leyendo" && importacion.trabajo) {
      try {
        await fetch(`/api/seguimiento/importar/${importacion.trabajo.id}`, { method: "DELETE", headers: CABECERA })
      } catch {
        /* si no llega, el sondeo seguirá y el usuario puede reintentar */
      }
    } else {
      clearInterval(sondeo.current)
      setImportacion({ tipo: "ninguna", aviso: "Importación cancelada. No se ha guardado nada." })
    }
  }

  async function guardar() {
    if (importacion.tipo !== "vista") return
    const { trabajo, excluidas } = importacion
    setImportacion({ ...importacion, guardando: true, error: undefined })
    try {
      const r = await fetch(`/api/seguimiento/importar/${trabajo.id}/confirmar`, {
        method: "POST",
        headers: { ...CABECERA, "Content-Type": "application/json" },
        body: JSON.stringify({ excluir: [...excluidas] }),
        signal: AbortSignal.timeout(20000),
      })
      const d = await r.json()
      if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "No se ha podido guardar.")
      window.dispatchEvent(new Event("seguimiento-cambiado"))
      setImportacion({
        tipo: "ninguna",
        aviso: `Guardadas ${d.guardadas} empresas${d.ya_estaban ? `; otras ${d.ya_estaban} ya estaban en tu lista` : ""}${d.excluidas ? `; ${d.excluidas} las has dejado fuera` : ""}.`,
      })
      cargar()
    } catch (e) {
      setImportacion({ ...importacion, guardando: false, error: e instanceof Error && e.name !== "TimeoutError" ? e.message : "No ha llegado respuesta del motor." })
    }
  }

  async function quitar(fila: Fila) {
    try {
      const r = await fetch(`/api/seguimiento/${encodeURIComponent(fila.simbolo)}`, { method: "DELETE", headers: CABECERA, signal: AbortSignal.timeout(15000) })
      if (!r.ok) throw new Error("quitar")
      window.dispatchEvent(new Event("seguimiento-cambiado"))
      setCarga((c) => (c.tipo === "ok" ? { tipo: "ok", tabla: { ...c.tabla, filas: c.tabla.filas.filter((x) => x.simbolo !== fila.simbolo), total: c.tabla.total - 1 } } : c))
    } catch {
      setImportacion({ tipo: "ninguna", aviso: `No se ha podido quitar ${fila.simbolo}. Prueba de nuevo.` })
    }
  }

  function soltar(e: React.DragEvent) {
    e.preventDefault()
    setArrastrando(false)
    if (importacion.tipo === "leyendo") return
    elegirArchivo(e.dataTransfer.files[0])
  }

  const ocupado = importacion.tipo === "leyendo" || importacion.tipo === "vista"

  return (
    <div
      className="flex flex-1 flex-col gap-4"
      onDragOver={(e) => {
        e.preventDefault()
        setArrastrando(true)
      }}
      onDragLeave={(e) => {
        if (e.currentTarget === e.target) setArrastrando(false)
      }}
      onDrop={soltar}
    >
      <input
        ref={entrada}
        type="file"
        accept=".csv,.txt,text/csv,text/plain"
        className="hidden"
        onChange={(e) => {
          elegirArchivo(e.target.files?.[0])
          e.target.value = ""
        }}
      />

      {importacion.tipo === "leyendo" && <Leyendo t={importacion.trabajo} onCancelar={cancelarImportacion} />}
      {importacion.tipo === "vista" && (
        <VistaPrevia
          imp={importacion}
          onCambio={(excluidas) => setImportacion({ ...importacion, excluidas })}
          onGuardar={guardar}
          onCancelar={cancelarImportacion}
        />
      )}
      {importacion.tipo === "error" && (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-md border border-destructive/40 p-3 text-sm">
          <TriangleAlert className="size-4 shrink-0 text-destructive" />
          <p className="min-w-0 flex-1">{importacion.mensaje}</p>
          <Button variant="outline" onClick={() => entrada.current?.click()}>
            Elegir otro archivo
          </Button>
        </div>
      )}
      {importacion.tipo === "ninguna" && importacion.aviso && (
        <p role="status" className="rounded-md border px-3 py-2 text-sm text-muted-foreground">
          {importacion.aviso}
        </p>
      )}

      {!ocupado && carga.tipo === "cargando" && (
        <Mensaje icono={<LoaderCircle className="size-6 animate-spin" />}>Trayendo los precios de tu lista…</Mensaje>
      )}
      {!ocupado && carga.tipo === "error" && (
        <Mensaje icono={<TriangleAlert className="size-6" />}>
          <p>{carga.mensaje}</p>
          {carga.sinCupo && <p className="text-xs text-muted-foreground">Es un límite de Yahoo, no de tu equipo. Espera unos minutos.</p>}
          <Button variant="outline" onClick={cargar}>
            Reintentar
          </Button>
        </Mensaje>
      )}
      {!ocupado && carga.tipo === "ok" && carga.tabla.total === 0 && (
        <Vacia arrastrando={arrastrando} onElegir={() => entrada.current?.click()} />
      )}
      {!ocupado && carga.tipo === "ok" && carga.tabla.total > 0 && (
        <Lista
          tabla={carga.tabla}
          resultados={resultados}
          avisos={avisos}
          filtro={filtro}
          onFiltro={setFiltro}
          orden={orden}
          onOrden={setOrden}
          onQuitar={quitar}
          onImportar={() => entrada.current?.click()}
          onRecargar={cargar}
          arrastrando={arrastrando}
        />
      )}
    </div>
  )
}

function Mensaje({ icono, children }: { icono: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 rounded-md border border-dashed px-6 py-16 text-center text-muted-foreground">
      {icono}
      <div className="flex max-w-md flex-col items-center gap-3">{children}</div>
    </div>
  )
}

function Vacia({ arrastrando, onElegir }: { arrastrando: boolean; onElegir: () => void }) {
  return (
    <div
      className={cn(
        "flex flex-1 flex-col items-center justify-center gap-3 rounded-md border border-dashed px-6 py-16 text-center",
        arrastrando && "border-primary bg-accent",
      )}
    >
      <ListChecks className="size-6 text-muted-foreground" />
      <p className="max-w-lg font-medium">Tu lista de seguimiento está vacía</p>
      <p className="max-w-lg text-sm text-muted-foreground">
        Arrastra aquí el archivo que exportas de Trader Workstation (por ejemplo «IBKR Seguimiento.csv») o elígelo con el botón. La app solo
        lo lee: no se conecta a tu bróker. Antes de guardar nada te enseño cómo he entendido cada línea.
      </p>
      <Button onClick={onElegir}>
        <FileUp /> Elegir archivo
      </Button>
      <p className="max-w-lg text-xs text-muted-foreground">
        También puedes ir añadiendo acciones sueltas con la estrella que hay junto al nombre, en Informes.
      </p>
    </div>
  )
}

function Leyendo({ t, onCancelar }: { t: Trabajo | null; onCancelar: () => void }) {
  const texto =
    !t || t.fase === "traduciendo"
      ? "Comprobando en Yahoo qué códigos existen…"
      : `Leyendo los datos de cada empresa: ${t.hechas} de ${t.total}`
  return (
    <div role="status" className="flex flex-col gap-2 rounded-md border p-4">
      <div className="flex flex-wrap items-center gap-3">
        <LoaderCircle className="size-4 animate-spin" />
        <span className="min-w-0 flex-1 text-sm">{texto}</span>
        {t && <span className="text-xs text-muted-foreground">{t.segundos} s</span>}
        <Button variant="outline" onClick={onCancelar} disabled={!t}>
          Cancelar
        </Button>
      </div>
      {t && t.fase === "nombres" && t.total > 0 && (
        <div className="h-1.5 overflow-hidden rounded bg-muted" aria-hidden>
          <div className="h-full bg-primary transition-all" style={{ width: `${Math.round((t.hechas / t.total) * 100)}%` }} />
        </div>
      )}
      <p className="text-xs text-muted-foreground">Todavía no se guarda nada: primero verás cómo se ha entendido el archivo.</p>
    </div>
  )
}

function VistaPrevia({
  imp,
  onCambio,
  onGuardar,
  onCancelar,
}: {
  imp: Extract<Importacion, { tipo: "vista" }>
  onCambio: (e: Set<string>) => void
  onGuardar: () => void
  onCancelar: () => void
}) {
  const v = imp.trabajo.vista as Vista
  const marcadas = v.entradas.length - imp.excluidas.size
  const alternar = (s: string) => {
    const n = new Set(imp.excluidas)
    if (n.has(s)) n.delete(s)
    else n.add(s)
    onCambio(n)
  }
  return (
    <section aria-label="Vista previa de la importación" className="flex flex-col gap-3 rounded-md border p-4">
      <div>
        <h2 className="text-sm font-semibold">Así he entendido tu archivo</h2>
        <p className="text-sm text-muted-foreground">
          {v.lineas} líneas → <strong className="text-foreground">{v.entradas.length} empresas</strong>
          {v.repetidas > 0 && `, tras juntar ${v.repetidas} cotizaciones repetidas de la misma empresa en otras bolsas`}
          {v.sin_resolver.length > 0 && `. ${v.sin_resolver.length} líneas no he podido resolverlas`}. Desmarca lo que no quieras guardar.
          <Ayuda id="seguimiento-importar" nombre="importar tu lista" />
        </p>
      </div>
      {v.aviso && (
        <p role="alert" className="flex items-start gap-2 text-sm">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-destructive" />
          {v.aviso}
        </p>
      )}

      <div className="flex flex-wrap gap-2">
        <Button variant="outline" onClick={() => onCambio(new Set())}>
          Marcar todas
        </Button>
        <Button variant="outline" onClick={() => onCambio(new Set(v.entradas.map((e) => e.simbolo)))}>
          Desmarcar todas
        </Button>
      </div>

      <ul className="max-h-[50vh] divide-y overflow-y-auto rounded-md border">
        {v.entradas.map((e) => {
          const fuera = imp.excluidas.has(e.simbolo)
          return (
            <li key={e.simbolo}>
              <label className={cn("flex cursor-pointer items-start gap-3 px-3 py-2 hover:bg-accent", fuera && "opacity-50")}>
                <input type="checkbox" checked={!fuera} onChange={() => alternar(e.simbolo)} className="mt-1 size-4 shrink-0 accent-primary" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm">{e.nombre ?? e.simbolo}</span>
                  <span className="block text-xs text-muted-foreground">
                    {e.simbolo}
                    {e.bolsa && ` · ${e.bolsa}`}
                    {e.tipo === "fondo" && " · fondo cotizado"}
                    {e.tambien.length > 0 && ` · también cotiza en ${e.tambien.map((o) => `${o.simbolo}${o.bolsa ? ` (${o.bolsa})` : ""}`).join(", ")}`}
                  </span>
                </span>
              </label>
            </li>
          )
        })}
      </ul>

      {v.sin_resolver.length > 0 && (
        <details open className="rounded-md border px-3 py-2 text-sm">
          <summary className="cursor-pointer font-medium">No he podido resolver {v.sin_resolver.length} líneas (no se guardan)</summary>
          <ul className="mt-2 flex flex-col gap-1 text-xs text-muted-foreground">
            {v.sin_resolver.map((x) => (
              <li key={`${x.codigo}-${x.bolsa}`}>
                <span className="font-medium text-foreground">{x.codigo}</span>
                {x.bolsa && ` (${x.bolsa})`}: {x.motivo}
              </li>
            ))}
          </ul>
        </details>
      )}

      {imp.error && (
        <p role="alert" className="text-sm text-destructive">
          {imp.error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button onClick={onGuardar} disabled={imp.guardando || marcadas === 0}>
          {imp.guardando && <LoaderCircle className="animate-spin" />}
          Guardar {marcadas} empresas
        </Button>
        <Button variant="outline" onClick={onCancelar} disabled={imp.guardando}>
          Cancelar
        </Button>
      </div>
    </section>
  )
}

const LISTA_CORTO: Record<string, string> = { radar_us: "Radar EE. UU.", radar_es: "Radar España", chicharros: "Chicharros" }
const LISTA_DESTINO: Record<string, string> = { radar_us: "#radar", radar_es: "#radar", chicharros: "#chicharros" }

/** Dónde ha salido ya este valor en los últimos días hábiles, con la fecha y la nota de entonces. */
function Salidas({ lista }: { lista: AvisoLista[] }) {
  return (
    <span className="flex flex-col items-start gap-1">
      {lista.map((a) => (
        <a
          key={a.lista}
          href={LISTA_DESTINO[a.lista] ?? "#radar"}
          className="inline-flex items-center whitespace-nowrap rounded border px-1.5 py-0.5 text-[11px] text-foreground outline-none hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
          title={`Salió en ${a.nombre_lista} el ${f.fecha(a.fecha)} con ${a.tipo_nota === "potencial" ? "potencial" : "nota"} ${a.nota}`}
        >
          {LISTA_CORTO[a.lista] ?? a.nombre_lista} · {f.fecha(a.fecha).slice(0, 5)} · {a.tipo_nota === "potencial" ? "potencial" : "nota"} {a.nota}
        </a>
      ))}
    </span>
  )
}

function Cambio({ valor }: { valor: number | null }) {
  if (valor === null) return <span className="text-muted-foreground">{f.SIN_DATO}</span>
  const Flecha = valor > 0 ? ArrowUp : valor < 0 ? ArrowDown : null
  return (
    <span className={cn("inline-flex items-center justify-end gap-0.5", valor > 0 && "text-sube", valor < 0 && "text-baja")}>
      {Flecha && <Flecha className="size-3" />}
      {f.conSigno(valor, " %")}
    </span>
  )
}

function Resultados({ fila, resultados }: { fila: Fila; resultados: Resultados | "pendiente" | "error" }) {
  if (fila.tipo === "fondo") return <span className="text-muted-foreground">No aplica</span>
  if (resultados === "pendiente") return <span className="text-muted-foreground">…</span>
  if (resultados === "error") return <span className="text-muted-foreground">{f.SIN_DATO}</span>
  const dia = resultados.fechas[fila.simbolo]
  if (!(fila.simbolo in resultados.fechas)) return <span className="text-muted-foreground">{resultados.incompleto ? "Sin consultar" : f.SIN_DATO}</span>
  if (!dia) return <span className="text-muted-foreground">{f.SIN_DATO}</span>
  const faltan = Math.round((new Date(`${dia}T12:00:00`).getTime() - Date.now()) / 86400000)
  return (
    <span className="inline-flex items-center justify-end gap-1" title={faltan <= 5 ? "Presenta resultados en menos de 5 días: el Radar la apartaría" : undefined}>
      {faltan >= 0 && faltan <= 5 && <TriangleAlert className="size-3 text-destructive" />}
      {f.fecha(dia)}
    </span>
  )
}

const COLUMNAS: { id: Columna | null; nombre: string; ayuda?: [string, string]; izq?: boolean }[] = [
  { id: "nombre", nombre: "Empresa", izq: true },
  { id: null, nombre: "Precio" },
  { id: "cambio_pct", nombre: "Día", ayuda: ["variacion", "variación del día"] },
  { id: "vs_media_50", nombre: "Vs media 50", ayuda: ["seguimiento-distancia-media", "distancia a las medias"] },
  { id: "vs_media_200", nombre: "Vs media 200" },
  { id: "rsi", nombre: "RSI", ayuda: ["rsi", "RSI"] },
  { id: "resultados", nombre: "Resultados", ayuda: ["resultados", "presentación de resultados"] },
  { id: null, nombre: "Dato", ayuda: ["fuente", "fuente y antigüedad"] },
]

function Lista({
  tabla,
  resultados,
  avisos,
  filtro,
  onFiltro,
  orden,
  onOrden,
  onQuitar,
  onImportar,
  onRecargar,
  arrastrando,
}: {
  tabla: Tabla
  resultados: Resultados | "pendiente" | "error"
  avisos: Avisos | null
  filtro: string
  onFiltro: (s: string) => void
  orden: { col: Columna; asc: boolean } | null
  onOrden: (o: { col: Columna; asc: boolean } | null) => void
  onQuitar: (f: Fila) => void
  onImportar: () => void
  onRecargar: () => void
  arrastrando: boolean
}) {
  const ahora = Date.now()
  const [soloSalidas, setSoloSalidas] = useState(false)
  const salidas = avisos ? tabla.filas.filter((x) => avisos.avisos[x.simbolo]).length : 0
  const filas = useMemo(() => {
    const q = filtro.trim().toLowerCase()
    let r = tabla.filas.filter(
      (x) => !q || `${x.nombre ?? ""} ${x.simbolo} ${x.tambien.map((o) => o.simbolo).join(" ")}`.toLowerCase().includes(q),
    )
    if (soloSalidas && avisos) r = r.filter((x) => avisos.avisos[x.simbolo])
    if (orden) {
      const valor = (x: Fila): string | number | null =>
        orden.col === "nombre"
          ? (x.nombre ?? x.simbolo).toLowerCase()
          : orden.col === "resultados"
            ? resultados !== "pendiente" && resultados !== "error"
              ? (resultados.fechas[x.simbolo] ?? null)
              : null
            : x[orden.col]
      r = [...r].sort((a, b) => {
        const va = valor(a)
        const vb = valor(b)
        if (va === null && vb === null) return 0
        if (va === null) return 1 // sin dato siempre al final
        if (vb === null) return -1
        return ((va as number) < (vb as number) ? -1 : (va as number) > (vb as number) ? 1 : 0) * (orden.asc ? 1 : -1)
      })
    }
    return r
  }, [tabla.filas, filtro, orden, resultados, avisos, soloSalidas])

  // Primer clic: de la A a la Z en el nombre y la fecha más próxima en resultados; de mayor a menor en lo demás. Tercer clic: orden original.
  const pulsar = (col: Columna) => {
    const primera = col === "nombre" || col === "resultados"
    if (!orden || orden.col !== col) return onOrden({ col, asc: primera })
    onOrden(orden.asc === primera ? { col, asc: !primera } : null)
  }

  return (
    <div className={cn("flex flex-col gap-3 rounded-md", arrastrando && "outline-2 outline-dashed outline-primary")}>
      <div className="flex flex-wrap items-center gap-2">
        <label className="relative w-full min-w-0 md:w-auto md:flex-1 md:max-w-xs">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <input
            value={filtro}
            onChange={(e) => onFiltro(e.target.value)}
            placeholder="Filtrar por nombre o código"
            aria-label="Filtrar la lista por nombre o código"
            className="h-9 w-full rounded-md border bg-background pl-8 pr-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />
        </label>
        <span className="text-xs text-muted-foreground">
          {filas.length === tabla.total ? `${tabla.total} valores` : `${filas.length} de ${tabla.total} valores`}
          <Ayuda id="seguimiento" nombre="lista de seguimiento" />
        </span>
        {avisos && (
          <span className="text-xs text-muted-foreground">
            {salidas === 0
              ? `Ninguno ha salido en las búsquedas de los últimos ${avisos.sesiones} días hábiles`
              : `${salidas} ${salidas === 1 ? "ha salido" : "han salido"} en las búsquedas de los últimos ${avisos.sesiones} días hábiles`}
            <Ayuda id="en-tu-lista" nombre="En tu lista" />
          </span>
        )}
        {salidas > 0 && (
          <Button variant={soloSalidas ? "default" : "outline"} onClick={() => setSoloSalidas((v) => !v)} aria-pressed={soloSalidas}>
            Solo los que han salido
          </Button>
        )}
        <Button variant="outline" onClick={onImportar} className="ml-auto">
          <FileUp /> Importar archivo
        </Button>
        <Button variant="outline" size="icon" onClick={onRecargar} aria-label="Actualizar precios" title="Actualizar precios">
          <RefreshCw />
        </Button>
      </div>

      {tabla.sin_dato > 0 && (
        <p className="text-xs text-muted-foreground">
          {tabla.sin_dato} valores salen sin precio porque Yahoo no ha dado datos para ellos ahora mismo. No se inventa nada.
        </p>
      )}

      <div className="relative overflow-x-auto rounded-md border">
        <table className="w-full min-w-[820px] text-sm">
          <thead className="bg-card text-xs text-muted-foreground">
            <tr>
              {COLUMNAS.map((c) => (
                <th key={c.nombre} scope="col" className={cn("whitespace-nowrap px-3 py-2 font-medium", c.izq ? "sticky left-0 z-10 bg-card text-left" : "text-right")} aria-sort={orden && orden.col === c.id ? (orden.asc ? "ascending" : "descending") : undefined}>
                  {c.id ? (
                    <button type="button" onClick={() => pulsar(c.id as Columna)} className="inline-flex items-center gap-1 outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring">
                      {c.nombre}
                      {orden?.col === c.id ? (orden.asc ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" />) : <ArrowUpDown className="size-3 opacity-40" />}
                    </button>
                  ) : (
                    c.nombre
                  )}
                  {c.ayuda && <Ayuda id={c.ayuda[0]} nombre={c.ayuda[1]} />}
                </th>
              ))}
              {salidas > 0 && (
                <th scope="col" className="whitespace-nowrap px-3 py-2 text-left font-medium">
                  Ha salido
                  <Ayuda id="en-tu-lista" nombre="En tu lista" />
                </th>
              )}
              <th scope="col" className="w-10 px-1 py-2">
                <span className="sr-only">Quitar</span>
              </th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {filas.map((x) => (
              <tr key={x.simbolo} className="hover:bg-accent/50">
                <td className="sticky left-0 z-10 max-w-[11rem] bg-background px-3 py-2 text-left md:max-w-[18rem]">
                  <a href={`#informes/${encodeURIComponent(x.simbolo)}`} className="block truncate font-medium outline-none hover:text-primary focus-visible:ring-2 focus-visible:ring-ring" title={`Abrir ${x.nombre ?? x.simbolo} en Informes`}>
                    {x.nombre ?? x.simbolo}
                  </a>
                  <span className="block truncate text-xs text-muted-foreground">
                    {x.simbolo}
                    {x.bolsa && ` · ${x.bolsa}`}
                    {x.tipo === "fondo" && " · fondo"}
                    {x.tambien.length > 0 && ` · también: ${x.tambien.map((o) => o.simbolo).join(", ")}`}
                  </span>
                  {avisos?.avisos[x.simbolo] && (
                    <span className="mt-1 inline-block rounded border px-1.5 py-0.5 text-[11px] leading-none text-foreground">Ha salido</span>
                  )}
                </td>
                <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{f.dinero(x.precio, x.moneda)}</td>
                <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">
                  <Cambio valor={x.cambio_pct} />
                </td>
                <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{f.conSigno(x.vs_media_50, " %")}</td>
                <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{f.conSigno(x.vs_media_200, " %")}</td>
                <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">{x.rsi === null ? f.SIN_DATO : f.numero(x.rsi)}</td>
                <td className="whitespace-nowrap px-3 py-2 text-right tabular-nums">
                  <Resultados fila={x} resultados={resultados} />
                </td>
                <td className="whitespace-nowrap px-3 py-2 text-right text-xs text-muted-foreground tabular-nums" title={x.fecha ? `Último cierre: ${f.fecha(x.fecha)}` : undefined}>
                  {x.fecha ? f.fecha(x.fecha).slice(0, 5) : f.SIN_DATO}
                </td>
                {salidas > 0 && <td className="px-3 py-2 text-left">{avisos?.avisos[x.simbolo] && <Salidas lista={avisos.avisos[x.simbolo]} />}</td>}
                <td className="px-1 py-1 text-right">
                  <button
                    type="button"
                    onClick={() => onQuitar(x)}
                    aria-label={`Quitar ${x.nombre ?? x.simbolo} de la lista`}
                    title="Quitar de la lista"
                    className="inline-flex size-8 items-center justify-center rounded-md text-muted-foreground outline-none hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <X className="size-4" />
                  </button>
                </td>
              </tr>
            ))}
            {filas.length === 0 && (
              <tr>
                <td colSpan={COLUMNAS.length + 1 + (salidas > 0 ? 1 : 0)} className="px-3 py-8 text-center text-muted-foreground">
                  Ningún valor coincide con «{filtro}».
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <p className="text-[11px] text-muted-foreground">
        Fuente: {tabla.fuente}. Consultado {f.antiguedad(tabla.consultado, ahora)}. Cada precio es el último cierre diario de su bolsa (columna Dato, día/mes),
        en la moneda en la que cotiza. Las medias y el RSI los calcula la app con el último año de cierres.
        {resultados !== "pendiente" && resultados !== "error" && resultados.incompleto && " Yahoo ha limitado las consultas de fechas de resultados: algunas salen sin consultar."}
      </p>
    </div>
  )
}
