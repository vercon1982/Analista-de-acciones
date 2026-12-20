import { useCallback, useEffect, useState } from "react"

export type EstadoAjustes = {
  correo: { configurado: boolean; enmascarado: string | null }
  claude: { instalado: boolean }
  aviso: { aceptado: boolean; fecha: string | null }
}

/** Lo que la app sabe de su propia configuración. Se vuelve a leer cuando algo cambia desde otra pantalla. */
export function useAjustes() {
  const [estado, setEstado] = useState<EstadoAjustes | null>(null)
  const [error, setError] = useState(false)

  const leer = useCallback(async () => {
    try {
      const r = await fetch("/api/ajustes", { signal: AbortSignal.timeout(10000) })
      if (!r.ok) throw new Error("ajustes")
      setEstado(await r.json())
      setError(false)
    } catch {
      setError(true)
    }
  }, [])

  useEffect(() => {
    leer()
    window.addEventListener("ajustes-cambiados", leer)
    return () => window.removeEventListener("ajustes-cambiados", leer)
  }, [leer])

  return { estado, error, leer }
}
