import { ArrowDown, ArrowUp, LoaderCircle } from "lucide-react"
import { useCallback, useEffect, useState } from "react"

import { Ayuda } from "@/components/Aprender"
import { Button } from "@/components/ui/button"
import * as f from "@/lib/formato"
import { cn } from "@/lib/utils"

type Distancias = { medio: number | null; mediano: number | null; maximo: number | null; minimo: number | null }

export type DatosAnalistas = {
  moneda: string | null
  precio: number | null
  objetivo:
    | ({ analistas: number | null; distancia: Distancias } & Record<"medio" | "mediano" | "maximo" | "minimo", number | null>)
    | null
  consenso: string | null
  valoracion_media: number | null
  reparto: { nombre: string; n: number; pct: number }[] | null
  casas: {
    fecha: string
    casa: string | null
    accion: string | null
    de: string | null
    a: string | null
    objetivo: number | null
    objetivo_previo: number | null
    cambio_objetivo: number | null
  }[]
  ultimo_cambio: string | null
  fuente: string
  consultado: string
}

type Estado =
  | { tipo: "cargando" }
  | { tipo: "error"; mensaje: string; sinCupo: boolean }
  | { tipo: "ok"; datos: DatosAnalistas }

export function Analistas({ simbolo }: { simbolo: string }) {
  const [estado, setEstado] = useState<Estado>({ tipo: "cargando" })
  const [intento, setIntento] = useState(0)
  const reintentar = useCallback(() => setIntento((n) => n + 1), [])

  useEffect(() => {
    const ctrl = new AbortController()
    setEstado({ tipo: "cargando" })
    fetch(`/api/analistas/${encodeURIComponent(simbolo)}`, {
      signal: AbortSignal.any([ctrl.signal, AbortSignal.timeout(60000)]),
    })
      .then(async (r) => {
        const cuerpo = await r.json()
        if (r.ok) setEstado({ tipo: "ok", datos: cuerpo })
        else
          setEstado({
            tipo: "error",
            sinCupo: r.status === 429,
            mensaje: typeof cuerpo.detail === "string" ? cuerpo.detail : "No se ha podido hacer la consulta.",
          })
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

  if (estado.tipo === "cargando")
    return (
      <Aviso icono={<LoaderCircle className="size-6 animate-spin" />}>Trayendo la opinión de los analistas…</Aviso>
    )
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
  return <PanelAnalistas datos={estado.datos} />
}

export function PanelAnalistas({ datos }: { datos: DatosAnalistas }) {
  const [ahora] = useState(Date.now)
  const sinNada = !datos.objetivo && !datos.reparto && datos.casas.length === 0
  return (
    <div className="flex flex-col gap-4">
      {sinNada && (
        <Aviso>
          Yahoo no tiene datos de analistas para esta acción. Suele pasar con empresas pequeñas, que casi nadie sigue.
        </Aviso>
      )}
      {datos.objetivo && <Objetivo datos={datos} o={datos.objetivo} />}
      {datos.reparto && <Recomendaciones datos={datos} reparto={datos.reparto} />}
      {!sinNada && <Casas datos={datos} />}
      <p className="text-[11px] text-muted-foreground">
        Fuente: {datos.fuente}. Consultado {f.antiguedad(datos.consultado, ahora)}. Los precios objetivo son opiniones de
        analistas, que suelen ser optimistas: no son una previsión ni una recomendación.
      </p>
    </div>
  )
}

function Distancia({ valor }: { valor: number | null }) {
  if (valor === null) return <span className="text-muted-foreground">{f.SIN_DATO}</span>
  const Flecha = valor > 0 ? ArrowUp : valor < 0 ? ArrowDown : null
  return (
    <span className={cn("inline-flex items-center gap-0.5", valor > 0 && "text-sube", valor < 0 && "text-baja")}>
      {Flecha && <Flecha className="size-3.5" />}
      {f.conSigno(valor, " %")}
    </span>
  )
}

function Objetivo({ datos, o }: { datos: DatosAnalistas; o: NonNullable<DatosAnalistas["objetivo"]> }) {
  const m = datos.moneda
  const valores = [o.minimo, o.maximo, datos.precio, o.medio].filter((x): x is number => x !== null)
  const bajo = Math.min(...valores)
  const alto = Math.max(...valores)
  const pos = (x: number) => (alto === bajo ? 50 : ((x - bajo) / (alto - bajo)) * 100)
  return (
    <section className="rounded-md border bg-card">
      <h3 className="border-b px-3 py-2 text-xs font-semibold">
        Precio objetivo
        <Ayuda id="precio-objetivo" nombre="precio objetivo" />
      </h3>
      <div className="flex flex-col gap-4 px-3 py-3">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <span className="text-2xl font-semibold">{f.dinero(o.medio, m)}</span>
          <Distancia valor={o.distancia.medio} />
          <span className="text-xs text-muted-foreground">
            objetivo medio{o.analistas ? ` de ${o.analistas} analistas` : ""}
            <Ayuda id="analistas" nombre="analistas" />
          </span>
        </div>

        {o.minimo !== null && o.maximo !== null && (
          <div>
            <div className="relative mx-2 h-6" aria-hidden="true">
              <div className="absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 rounded bg-muted" />
              <div
                className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded bg-primary/40"
                style={{ left: `${pos(o.minimo)}%`, right: `${100 - pos(o.maximo)}%` }}
              />
              {o.medio !== null && (
                <div className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-primary" style={{ left: `${pos(o.medio)}%` }} />
              )}
              {datos.precio !== null && (
                <div className="absolute top-0 h-6 w-0.5 -translate-x-1/2 bg-foreground" style={{ left: `${pos(datos.precio)}%` }} />
              )}
            </div>
            <div className="mt-1 flex flex-wrap justify-between gap-x-4 text-[11px] text-muted-foreground">
              <span>Mínimo {f.dinero(o.minimo, m)}</span>
              <span>
                <span className="mr-1 inline-block size-2 rounded-full bg-primary" />Objetivo medio ·{" "}
                <span className="mr-1 inline-block h-2.5 w-0.5 bg-foreground align-middle" />Precio actual {f.dinero(datos.precio, m)}
              </span>
              <span>Máximo {f.dinero(o.maximo, m)}</span>
            </div>
          </div>
        )}

        <dl className="grid divide-y rounded-md border md:grid-cols-3 md:divide-x md:divide-y-0">
          {([["Mínimo", "minimo"], ["Mediano", "mediano"], ["Máximo", "maximo"]] as const).map(([nombre, k]) => (
            <div key={k} className="flex items-baseline justify-between gap-3 px-3 py-2 md:flex-col md:items-start md:gap-0.5">
              <dt className="text-xs text-muted-foreground">{nombre}</dt>
              <dd className="flex items-baseline gap-2 font-medium">
                {f.dinero(o[k], m)}
                <span className="text-xs font-normal"><Distancia valor={o.distancia[k]} /></span>
              </dd>
            </div>
          ))}
        </dl>
        <p className="text-[11px] text-muted-foreground">
          Los porcentajes comparan cada objetivo con el precio de Yahoo ({f.dinero(datos.precio, m)}).
        </p>
      </div>
    </section>
  )
}

function Recomendaciones({ datos, reparto }: { datos: DatosAnalistas; reparto: NonNullable<DatosAnalistas["reparto"]> }) {
  return (
    <section className="rounded-md border bg-card">
      <h3 className="border-b px-3 py-2 text-xs font-semibold">
        Qué recomiendan
        <Ayuda id="recomendacion-analistas" nombre="recomendación de los analistas" />
      </h3>
      <div className="flex flex-col gap-3 px-3 py-3">
        <div className="flex flex-wrap items-baseline gap-x-6 gap-y-1">
          <span className="text-lg font-semibold">{datos.consenso ?? f.SIN_DATO}</span>
          <span className="text-xs text-muted-foreground">
            Valoración media: {datos.valoracion_media === null ? f.SIN_DATO : f.numero(datos.valoracion_media)} (1 es compra fuerte, 5 es
            venta fuerte)
          </span>
        </div>
        <dl className="flex flex-col gap-1.5">
          {reparto.map((r) => (
            <div key={r.nombre} className="grid grid-cols-[6.5rem_1fr_6rem] items-center gap-3">
              <dt>{r.nombre}</dt>
              <dd className="h-2 rounded bg-muted" aria-hidden="true">
                <div className="h-2 rounded bg-primary" style={{ width: `${r.pct}%` }} />
              </dd>
              <dd className="text-right tabular-nums">
                {r.n} <span className="text-xs text-muted-foreground">({new Intl.NumberFormat("es-ES", { maximumFractionDigits: 0 }).format(r.pct)} %)</span>
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  )
}

function Casas({ datos }: { datos: DatosAnalistas }) {
  const m = datos.moneda
  return (
    <section className="rounded-md border bg-card">
      <h3 className="border-b px-3 py-2 text-xs font-semibold">
        Casas de análisis y cambios recientes
        <Ayuda id="casa-de-analisis" nombre="casa de análisis" />
      </h3>
      {datos.casas.length === 0 ? (
        <p className="px-3 py-3 text-muted-foreground">
          Yahoo no da el detalle por casa para esta acción. Solo hay el resumen de arriba, sin saber quién opina qué.
        </p>
      ) : (
        <>
          <div className="hidden grid-cols-[6rem_12rem_1fr_9rem] gap-x-4 border-b px-3 py-1.5 text-[11px] text-muted-foreground md:grid">
            <span>Fecha</span>
            <span>Casa</span>
            <span>Qué hizo</span>
            <span className="text-right">Objetivo</span>
          </div>
          <ul className="divide-y">
            {datos.casas.map((c, i) => (
              <li
                key={i}
                className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 px-3 py-2 md:grid-cols-[6rem_12rem_1fr_9rem] md:items-start md:gap-x-4"
              >
                <span className="font-medium md:order-2">{c.casa ?? f.SIN_DATO}</span>
                <span className="text-right tabular-nums md:order-4">
                  {c.objetivo === null ? f.SIN_DATO : f.dinero(c.objetivo, m)}
                  {c.cambio_objetivo !== null && (
                    <span className="block text-xs"><Distancia valor={c.cambio_objetivo} /></span>
                  )}
                </span>
                <span className="col-span-2 md:order-3 md:col-span-1">
                  {c.accion ?? f.SIN_DATO}
                  <span className="block text-[11px] text-muted-foreground">
                    {c.de && c.a ? `${c.de} → ${c.a}` : c.a ?? ""}
                  </span>
                </span>
                <span className="col-span-2 text-[11px] text-muted-foreground tabular-nums md:order-1 md:col-span-1 md:text-base md:text-foreground">
                  {f.fecha(c.fecha)}
                </span>
              </li>
            ))}
          </ul>
          <p className="border-t px-3 py-2 text-[11px] text-muted-foreground">
            Últimos {datos.casas.length} cambios que recoge Yahoo; el más reciente es del {f.fecha(datos.ultimo_cambio ?? datos.casas[0].fecha)}.
            El porcentaje de debajo del objetivo es el cambio frente a su objetivo anterior.
          </p>
        </>
      )}
    </section>
  )
}

export function Aviso({ icono, children }: { icono?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-md border border-dashed px-6 py-12 text-center text-muted-foreground">
      {icono}
      <p className="max-w-md">{children}</p>
    </div>
  )
}
