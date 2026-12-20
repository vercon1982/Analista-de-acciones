const num = new Intl.NumberFormat("es-ES", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
  useGrouping: "always",
} as unknown as Intl.NumberFormatOptions)

const SIMBOLOS: Record<string, string> = { EUR: "€", USD: "$", GBP: "£", JPY: "¥", GBp: "peniques" }

export const SIN_DATO = "Sin dato"

export function numero(x: number | null) {
  return x === null ? SIN_DATO : num.format(x)
}

export function dinero(x: number | null, moneda: string | null) {
  if (x === null) return SIN_DATO
  return moneda ? `${num.format(x)} ${SIMBOLOS[moneda] ?? moneda}` : num.format(x)
}

export function conSigno(x: number | null, sufijo = "") {
  if (x === null) return SIN_DATO
  const signo = x > 0.004 ? "+" : x < -0.004 ? "−" : ""
  return `${signo}${num.format(Math.abs(x))}${sufijo}`
}

export function fechaHora(iso: string) {
  return new Intl.DateTimeFormat("es-ES", {
    dateStyle: "short",
    timeStyle: "short",
    timeZone: "Europe/Madrid",
  }).format(new Date(iso))
}

export function fecha(dia: string) {
  const [a, m, d] = dia.split("-")
  return `${d}/${m}/${a}`
}

export function antiguedad(iso: string, ahora: number) {
  const min = Math.max(0, Math.round((ahora - new Date(iso).getTime()) / 60000))
  if (min < 1) return "hace menos de 1 minuto"
  if (min < 60) return `hace ${min} min`
  const h = Math.round(min / 60)
  if (h < 48) return `hace ${h} h`
  return `hace ${Math.round(h / 24)} días`
}
