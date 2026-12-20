import { Search } from "lucide-react"
import { useEffect, useRef, useState } from "react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

type Sugerencia = { simbolo: string; nombre: string; bolsa: string | null }

type Lista =
  | { tipo: "cerrada" }
  | { tipo: "buscando" }
  | { tipo: "error"; mensaje: string }
  | { tipo: "ok"; items: Sugerencia[] }

async function pedir(texto: string, signal: AbortSignal): Promise<Lista> {
  try {
    const r = await fetch(`/api/buscar?q=${encodeURIComponent(texto)}`, {
      signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
    })
    const datos = await r.json()
    if (r.ok) return { tipo: "ok", items: datos }
    return { tipo: "error", mensaje: typeof datos.detail === "string" ? datos.detail : "No se ha podido buscar." }
  } catch {
    return { tipo: "error", mensaje: "No ha llegado respuesta del buscador." }
  }
}

export function Buscador({
  onElegir,
  boton = "Buscar",
  vaciar = false,
  ocupado = false,
}: {
  onElegir: (simbolo: string) => void
  boton?: string
  vaciar?: boolean
  ocupado?: boolean
}) {
  const [texto, setTexto] = useState("")
  const [lista, setLista] = useState<Lista>({ tipo: "cerrada" })
  const [marcada, setMarcada] = useState(-1)
  const peticion = useRef<AbortController | null>(null)
  const espera = useRef<number | undefined>(undefined)

  useEffect(
    () => () => {
      clearTimeout(espera.current)
      peticion.current?.abort()
    },
    [],
  )

  function cerrar() {
    clearTimeout(espera.current)
    peticion.current?.abort()
    setLista({ tipo: "cerrada" })
    setMarcada(-1)
  }

  function escribir(valor: string) {
    cerrar()
    setTexto(valor)
    if (valor.trim().length < 2) return
    espera.current = window.setTimeout(async () => {
      const ctrl = new AbortController()
      peticion.current = ctrl
      setLista({ tipo: "buscando" })
      const res = await pedir(valor.trim(), ctrl.signal)
      if (!ctrl.signal.aborted) setLista(res)
    }, 350)
  }

  function elegir(simbolo: string) {
    cerrar()
    setTexto(vaciar ? "" : simbolo)
    onElegir(simbolo)
  }

  async function enviar(e: React.FormEvent) {
    e.preventDefault()
    const escrito = texto.trim()
    if (!escrito) return
    if (lista.tipo === "ok" && marcada >= 0) return elegir(lista.items[marcada].simbolo)
    const codigo = escrito.toUpperCase()
    if (codigo.includes(".")) return elegir(codigo)
    let res = lista
    if (res.tipo !== "ok") {
      cerrar()
      const ctrl = new AbortController()
      peticion.current = ctrl
      setLista({ tipo: "buscando" })
      res = await pedir(escrito, ctrl.signal)
      if (ctrl.signal.aborted) return
    }
    // Si son unas siglas exactas, o el buscador no responde, se abre lo escrito.
    if (res.tipo !== "ok" || res.items.length === 0 || res.items.some((s) => s.simbolo === codigo)) return elegir(codigo)
    elegir(res.items[0].simbolo)
  }

  function tecla(e: React.KeyboardEvent) {
    if (e.key === "Escape") return cerrar()
    if (lista.tipo !== "ok" || lista.items.length === 0) return
    const n = lista.items.length
    if (e.key === "ArrowDown") {
      e.preventDefault()
      setMarcada((marcada + 1) % n)
    } else if (e.key === "ArrowUp") {
      e.preventDefault()
      setMarcada(marcada <= 0 ? n - 1 : marcada - 1)
    }
  }

  return (
    <form onSubmit={enviar} className="flex gap-2">
      <div
        className="relative min-w-0 flex-1 md:max-w-md"
        onBlur={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node | null)) cerrar()
        }}
      >
        <label className="flex h-9 items-center gap-2 rounded-md border bg-card px-3 focus-within:ring-2 focus-within:ring-ring">
          <Search className="size-4 shrink-0 text-muted-foreground" />
          <input
            value={texto}
            onChange={(e) => escribir(e.target.value)}
            onKeyDown={tecla}
            placeholder="Nombre o siglas: Inditex, AAPL…"
            role="combobox"
            aria-label="Nombre o siglas de la acción"
            aria-expanded={lista.tipo !== "cerrada"}
            aria-controls="sugerencias"
            aria-autocomplete="list"
            aria-activedescendant={marcada >= 0 ? `sugerencia-${marcada}` : undefined}
            autoComplete="off"
            maxLength={60}
            spellCheck={false}
            className="min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted-foreground"
          />
        </label>
        {lista.tipo !== "cerrada" && (
          <div
            id="sugerencias"
            role="listbox"
            className="absolute inset-x-0 top-full z-20 mt-1 overflow-hidden rounded-md border bg-card shadow-md"
          >
            {lista.tipo === "buscando" && <p className="px-3 py-2 text-xs text-muted-foreground">Buscando…</p>}
            {lista.tipo === "error" && <p className="px-3 py-2 text-xs text-muted-foreground">{lista.mensaje}</p>}
            {lista.tipo === "ok" && lista.items.length === 0 && (
              <p className="px-3 py-2 text-xs text-muted-foreground">No encuentro ninguna acción con ese nombre.</p>
            )}
            {lista.tipo === "ok" &&
              lista.items.map((s, i) => (
                <button
                  key={s.simbolo}
                  id={`sugerencia-${i}`}
                  type="button"
                  role="option"
                  aria-selected={i === marcada}
                  tabIndex={-1}
                  onMouseDown={(e) => e.preventDefault()}
                  onMouseEnter={() => setMarcada(i)}
                  onClick={() => elegir(s.simbolo)}
                  className={cn("flex w-full flex-col px-3 py-1.5 text-left", i === marcada && "bg-accent")}
                >
                  <span className="truncate text-sm">{s.nombre}</span>
                  <span className="text-[11px] text-muted-foreground">
                    {s.simbolo}
                    {s.bolsa && ` · ${s.bolsa}`}
                  </span>
                </button>
              ))}
          </div>
        )}
      </div>
      <Button type="submit" disabled={!texto.trim() || ocupado}>{boton}</Button>
    </form>
  )
}
