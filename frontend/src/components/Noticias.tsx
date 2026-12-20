import { LoaderCircle } from "lucide-react"
import { useCallback, useEffect, useState } from "react"

import { Ayuda } from "@/components/Aprender"
import { Button } from "@/components/ui/button"
import * as f from "@/lib/formato"

export type DatosCnmv = {
  estado: "ok" | "parcial" | "error" | "sin_nombre"
  avisos: { fecha: string; tipo: string; tema: string | null; resumen: string | null; url: string | null }[]
  desde: string | null
  fuente: string
  consultado: string
}

export type DatosDirectivosCnmv = {
  estado: "ok" | "vacio" | "sin_coincidencia" | "sin_nombre" | "error"
  registros: { fecha: string; declarante: string; relacion: string; registro: string | null; url: string | null }[]
  fuente: string
  consultado: string
}

export type DatosNoticias = {
  cnmv?: DatosCnmv | null
  directivos_cnmv?: DatosDirectivosCnmv | null
  prensa: { titulo: string; resumen: string | null; fecha: string; medio: string | null; url: string | null }[]
  prensa_error: boolean
  oficiales: { fecha: string; formulario: string; tipo: string; asunto: string | null; url: string }[]
  directivos: {
    fecha: string
    url: string
    detalle: {
      nombre: string | null
      cargo: string | null
      operaciones: { tipo: string; acciones: number; precio: number | null }[]
    } | null
  }[]
  sec: "ok" | "no_cubre" | "sin_correo" | "error"
  fuente_prensa: string
  fuente_oficial: string
  consultado: string
}

type Estado =
  | { tipo: "cargando" }
  | { tipo: "error"; mensaje: string; sinCupo: boolean }
  | { tipo: "ok"; datos: DatosNoticias }

export function Noticias({ simbolo }: { simbolo: string }) {
  const [estado, setEstado] = useState<Estado>({ tipo: "cargando" })
  const [intento, setIntento] = useState(0)
  const reintentar = useCallback(() => setIntento((n) => n + 1), [])

  useEffect(() => {
    const ctrl = new AbortController()
    setEstado({ tipo: "cargando" })
    fetch(`/api/noticias/${encodeURIComponent(simbolo)}`, {
      signal: AbortSignal.any([ctrl.signal, AbortSignal.timeout(90000)]),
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
    return <Aviso icono={<LoaderCircle className="size-6 animate-spin" />}>Buscando noticias y documentos oficiales…</Aviso>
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
  return <PanelNoticias datos={estado.datos} />
}

const MOTIVO: Record<DatosNoticias["sec"], string> = {
  ok: "",
  no_cubre:
    "La SEC solo cubre empresas de Estados Unidos, y esta no cotiza allí con este código (o es un fondo cotizado, que no presenta estos documentos). De las españolas no hay todavía una fuente oficial en la app.",
  sin_correo: "Falta configurar el correo de la SEC. Se pone en Ajustes, el engranaje de arriba a la derecha.",
  error: "La SEC no ha respondido ahora. Inténtalo de nuevo dentro de un momento.",
}

const numero0 = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 0 }) // igual que el español, pero también separa los miles de cuatro cifras (2.398)

function Enlace({ url, children }: { url: string | null; children: React.ReactNode }) {
  if (!url) return <>{children}</>
  return (
    <a href={url} target="_blank" rel="noreferrer noopener" className="underline underline-offset-2 hover:text-primary">
      {children}
    </a>
  )
}

export function PanelNoticias({ datos }: { datos: DatosNoticias }) {
  const [ahora] = useState(Date.now)
  const ok = datos.sec === "ok"
  return (
    <div className="flex flex-col gap-4">
      {datos.cnmv ? (
        <>
          <BloqueCnmv datos={datos.cnmv} />
          {datos.directivos_cnmv && <BloqueDirectivosCnmv datos={datos.directivos_cnmv} ahora={ahora} />}
        </>
      ) : (
      <>
      <Bloque titulo="Hechos oficiales (SEC)" ayuda="hechos-oficiales" nombre="hechos oficiales">
        {!ok ? (
          <Vacio>{MOTIVO[datos.sec]}</Vacio>
        ) : datos.oficiales.length === 0 ? (
          <Vacio>Ningún documento oficial reciente.</Vacio>
        ) : (
          <ul className="divide-y">
            {datos.oficiales.map((o, i) => (
              <li key={i} className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 px-3 py-2 md:grid-cols-[6rem_1fr_6rem] md:gap-x-4">
                <span className="col-span-2 text-[11px] text-muted-foreground tabular-nums md:col-span-1 md:text-base md:text-foreground">
                  {f.fecha(o.fecha)}
                </span>
                <span>
                  <span className="font-medium">{o.tipo}</span>
                  {o.asunto && <span className="block text-muted-foreground">{o.asunto}</span>}
                </span>
                <span className="text-right text-xs text-muted-foreground">
                  <Enlace url={o.url}>Ver {o.formulario}</Enlace>
                </span>
              </li>
            ))}
          </ul>
        )}
      </Bloque>

      <Bloque titulo="Operaciones de directivos (SEC, formulario 4)" ayuda="operaciones-directivos" nombre="operaciones de directivos">
        {!ok ? (
          <Vacio>{MOTIVO[datos.sec]}</Vacio>
        ) : datos.directivos.length === 0 ? (
          <Vacio>Ninguna operación reciente de directivos.</Vacio>
        ) : (
          <>
            <ul className="divide-y">
              {datos.directivos.map((d, i) => (
                <li key={i} className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 px-3 py-2 md:grid-cols-[6rem_1fr_6rem] md:gap-x-4">
                  <span className="col-span-2 text-[11px] text-muted-foreground tabular-nums md:col-span-1 md:text-base md:text-foreground">
                    {f.fecha(d.fecha)}
                  </span>
                  <span>
                    <span className="font-medium">{d.detalle?.nombre ?? "Directivo"}</span>
                    {d.detalle?.cargo && <span className="text-muted-foreground"> · {d.detalle.cargo}</span>}
                    <span className="block text-muted-foreground">
                      {d.detalle
                        ? d.detalle.operaciones
                            .map(
                              (o) =>
                                `${o.tipo} de ${numero0.format(o.acciones)} acciones${o.precio ? ` a ${f.dinero(o.precio, "USD")}` : ""}`,
                            )
                            .join("; ")
                        : "No se ha podido leer el detalle"}
                    </span>
                  </span>
                  <span className="text-right text-xs text-muted-foreground">
                    <Enlace url={d.url}>Ver formulario</Enlace>
                  </span>
                </li>
              ))}
            </ul>
            <p className="border-t px-3 py-2 text-[11px] text-muted-foreground">
              Una venta de un directivo no es por sí sola una mala señal: muchas están planificadas de antemano o sirven para
              pagar impuestos. Las compras con su propio dinero suelen decir más.
            </p>
          </>
        )}
      </Bloque>

      </>
      )}

      <Bloque titulo="Prensa (Yahoo Finance)" ayuda="titulares" nombre="titulares de prensa">
        {datos.prensa_error ? (
          <Vacio>No se han podido traer los titulares. Inténtalo de nuevo dentro de un momento.</Vacio>
        ) : datos.prensa.length === 0 ? (
          <Vacio>Yahoo no tiene noticias recientes de esta acción.</Vacio>
        ) : (
          <>
            <ul className="divide-y">
              {datos.prensa.map((n, i) => (
                <li key={i} className="px-3 py-2">
                  <div className="text-[11px] text-muted-foreground">
                    {f.fechaHora(n.fecha)}
                    {n.medio && ` · ${n.medio}`}
                  </div>
                  <div className="font-medium"><Enlace url={n.url}>{n.titulo}</Enlace></div>
                  {n.resumen && <p className="text-muted-foreground">{n.resumen}</p>}
                </li>
              ))}
            </ul>
            <p className="border-t px-3 py-2 text-[11px] text-muted-foreground">
              Son titulares de prensa, en inglés: crónica u opinión de los medios, no hechos comprobados. Fíate más de lo que
              figura en los hechos oficiales.
            </p>
          </>
        )}
      </Bloque>

      <p className="text-[11px] text-muted-foreground">
        Fuentes: {datos.fuente_prensa}; {datos.cnmv ? datos.cnmv.fuente : datos.fuente_oficial}. Consultado {f.antiguedad(datos.consultado, ahora)}.
      </p>
    </div>
  )
}

const MENSAJE_CNMV: Record<"sin_nombre" | "error", string> = {
  sin_nombre: "No he podido saber el nombre oficial de la empresa para reconocerla en la CNMV. Inténtalo de nuevo dentro de un momento.",
  error: "La CNMV no ha respondido ahora. Inténtalo de nuevo dentro de un momento.",
}

function BloqueCnmv({ datos }: { datos: DatosCnmv }) {
  const falla = datos.estado === "sin_nombre" || datos.estado === "error"
  return (
    <Bloque titulo="Avisos oficiales (CNMV)" ayuda="hechos-oficiales-cnmv" nombre="avisos oficiales de la CNMV">
      {datos.avisos.length === 0 ? (
        <Vacio>
          {falla
            ? MENSAJE_CNMV[datos.estado as "sin_nombre" | "error"]
            : "Ningún aviso guardado de esta empresa todavía. Que esté vacío no significa que no haya pasado nada."}
        </Vacio>
      ) : (
        <>
          {falla && <p className="border-b px-3 py-2 text-[11px] text-muted-foreground">{MENSAJE_CNMV[datos.estado as "sin_nombre" | "error"]} Se muestran los que ya estaban guardados.</p>}
          <ul className="divide-y">
            {datos.avisos.map((a, i) => (
              <li key={i} className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 px-3 py-2 md:grid-cols-[9rem_1fr_6rem] md:gap-x-4">
                <span className="col-span-2 text-[11px] text-muted-foreground tabular-nums md:col-span-1 md:text-base md:text-foreground">
                  {f.fechaHora(a.fecha)}
                </span>
                <span>
                  <span className="font-medium">{a.tema ?? a.tipo}</span>
                  {a.tema && a.tema !== a.tipo && <span className="block text-[11px] text-muted-foreground">{a.tipo}</span>}
                  {a.resumen && <span className="block text-muted-foreground">{a.resumen}</span>}
                </span>
                <span className="text-right text-xs text-muted-foreground">
                  <Enlace url={a.url}>Ver aviso</Enlace>
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="border-t px-3 py-2 text-[11px] text-muted-foreground">
        {datos.estado === "parcial" && "Uno de los dos canales de la CNMV no ha respondido ahora, así que puede faltar algún aviso. "}
        La CNMV solo publica los avisos de las últimas horas de todo el mercado. La app guarda en tu equipo los de las
        empresas que consultas{datos.desde ? `, desde el ${f.fecha(datos.desde)}` : ""}; lo anterior no aparece.
        Las notificaciones de directivos van en el bloque de abajo.
      </p>
    </Bloque>
  )
}

const MENSAJE_DIRECTIVOS: Record<"sin_coincidencia" | "sin_nombre" | "error", string> = {
  sin_coincidencia: "Sin dato: la CNMV ha devuelto notificaciones, pero no puedo asegurar que sean de esta empresa, así que no las enseño.",
  sin_nombre: "Sin dato: no he podido saber el nombre oficial de la empresa para buscarla en la CNMV. Inténtalo de nuevo dentro de un momento.",
  error: "Sin dato: la CNMV no ha respondido ahora o ha cambiado su página. Inténtalo de nuevo dentro de un momento.",
}

function BloqueDirectivosCnmv({ datos, ahora }: { datos: DatosDirectivosCnmv; ahora: number }) {
  const falla = datos.estado === "sin_coincidencia" || datos.estado === "sin_nombre" || datos.estado === "error"
  return (
    <Bloque titulo="Notificaciones de directivos (CNMV)" ayuda="notificaciones-directivos-cnmv" nombre="notificaciones de directivos de la CNMV">
      {datos.registros.length === 0 ? (
        <Vacio>{falla ? MENSAJE_DIRECTIVOS[datos.estado as "sin_coincidencia" | "sin_nombre" | "error"] : "Sin notificaciones recientes."}</Vacio>
      ) : (
        <>
          {falla && (
            <p className="border-b px-3 py-2 text-[11px] text-muted-foreground">
              {MENSAJE_DIRECTIVOS[datos.estado as "sin_coincidencia" | "sin_nombre" | "error"]} Se muestra lo último que se consiguió leer.
            </p>
          )}
          <ul className="divide-y">
            {datos.registros.map((r, i) => (
              <li key={r.registro ?? i} className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 px-3 py-2 md:grid-cols-[6rem_1fr_9rem] md:gap-x-4">
                <span className="col-span-2 text-[11px] text-muted-foreground tabular-nums md:col-span-1 md:text-base md:text-foreground">
                  {f.fecha(r.fecha)}
                </span>
                <span>
                  <span className="font-medium">{r.declarante}</span>
                  <span className="block text-[11px] text-muted-foreground">{r.relacion}</span>
                </span>
                <span className="text-right text-xs text-muted-foreground">
                  <Enlace url={r.url}>Ver documento</Enlace>
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
      <p className="border-t px-3 py-2 text-[11px] text-muted-foreground">
        Este listado NO dice si fue una compra o una venta ni el importe: eso solo viene dentro del documento oficial. Son
        las últimas notificaciones registradas en la CNMV, de directivos y personas vinculadas. Fuente: {datos.fuente}.
        Consultado {f.antiguedad(datos.consultado, ahora)}; se reutiliza unas horas para no repetir la consulta.
      </p>
    </Bloque>
  )
}

function Bloque({ titulo, ayuda, nombre, children }: { titulo: string; ayuda: string; nombre: string; children: React.ReactNode }) {
  return (
    <section className="rounded-md border bg-card">
      <h3 className="border-b px-3 py-2 text-xs font-semibold">
        {titulo}
        <Ayuda id={ayuda} nombre={nombre} />
      </h3>
      {children}
    </section>
  )
}

function Vacio({ children }: { children: React.ReactNode }) {
  return <p className="px-3 py-3 text-muted-foreground">{children}</p>
}

function Aviso({ icono, children }: { icono?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-md border border-dashed px-6 py-12 text-center text-muted-foreground">
      {icono}
      <p className="max-w-md">{children}</p>
    </div>
  )
}
