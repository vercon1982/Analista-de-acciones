import { useCallback, useEffect, useState } from "react"

/** Códigos de tu lista de seguimiento (principales y «también cotiza en») y la fila a la que pertenece cada uno. */
export type MapaLista = Record<string, string>

/**
 * Lee la lista una vez y se actualiza si cambia desde la estrella o al importar el archivo.
 * La marca «En tu lista» es un extra: si la lectura falla, simplemente no se pinta nada.
 */
export function useMiLista(): MapaLista {
  const [mapa, setMapa] = useState<MapaLista>({})

  const leer = useCallback(async () => {
    try {
      const r = await fetch("/api/seguimiento/codigos", { signal: AbortSignal.timeout(10000) })
      if (r.ok) setMapa(await r.json())
    } catch {
      /* sin marca */
    }
  }, [])

  useEffect(() => {
    leer()
    window.addEventListener("seguimiento-cambiado", leer)
    return () => window.removeEventListener("seguimiento-cambiado", leer)
  }, [leer])

  return mapa
}
