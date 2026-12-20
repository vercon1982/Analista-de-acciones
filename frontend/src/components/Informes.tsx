import { ArrowDown, ArrowUp, FileText, LoaderCircle } from "lucide-react"
import { useEffect, useRef, useState } from "react"

import { Analistas } from "@/components/Analistas"
import { Competidores } from "@/components/Competidores"
import { Ayuda } from "@/components/Aprender"
import { Buscador } from "@/components/Buscador"
import { Estrella } from "@/components/Estrella"
import { Fundamentales } from "@/components/Fundamentales"
import { Grafico, type Vela } from "@/components/Grafico"
import { InformeIA } from "@/components/InformeIA"
import { Noticias } from "@/components/Noticias"
import { Button } from "@/components/ui/button"
import * as f from "@/lib/formato"
import { cn } from "@/lib/utils"

type Marco = {
  velas: Vela[]
  series: Record<"20" | "50" | "200", { time: string; value: number }[]>
  indicadores: {
    medias: Record<"20" | "50" | "200", number | null>
    rsi: number | null
    macd: { linea: number | null; senal: number | null; histograma: number | null }
    atr: number | null
    atr_pct: number | null
  }
}

type Ficha = {
  simbolo: string
  nombre: string | null
  moneda: string | null
  mercado: string | null
  precio: number
  cambio: number | null
  cambio_pct: number | null
  fecha_sesion: string
  momento: string | null
  consultado: string
  fuente: string
  diario: Marco
  semanal: Marco
  soportes: number[]
  resistencias: number[]
  volumen_relativo: number | null
  fuerza_relativa: { indice: string | null; "3": number | null; "6": number | null }
}

type Estado =
  | { tipo: "vacio" }
  | { tipo: "cargando"; simbolo: string }
  | { tipo: "error"; mensaje: string; sinCupo: boolean }
  | { tipo: "ok"; ficha: Ficha }

export function Informes({ oscuro, abrir = null }: { oscuro: boolean; abrir?: string | null }) {
  const [ultimo, setUltimo] = useState("")
  const [estado, setEstado] = useState<Estado>({ tipo: "vacio" })
  const peticion = useRef<AbortController | null>(null)

  async function buscar(simbolo: string) {
    setUltimo(simbolo)
    peticion.current?.abort()
    const ctrl = new AbortController()
    peticion.current = ctrl
    setEstado({ tipo: "cargando", simbolo })
    try {
      const r = await fetch(`/api/accion/${encodeURIComponent(simbolo)}`, {
        signal: AbortSignal.any([ctrl.signal, AbortSignal.timeout(45000)]),
      })
      const datos = await r.json()
      if (ctrl.signal.aborted) return
      if (r.ok) setEstado({ tipo: "ok", ficha: datos })
      else
        setEstado({
          tipo: "error",
          sinCupo: r.status === 429,
          mensaje: typeof datos.detail === "string" ? datos.detail : "No se ha podido hacer la consulta.",
        })
    } catch {
      if (ctrl.signal.aborted) return
      setEstado({
        tipo: "error",
        sinCupo: false,
        mensaje: "No ha llegado respuesta. Comprueba que la ventana de Iniciar.bat sigue abierta y tu conexión.",
      })
    }
  }

  // Desde otros apartados (por ejemplo el Radar) se abre una acción con #informes/CODIGO.
  const abrirDesde = useRef<string | null>(null)
  useEffect(() => {
    const codigo = abrir ? decodeURIComponent(abrir).toUpperCase() : null
    if (codigo && codigo !== abrirDesde.current) buscar(codigo)
    abrirDesde.current = codigo
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [abrir])

  return (
    <div className="flex flex-1 flex-col gap-4">
      <Buscador onElegir={buscar} />

      {estado.tipo === "vacio" && (
        <Aviso icono={<FileText className="size-6" />}>
          Escribe el nombre o las siglas de una acción para ver su precio, su gráfico y sus indicadores. Por ejemplo,
          Inditex o AAPL.
        </Aviso>
      )}
      {estado.tipo === "cargando" && (
        <Aviso icono={<LoaderCircle className="size-6 animate-spin" />}>Trayendo los datos de {estado.simbolo}…</Aviso>
      )}
      {estado.tipo === "error" && (
        <Aviso>
          <span className="mb-1 block font-medium text-foreground">
            {estado.sinCupo ? "Sin cupo por ahora" : "No se ha podido mostrar"}
          </span>
          {estado.mensaje}
          <span className="mt-3 block">
            <Button variant="outline" onClick={() => buscar(ultimo)}>Reintentar</Button>
          </span>
        </Aviso>
      )}
      {estado.tipo === "ok" && <Vista key={estado.ficha.simbolo} ficha={estado.ficha} oscuro={oscuro} />}
    </div>
  )
}

function Aviso({ icono, children }: { icono?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 rounded-md border border-dashed px-6 py-16 text-center text-muted-foreground">
      {icono}
      <p className="max-w-md">{children}</p>
    </div>
  )
}

function Variacion({ valor, sufijo }: { valor: number | null; sufijo: string }) {
  if (valor === null) return <span className="text-muted-foreground">{f.SIN_DATO}</span>
  const Flecha = valor > 0 ? ArrowUp : valor < 0 ? ArrowDown : null
  return (
    <span className={cn("inline-flex items-center gap-0.5", valor > 0 && "text-sube", valor < 0 && "text-baja")}>
      {Flecha && <Flecha className="size-3.5" />}
      {f.conSigno(valor, sufijo)}
    </span>
  )
}

function useAhora() {
  const [ahora, setAhora] = useState(Date.now)
  useEffect(() => {
    const t = setInterval(() => setAhora(Date.now()), 30000)
    return () => clearInterval(t)
  }, [])
  return ahora
}

function Vista({ ficha, oscuro }: { ficha: Ficha; oscuro: boolean }) {
  const [plazo, setPlazo] = useState<"diario" | "semanal">("diario")
  const [pestana, setPestana] = useState<"grafico" | "fundamentales" | "analistas" | "competidores" | "noticias" | "informe">("grafico")
  const [analistasAbierto, setAnalistasAbierto] = useState(false)
  const [noticiasAbierto, setNoticiasAbierto] = useState(false)
  const [competidoresAbierto, setCompetidoresAbierto] = useState(false)
  const [informeAbierto, setInformeAbierto] = useState(false)
  // Los fundamentales se piden la primera vez que se abre su pestaña.
  const [abiertos, setAbiertos] = useState(false)
  const ahora = useAhora()
  const marco = ficha[plazo]
  const ind = marco.indicadores
  const m = ficha.moneda
  const unidad = plazo === "diario" ? "sesiones" : "semanas"
  const distancia = (nivel: number) => f.conSigno((nivel / ficha.precio - 1) * 100, " %")
  const fr = ficha.fuerza_relativa

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-2">
        <div>
          <div className="text-xs text-muted-foreground">
            {ficha.simbolo}
            {ficha.mercado && ` · ${ficha.mercado}`}
          </div>
          <div className="flex items-center gap-1">
            <h2 className="text-lg font-semibold">{ficha.nombre ?? ficha.simbolo}</h2>
            <Estrella simbolo={ficha.simbolo} />
          </div>
          <div className="flex flex-wrap items-baseline gap-x-3">
            <span className="text-2xl font-semibold">{f.dinero(ficha.precio, m)}</span>
            <Variacion valor={ficha.cambio} sufijo="" />
            <Variacion valor={ficha.cambio_pct} sufijo=" %" />
            <Ayuda id="variacion" nombre="variación del día" />
          </div>
        </div>
        <div className="text-[11px] text-muted-foreground md:text-right">
          <div>Fuente: {ficha.fuente}. Puede ir con retraso.<Ayuda id="fuente" nombre="fuente y antigüedad" /></div>
          <div>
            {ficha.momento
              ? `Dato del ${f.fechaHora(ficha.momento)} (${f.antiguedad(ficha.momento, ahora)})`
              : `Sesión del ${f.fecha(ficha.fecha_sesion)}`}
          </div>
          <div>Consultado {f.antiguedad(ficha.consultado, ahora)}</div>
        </div>
      </div>

      <div role="tablist" className="flex gap-0.5 overflow-x-auto overflow-y-hidden border-b md:gap-1">
        {([["grafico", "Gráfico"], ["fundamentales", "Fundamentales"], ["analistas", "Analistas"], ["competidores", "Competidores"], ["noticias", "Noticias"], ["informe", "Informe"]] as const).map(([id, nombre]) => (
          <button
            key={id}
            role="tab"
            aria-selected={pestana === id}
            onClick={() => {
              setPestana(id)
              if (id === "fundamentales") setAbiertos(true)
              if (id === "analistas") setAnalistasAbierto(true)
              if (id === "competidores") setCompetidoresAbierto(true)
              if (id === "noticias") setNoticiasAbierto(true)
              if (id === "informe") setInformeAbierto(true)
            }}
            className={cn(
              "-mb-px whitespace-nowrap border-b-2 border-transparent px-2 py-2 text-sm md:px-3 text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring",
              pestana === id && "border-primary font-medium text-foreground",
            )}
          >
            {nombre}
          </button>
        ))}
      </div>

      {abiertos && (
        <div className={pestana === "fundamentales" ? "" : "hidden"}>
          <Fundamentales simbolo={ficha.simbolo} />
        </div>
      )}

      {analistasAbierto && (
        <div className={pestana === "analistas" ? "" : "hidden"}>
          <Analistas simbolo={ficha.simbolo} />
        </div>
      )}

      {competidoresAbierto && (
        <div className={pestana === "competidores" ? "" : "hidden"}>
          <Competidores simbolo={ficha.simbolo} />
        </div>
      )}

      {noticiasAbierto && (
        <div className={pestana === "noticias" ? "" : "hidden"}>
          <Noticias simbolo={ficha.simbolo} />
        </div>
      )}

      {informeAbierto && (
        <div className={pestana === "informe" ? "" : "hidden"}>
          <InformeIA simbolo={ficha.simbolo} />
        </div>
      )}

      <div className={pestana === "grafico" ? "flex flex-col gap-4" : "hidden"}>
      <section className="rounded-md border bg-card">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b p-2">
          <div className="flex gap-1">
            {(["diario", "semanal"] as const).map((p) => (
              <Button
                key={p}
                variant="ghost"
                aria-pressed={plazo === p}
                className={cn("h-7 px-3 text-xs capitalize", plazo === p && "bg-accent text-primary")}
                onClick={() => setPlazo(p)}
              >
                {p}
              </Button>
            ))}
            <Ayuda id={plazo} nombre={`gráfico ${plazo}`} />
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
            <Leyenda clase="border-(--media-20)">Media 20<Ayuda id="media-20" nombre="media de 20" /></Leyenda>
            <Leyenda clase="border-(--media-50)">Media 50<Ayuda id="media-50" nombre="media de 50" /></Leyenda>
            <Leyenda clase="border-dashed border-(--media-200)">Media 200<Ayuda id="media-200" nombre="media de 200" /></Leyenda>
          </div>
        </div>
        <Grafico velas={marco.velas} series={marco.series} oscuro={oscuro} />
        <div className="border-t px-3 py-1.5 text-[11px] text-muted-foreground">
          Arriba el precio en velas<Ayuda id="velas" nombre="gráfico de velas" />, abajo el volumen<Ayuda id="volumen" nombre="volumen" />. Gráfico hecho con{" "}
          <a className="underline" href="https://www.tradingview.com/" target="_blank" rel="noreferrer">
            Lightweight Charts™ de TradingView
          </a>
          .
        </div>
      </section>

      <div className="grid gap-4 lg:grid-cols-2">
        <Tabla titulo={`Indicadores (${plazo})`}>
          {(["20", "50", "200"] as const).map((n) => (
            <Fila key={n} ayuda={`media-${n}`} nombre={`Media de ${n} ${unidad}`} nota={posicion(ficha.precio, ind.medias[n])}>
              {f.dinero(ind.medias[n], m)}
            </Fila>
          ))}
          <Fila ayuda="rsi" nombre="RSI (14)" nota={lecturaRsi(ind.rsi)}>{f.numero(ind.rsi)}</Fila>
          <Fila ayuda="macd" nombre="MACD" nota={lecturaMacd(ind.macd.histograma)}>{f.conSigno(ind.macd.linea)}</Fila>
          <Fila ayuda="senal-macd" nombre="Señal del MACD">{f.conSigno(ind.macd.senal)}</Fila>
          <Fila
            ayuda="atr"
            nombre="ATR (14)"
            nota={ind.atr_pct === null ? undefined : `Se suele mover un ${f.numero(ind.atr_pct)} % por vela`}
          >
            {f.dinero(ind.atr, m)}
          </Fila>
        </Tabla>

        <div className="flex flex-col gap-4">
          <Tabla titulo="Resistencias (frenos por encima, último año)">
            {ficha.resistencias.length === 0 && <Fila nombre="Ninguna detectada">{f.SIN_DATO}</Fila>}
            {ficha.resistencias.map((x, i) => (
              <Fila key={x} ayuda="resistencia" nombre={`Resistencia ${i + 1}`} nota={`${distancia(x)} desde el precio actual`}>
                {f.dinero(x, m)}
              </Fila>
            ))}
          </Tabla>
          <Tabla titulo="Soportes (frenos por debajo, último año)">
            {ficha.soportes.length === 0 && <Fila nombre="Ninguno detectado">{f.SIN_DATO}</Fila>}
            {ficha.soportes.map((x, i) => (
              <Fila key={x} ayuda="soporte" nombre={`Soporte ${i + 1}`} nota={`${distancia(x)} desde el precio actual`}>
                {f.dinero(x, m)}
              </Fila>
            ))}
          </Tabla>
          <Tabla titulo="Volumen y fuerza relativa">
            <Fila ayuda="volumen-relativo" nombre="Volumen de la última sesión" nota="Frente a la media de las 20 anteriores. Con el mercado abierto está incompleto.">
              {ficha.volumen_relativo === null ? f.SIN_DATO : `${f.numero(ficha.volumen_relativo)} veces`}
            </Fila>
            {(["3", "6"] as const).map((k) => (
              <Fila
                key={k}
                ayuda="fuerza-relativa"
                nombre={fr.indice ? `Frente al ${fr.indice}, ${k} meses` : `Frente a su índice, ${k} meses`}
                nota={fr[k] === null ? undefined : fr[k]! >= 0 ? "Lo ha hecho mejor que el índice" : "Lo ha hecho peor que el índice"}
              >
                <Variacion valor={fr[k]} sufijo=" puntos" />
              </Fila>
            ))}
          </Tabla>
        </div>
      </div>
      </div>
    </div>
  )
}

function posicion(precio: number, media: number | null) {
  if (media === null) return "No hay historia suficiente"
  return precio >= media ? "El precio está por encima" : "El precio está por debajo"
}

function lecturaRsi(x: number | null) {
  if (x === null) return "No hay historia suficiente"
  if (x >= 70) return "Por encima de 70: ha subido muy rápido"
  if (x <= 30) return "Por debajo de 30: ha bajado muy rápido"
  return "Entre 30 y 70: sin extremos"
}

function lecturaMacd(h: number | null) {
  if (h === null) return "No hay historia suficiente"
  return h >= 0 ? "Por encima de su señal: impulso a favor" : "Por debajo de su señal: impulso en contra"
}

function Leyenda({ clase, children }: { clase: string; children: React.ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={cn("w-5 border-t-2", clase)} />
      {children}
    </span>
  )
}

function Tabla({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <section className="rounded-md border bg-card">
      <h3 className="border-b px-3 py-2 text-xs font-semibold">{titulo}</h3>
      <dl className="divide-y">{children}</dl>
    </section>
  )
}

function Fila({
  nombre,
  nota,
  ayuda,
  children,
}: {
  nombre: string
  nota?: string
  ayuda?: string
  children: React.ReactNode
}) {
  return (
    <div className="flex items-baseline justify-between gap-4 px-3 py-2">
      <dt>
        {nombre}
        {ayuda && <Ayuda id={ayuda} nombre={nombre} />}
        {nota && <span className="block text-[11px] text-muted-foreground">{nota}</span>}
      </dt>
      <dd className="shrink-0 text-right font-medium">{children}</dd>
    </div>
  )
}
