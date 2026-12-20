import { LoaderCircle } from "lucide-react"
import { useCallback, useEffect, useState } from "react"

import { Ayuda } from "@/components/Aprender"
import { Button } from "@/components/ui/button"
import * as f from "@/lib/formato"
import { cn } from "@/lib/utils"

type Contraste = { valor: number; presentado: string; coincide: boolean | null } | null

type Ano = {
  cierre: string
  ventas: number | null
  beneficio: number | null
  ventas_sec: Contraste
  beneficio_sec: Contraste
  ventas_var: number | null
  beneficio_var: number | null
  acciones_var: number | null
  margen_bruto: number | null
  margen_operativo: number | null
  margen_neto: number | null
  roic: number | null
  efectivo: number | null
  deuda: number | null
  caja_libre: number | null
  acciones: number | null
}

type Datos = {
  sector: string | null
  industria: string | null
  descripcion: string | null
  financiera: boolean
  moneda: string | null
  moneda_cuentas: string | null
  capitalizacion: number | null
  per: number | null
  per_estimado: number | null
  anos: Ano[]
  fechas: { resultados: string | null; ex_dividendo: string | null; pago_dividendo: string | null }
  sec: "ok" | "no_cubre" | "sin_correo" | "error"
  consultado: string
}

type Estado =
  | { tipo: "cargando" }
  | { tipo: "error"; mensaje: string; sinCupo: boolean }
  | { tipo: "ok"; datos: Datos }

export function Fundamentales({ simbolo }: { simbolo: string }) {
  const [estado, setEstado] = useState<Estado>({ tipo: "cargando" })
  const [intento, setIntento] = useState(0)
  const reintentar = useCallback(() => setIntento((n) => n + 1), [])

  useEffect(() => {
    const ctrl = new AbortController()
    setEstado({ tipo: "cargando" })
    fetch(`/api/fundamentales/${encodeURIComponent(simbolo)}`, {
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
          setEstado({ tipo: "error", sinCupo: false, mensaje: "No ha llegado respuesta. Prueba dentro de un momento." })
      })
    return () => ctrl.abort()
  }, [simbolo, intento])

  if (estado.tipo === "cargando")
    return (
      <Aviso>
        <LoaderCircle className="size-6 animate-spin" />
        Trayendo las cuentas de {simbolo}…
      </Aviso>
    )
  if (estado.tipo === "error")
    return (
      <Aviso>
        <span className="font-medium text-foreground">{estado.sinCupo ? "Sin cupo por ahora" : "No se ha podido mostrar"}</span>
        <span className="max-w-md">{estado.mensaje}</span>
        <Button variant="outline" onClick={reintentar}>Reintentar</Button>
      </Aviso>
    )
  return <Vista d={estado.datos} />
}

function Aviso({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-md border border-dashed px-6 py-16 text-center text-muted-foreground">
      {children}
    </div>
  )
}

const entero = new Intl.NumberFormat("es-ES", {
  maximumFractionDigits: 0,
  useGrouping: "always",
} as unknown as Intl.NumberFormatOptions)

function millones(x: number | null, moneda: string | null) {
  if (x === null) return f.SIN_DATO
  const simbolo = moneda === "EUR" ? "€" : moneda === "USD" ? "$" : (moneda ?? "")
  return `${entero.format(x / 1e6).replace("-", "−")} M ${simbolo}`.trim()
}

const pct = (x: number | null) => (x === null ? f.SIN_DATO : `${f.numero(x).replace("-", "−")} %`)

function Var({ x }: { x: number | null }) {
  if (x === null) return <span className="text-muted-foreground">{f.SIN_DATO}</span>
  return (
    <span className={cn(x > 0 && "text-sube", x < 0 && "text-baja")}>
      {x > 0 ? "↑ " : x < 0 ? "↓ " : ""}
      {f.conSigno(x, " %")}
    </span>
  )
}

type FilaDef = { nombre: string; ayuda: string; celda: (a: Ano) => React.ReactNode }

function TablaAnual({ titulo, pregunta, anos, filas, nota }: {
  titulo: string
  pregunta: string
  anos: Ano[]
  filas: FilaDef[]
  nota?: string
}) {
  return (
    <section className="rounded-md border bg-card">
      <header className="border-b px-3 py-2">
        <h3 className="text-xs font-semibold">{titulo}</h3>
        <p className="text-[11px] text-muted-foreground">{pregunta}</p>
      </header>
      {anos.length === 0 ? (
        <p className="px-3 py-4 text-muted-foreground">{f.SIN_DATO}: Yahoo no tiene cuentas anuales de esta empresa.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[34rem] border-collapse">
            <thead>
              <tr className="text-[11px] text-muted-foreground">
                <th className="px-3 py-1.5 text-left font-normal">Año terminado el</th>
                {anos.map((a) => (
                  <th key={a.cierre} className="px-3 py-1.5 text-right font-normal">{f.fecha(a.cierre)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filas.map((fila) => (
                <tr key={fila.nombre} className="border-t">
                  <th scope="row" className="px-3 py-2 text-left font-normal">
                    {fila.nombre}
                    <Ayuda id={fila.ayuda} nombre={fila.nombre} />
                  </th>
                  {anos.map((a) => (
                    <td key={a.cierre} className="px-3 py-2 text-right font-medium whitespace-nowrap">{fila.celda(a)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {nota && <p className="border-t px-3 py-2 text-[11px] text-muted-foreground">{nota}</p>}
    </section>
  )
}

function conSec(valor: number | null, sec: Contraste, moneda: string | null) {
  return (
    <>
      {millones(valor, moneda)}
      {sec && (
        <span className="block text-[11px] font-normal text-muted-foreground" title={`Presentado a la SEC el ${f.fecha(sec.presentado)}`}>
          {sec.coincide === true ? "Coincide con la SEC" : `SEC: ${millones(sec.valor, "USD")}`}
        </span>
      )}
    </>
  )
}

const TEXTO_SEC = {
  ok: "Ventas y beneficio contrastados con las cuentas anuales presentadas a la SEC (informes 10-K).",
  no_cubre: "La SEC no tiene cuentas anuales comparables de esta empresa. Todas las cifras son de Yahoo, sin contrastar.",
  sin_correo: "No se ha consultado la SEC: falta el correo, que se pone en Ajustes (el engranaje de arriba a la derecha). Todas las cifras son de Yahoo.",
  error: "La SEC no ha respondido ahora mismo. Todas las cifras son de Yahoo, sin contrastar.",
}

function Vista({ d }: { d: Datos }) {
  const m = d.moneda_cuentas
  const banco = d.financiera
  const noAplica = <span className="font-normal text-muted-foreground">No aplica</span>
  const fechaO = (x: string | null) => (x ? f.fecha(x) : f.SIN_DATO)

  return (
    <div className="flex flex-col gap-4">
      <div className="rounded-md border bg-card px-3 py-2 text-[11px] text-muted-foreground">
        Fuente: Yahoo Finance (yfinance), consultado el {f.fechaHora(d.consultado)}. Cuentas anuales en millones
        {m ? ` de ${m}` : ""}. {TEXTO_SEC[d.sec]}
        <Ayuda id="sec" nombre="la SEC" />
      </div>

      {banco && (
        <div className="rounded-md border border-primary/50 bg-card px-3 py-2 text-xs">
          Es una empresa financiera (banco, aseguradora o similar). Su negocio es manejar dinero, así que la deuda, la
          caja y el ROIC no se leen como en el resto de empresas y aparecen como “No aplica”.
        </div>
      )}

      <section className="rounded-md border bg-card">
        <header className="border-b px-3 py-2">
          <h3 className="text-xs font-semibold">Tamaño y valoración</h3>
          <p className="text-[11px] text-muted-foreground">¿Cómo de grande es? ¿Está cara o barata?</p>
        </header>
        <dl className="divide-y">
          <Fila nombre="Valor en bolsa" ayuda="capitalizacion">{millones(d.capitalizacion, d.moneda)}</Fila>
          <Fila nombre="PER (último año)" ayuda="per" nota={d.per === null ? "No se calcula si la empresa pierde dinero o falta el dato" : undefined}>
            {f.numero(d.per)}
          </Fila>
          <Fila nombre="PER estimado (próximo año)" ayuda="per-estimado" nota="Con el beneficio que esperan los analistas">
            {f.numero(d.per_estimado)}
          </Fila>
          <Fila nombre="Sector" ayuda="sector">{d.sector ?? f.SIN_DATO}</Fila>
          <Fila nombre="Industria" ayuda="sector">{d.industria ?? f.SIN_DATO}</Fila>
        </dl>
        {d.descripcion && (
          <details className="border-t px-3 py-2">
            <summary className="cursor-pointer text-xs font-medium">A qué se dedica (texto de Yahoo, en inglés)</summary>
            <p lang="en" className="mt-2 text-[13px] leading-relaxed text-muted-foreground">{d.descripcion}</p>
          </details>
        )}
      </section>

      <TablaAnual titulo="Crecimiento" pregunta="¿Vende y gana cada vez más?" anos={d.anos} filas={[
        { nombre: "Ventas", ayuda: "ventas", celda: (a) => conSec(a.ventas, a.ventas_sec, m) },
        { nombre: "Cambio en ventas", ayuda: "crecimiento", celda: (a) => <Var x={a.ventas_var} /> },
        { nombre: "Beneficio neto", ayuda: "beneficio-neto", celda: (a) => conSec(a.beneficio, a.beneficio_sec, m) },
        { nombre: "Cambio en beneficio", ayuda: "crecimiento", celda: (a) => <Var x={a.beneficio_var} /> },
      ]} />

      <TablaAnual titulo="Rentabilidad" pregunta="¿Gana dinero de verdad?" anos={d.anos}
        nota="Márgenes y ROIC calculados por la app con las cifras de Yahoo."
        filas={[
          { nombre: "Margen bruto", ayuda: "margen-bruto", celda: (a) => (banco ? noAplica : pct(a.margen_bruto)) },
          { nombre: "Margen operativo", ayuda: "margen-operativo", celda: (a) => (banco ? noAplica : pct(a.margen_operativo)) },
          { nombre: "Margen neto", ayuda: "margen-neto", celda: (a) => pct(a.margen_neto) },
          { nombre: "ROIC", ayuda: "roic", celda: (a) => (banco ? noAplica : pct(a.roic)) },
        ]} />

      <TablaAnual titulo="Caja y deuda" pregunta="¿Puede aguantar un mal año?" anos={d.anos} filas={[
        { nombre: "Dinero disponible", ayuda: "efectivo", celda: (a) => (banco ? noAplica : millones(a.efectivo, m)) },
        { nombre: "Deuda total", ayuda: "deuda", celda: (a) => (banco ? noAplica : millones(a.deuda, m)) },
        { nombre: "Caja libre", ayuda: "caja-libre", celda: (a) => (banco ? noAplica : millones(a.caja_libre, m)) },
      ]} />

      <TablaAnual titulo="Dilución" pregunta="¿Me están quitando trozo de tarta?" anos={d.anos}
        nota="Si el número de acciones sube, cada acción tuya es un trozo más pequeño de la empresa. Si baja, es más grande."
        filas={[
          { nombre: "Acciones que existen", ayuda: "dilucion", celda: (a) => (a.acciones === null ? f.SIN_DATO : `${entero.format(a.acciones / 1e6)} M`) },
          { nombre: "Cambio", ayuda: "dilucion", celda: (a) => (a.acciones_var === null ? f.SIN_DATO : f.conSigno(a.acciones_var, " %")) },
        ]} />

      <section className="rounded-md border bg-card">
        <header className="border-b px-3 py-2">
          <h3 className="text-xs font-semibold">Fechas</h3>
          <p className="text-[11px] text-muted-foreground">Según Yahoo. Pueden ser estimadas o cambiar; puede que alguna ya haya pasado.</p>
        </header>
        <dl className="divide-y">
          <Fila nombre="Presentación de resultados" ayuda="resultados">{fechaO(d.fechas.resultados)}</Fila>
          <Fila nombre="Fecha ex dividendo" ayuda="ex-dividendo">{fechaO(d.fechas.ex_dividendo)}</Fila>
          <Fila nombre="Pago del dividendo" ayuda="dividendo">{fechaO(d.fechas.pago_dividendo)}</Fila>
        </dl>
      </section>
    </div>
  )
}

function Fila({ nombre, ayuda, nota, children }: { nombre: string; ayuda: string; nota?: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 px-3 py-2">
      <dt>
        {nombre}
        <Ayuda id={ayuda} nombre={nombre} />
        {nota && <span className="block text-[11px] text-muted-foreground">{nota}</span>}
      </dt>
      <dd className="text-right font-medium">{children}</dd>
    </div>
  )
}
