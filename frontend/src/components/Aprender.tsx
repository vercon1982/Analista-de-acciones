import { CircleHelp, Search } from "lucide-react"
import { useEffect, useState } from "react"

import { GLOSARIO } from "@/lib/glosario"
import { cn } from "@/lib/utils"

const limpiar = (s: string) => s.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "")

/** Icono (?) que lleva a la explicación de un término. */
export function Ayuda({ id, nombre }: { id: string; nombre: string }) {
  return (
    <a
      href={`#aprender/${id}`}
      title={`Qué es: ${nombre}`}
      aria-label={`Qué es: ${nombre}`}
      className="ml-0.5 inline-flex size-6 items-center justify-center rounded-md align-middle text-muted-foreground outline-none hover:text-primary focus-visible:ring-2 focus-visible:ring-ring"
    >
      <CircleHelp className="size-3.5" />
    </a>
  )
}

export function Aprender({ termino }: { termino: string | null }) {
  const [texto, setTexto] = useState("")

  useEffect(() => {
    if (!termino) return
    setTexto("")
    requestAnimationFrame(() => document.getElementById(`t-${termino}`)?.scrollIntoView({ block: "center" }))
  }, [termino])

  const palabras = limpiar(texto).split(/\s+/).filter(Boolean)
  const contiene = (s: string) => palabras.every((p) => limpiar(s).includes(p))
  // Si algún nombre coincide, se enseñan solo esos; si no, se busca también en las explicaciones.
  const hayPorNombre = GLOSARIO.some((g) => g.terminos.some((t) => contiene(t.nombre)))
  const grupos = GLOSARIO.map((g) => ({
    ...g,
    terminos: g.terminos.filter((t) =>
      contiene(hayPorNombre ? t.nombre : [t.nombre, t.que, t.lectura, t.ojo].join(" ")),
    ),
  })).filter((g) => g.terminos.length > 0)

  return (
    <div className="flex flex-1 flex-col gap-5">
      <label className="flex h-9 items-center gap-2 rounded-md border bg-card px-3 focus-within:ring-2 focus-within:ring-ring md:max-w-sm">
        <Search className="size-4 shrink-0 text-muted-foreground" />
        <input
          type="search"
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
          placeholder="Buscar: RSI, soporte, volumen…"
          aria-label="Buscar un término"
          className="min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted-foreground"
        />
      </label>

      {grupos.length === 0 && (
        <p className="rounded-md border border-dashed px-6 py-16 text-center text-muted-foreground">
          No hay ninguna explicación que contenga “{texto.trim()}”. Prueba con otra palabra o con menos letras.
        </p>
      )}

      {grupos.map((g) => (
        <section key={g.grupo} className="flex flex-col gap-2">
          <h2 className="text-xs font-semibold text-muted-foreground">{g.grupo}</h2>
          <div className="grid gap-2 lg:grid-cols-2">
            {g.terminos.map((t) => (
              <article
                key={t.id}
                id={`t-${t.id}`}
                className={cn("rounded-md border bg-card p-3", t.id === termino && "border-primary ring-1 ring-primary")}
              >
                <h3 className="mb-1.5 font-semibold">{t.nombre}</h3>
                <dl className="flex flex-col gap-1.5 text-[13px] leading-relaxed">
                  {([["Qué es", t.que], ["Cómo se lee", t.lectura], ["Ojo", t.ojo]] as const).map(([k, v]) => (
                    <div key={k}>
                      <dt className="inline font-medium">{k}: </dt>
                      <dd className="inline text-muted-foreground">{v}</dd>
                    </div>
                  ))}
                </dl>
              </article>
            ))}
          </div>
        </section>
      ))}
    </div>
  )
}
