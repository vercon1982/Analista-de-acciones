import { Star } from "lucide-react"

import { Ayuda } from "@/components/Aprender"
import type { MapaLista } from "@/lib/milista"

/** Pequeña marca para las empresas que ya tienes en tu lista de seguimiento. No pinta nada si no está. */
export function MarcaLista({ simbolo, mapa }: { simbolo: string; mapa: MapaLista }) {
  const principal = mapa[simbolo]
  if (!principal) return null
  return (
    <span className="inline-flex items-center align-middle">
      <span
        className="inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-medium text-foreground"
        title={principal === simbolo ? "Esta empresa está en tu lista de seguimiento" : `Está en tu lista de seguimiento como ${principal}`}
      >
        <Star className="size-3" aria-hidden />
        En tu lista
      </span>
      <Ayuda id="en-tu-lista" nombre="En tu lista" />
    </span>
  )
}
