import { TriangleAlert } from "lucide-react"

import { useAjustes } from "@/lib/ajustes"

/** Franja bajo el menú que solo sale si falta algo para usar la app. No sale en la propia pantalla de Ajustes. */
export function AvisoInicial({ enAjustes }: { enAjustes: boolean }) {
  const { estado } = useAjustes()
  if (!estado || enAjustes) return null
  const faltas: string[] = []
  if (!estado.correo.configurado) faltas.push("poner tu correo para la SEC")
  if (!estado.aviso.aceptado) faltas.push("leer el aviso de uso")
  if (faltas.length === 0) return null
  return (
    <div role="status" className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b bg-accent/50 px-4 py-2 text-sm md:px-6">
      <TriangleAlert className="size-4 shrink-0" aria-hidden />
      <span>Antes de empezar te falta {faltas.join(" y ")}.</span>
      <a href="#ajustes" className="font-medium text-primary underline underline-offset-2">
        Ir a Ajustes
      </a>
    </div>
  )
}
