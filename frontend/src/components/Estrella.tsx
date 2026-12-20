import { LoaderCircle, Star } from "lucide-react"
import { useCallback, useEffect, useRef, useState } from "react"

import { cn } from "@/lib/utils"

const CABECERA = { "X-Radar": "1" }

type Estado = "cargando" | "si" | "no" | "error"

/** Estrella para añadir o quitar una acción de la lista de seguimiento. */
export function Estrella({ simbolo }: { simbolo: string }) {
  const [estado, setEstado] = useState<Estado>("cargando")
  const [ocupada, setOcupada] = useState(false)
  const [mensaje, setMensaje] = useState<string | null>(null)
  const vivo = useRef(true)

  const leer = useCallback(async () => {
    try {
      const r = await fetch("/api/seguimiento/codigos", { signal: AbortSignal.timeout(10000) })
      if (!r.ok) throw new Error("codigos")
      const mapa: Record<string, string> = await r.json()
      if (vivo.current) setEstado(simbolo in mapa ? "si" : "no")
    } catch {
      if (vivo.current) setEstado("error")
    }
  }, [simbolo])

  useEffect(() => {
    vivo.current = true
    setMensaje(null)
    setEstado("cargando")
    leer()
    // Si la lista cambia desde otro sitio (por ejemplo al importar el archivo), la estrella se actualiza.
    window.addEventListener("seguimiento-cambiado", leer)
    return () => {
      vivo.current = false
      window.removeEventListener("seguimiento-cambiado", leer)
    }
  }, [leer])

  async function pulsar() {
    if (ocupada || estado === "cargando") return
    setOcupada(true)
    setMensaje(null)
    const anadir = estado !== "si"
    try {
      const r = await fetch(`/api/seguimiento/${encodeURIComponent(simbolo)}`, {
        method: anadir ? "PUT" : "DELETE",
        headers: CABECERA,
        signal: AbortSignal.timeout(30000),
      })
      if (!r.ok) {
        const cuerpo = await r.json().catch(() => ({}))
        throw new Error(typeof cuerpo.detail === "string" ? cuerpo.detail : "No se ha podido guardar el cambio.")
      }
      if (vivo.current) setEstado(anadir ? "si" : "no")
      window.dispatchEvent(new Event("seguimiento-cambiado"))
    } catch (e) {
      if (vivo.current) setMensaje(e instanceof Error && e.name !== "TimeoutError" ? e.message : "No ha llegado respuesta. Prueba de nuevo.")
    } finally {
      if (vivo.current) setOcupada(false)
    }
  }

  const en = estado === "si"
  const etiqueta = en ? `Quitar ${simbolo} de tu lista de seguimiento` : `Añadir ${simbolo} a tu lista de seguimiento`
  return (
    <span className="inline-flex items-center gap-2">
      <button
        type="button"
        onClick={pulsar}
        disabled={ocupada || estado === "cargando" || estado === "error"}
        aria-pressed={en}
        aria-label={etiqueta}
        title={estado === "error" ? "No se ha podido leer tu lista de seguimiento" : etiqueta}
        className={cn(
          "inline-flex size-8 items-center justify-center rounded-md text-muted-foreground outline-none hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50",
          en && "text-primary hover:text-primary",
        )}
      >
        {ocupada || estado === "cargando" ? (
          <LoaderCircle className="size-4 animate-spin" />
        ) : (
          <Star className={cn("size-4", en && "fill-current")} />
        )}
      </button>
      {mensaje && (
        <span role="alert" className="text-xs text-destructive">
          {mensaje}
        </span>
      )}
    </span>
  )
}
