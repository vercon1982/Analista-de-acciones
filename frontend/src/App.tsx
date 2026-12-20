import { BookOpen, FileText, Flame, History, ListChecks, Moon, Radar, Settings, Sun, type LucideIcon } from "lucide-react"
import { useCallback, useEffect, useLayoutEffect, useState, useSyncExternalStore } from "react"

import { Ajustes } from "@/components/Ajustes"
import { Aprender } from "@/components/Aprender"
import { AvisoInicial } from "@/components/AvisoInicial"
import { Informes } from "@/components/Informes"
import { Chicharros } from "@/components/Chicharros"
import { Historial } from "@/components/Historial"
import { Radar as PantallaRadar } from "@/components/Radar"
import { Seguimiento } from "@/components/Seguimiento"
import { Button, buttonVariants } from "@/components/ui/button"
import { cn } from "@/lib/utils"

type Seccion = {
  id: string
  nombre: string
  corto?: string // para el menú del móvil, donde el nombre largo no cabe
  icono: LucideIcon
  descripcion: string
  vacio: string
}

const SECCIONES: Seccion[] = [
  {
    id: "informes",
    nombre: "Informes",
    icono: FileText,
    descripcion: "Informe de la empresa que pidas: negocio, rentabilidad, riesgos y escenarios.",
    vacio: "Todavía no hay informes. La generación de informes llegará en el paso 4.",
  },
  {
    id: "seguimiento",
    nombre: "Seguimiento",
    corto: "Mi lista",
    icono: ListChecks,
    descripcion: "Tus valores en una tabla: precio, distancia a las medias, RSI y próximos resultados.",
    vacio: "",
  },
  {
    id: "radar",
    nombre: "Radar",
    icono: Radar,
    descripcion: "Empresas líquidas con señales a favor de subida, a 2-12 semanas.",
    vacio: "",
  },
  {
    id: "chicharros",
    nombre: "Chicharros",
    icono: Flame,
    descripcion: "Acciones pequeñas con catalizador a 1-20 días, con sus trampas a la vista.",
    vacio: "",
  },
  {
    id: "historial",
    nombre: "Historial",
    icono: History,
    descripcion: "Comprobación de si lo señalado acertó: Radar (EE. UU. y España) a 5, 20 y 60 sesiones, Chicharros a 1, 5 y 20.",
    vacio: "",
  },
  {
    id: "aprender",
    nombre: "Aprender",
    icono: BookOpen,
    descripcion: "Qué significa cada sigla y cada dato de la app, explicado sin jerga.",
    vacio: "",
  },
  {
    id: "ajustes",
    nombre: "Ajustes",
    icono: Settings,
    descripcion: "Lo que la app necesita para funcionar: tu correo para la SEC, Claude Code y la conexión a Yahoo.",
    vacio: "",
  },
]

function suscribirHash(aviso: () => void) {
  window.addEventListener("hashchange", aviso)
  return () => window.removeEventListener("hashchange", aviso)
}

/** El hash es #seccion o #aprender/termino. */
function useRuta(): { seccion: Seccion; termino: string | null } {
  const hash = useSyncExternalStore(suscribirHash, () => window.location.hash)
  const [id, termino = null] = hash.slice(1).split("/")
  return { seccion: SECCIONES.find((s) => s.id === id) ?? SECCIONES[0], termino }
}

type Motor = "cargando" | "ok" | "error"

function useMotor() {
  const [motor, setMotor] = useState<Motor>("cargando")
  const comprobar = useCallback(() => {
    fetch("/api/estado", { signal: AbortSignal.timeout(5000) })
      .then((r) => setMotor(r.ok ? "ok" : "error"))
      .catch(() => setMotor("error"))
  }, [])
  useEffect(() => {
    comprobar()
    const t = setInterval(comprobar, 15000)
    return () => clearInterval(t)
  }, [comprobar])
  return { motor, comprobar }
}

export function App() {
  const { seccion, termino } = useRuta()
  const { motor, comprobar } = useMotor()
  const [oscuro, setOscuro] = useState(() => document.documentElement.classList.contains("dark"))

  // Antes que los efectos del gráfico, que leen los colores del tema.
  useLayoutEffect(() => {
    document.documentElement.classList.toggle("dark", oscuro)
    try {
      localStorage.setItem("tema", oscuro ? "oscuro" : "claro")
    } catch {
      /* sin almacenamiento: el tema no se recuerda */
    }
  }, [oscuro])

  const Icono = seccion.icono
  return (
    <div className="flex min-h-dvh flex-col">
      <header className="flex flex-wrap items-center border-b bg-card md:flex-nowrap md:gap-6 md:px-4">
        <span className="mr-auto flex h-12 items-center px-4 font-semibold md:mr-0 md:px-0">Radar de Acciones</span>
        <a
          href="#ajustes"
          aria-label="Ajustes"
          title="Ajustes"
          aria-current={seccion.id === "ajustes" ? "page" : undefined}
          className={cn(
            buttonVariants({ variant: "ghost", size: "icon" }),
            "md:order-last md:ml-auto",
            seccion.id === "ajustes" && "bg-accent text-primary",
          )}
        >
          <Settings />
        </a>
        <Button
          variant="ghost"
          size="icon"
          className="mr-2 md:order-last md:mr-0"
          onClick={() => setOscuro(!oscuro)}
          aria-label={oscuro ? "Cambiar a modo claro" : "Cambiar a modo oscuro"}
          title={oscuro ? "Cambiar a modo claro" : "Cambiar a modo oscuro"}
        >
          {oscuro ? <Sun /> : <Moon />}
        </Button>
        <nav className="order-last grid w-full grid-cols-6 gap-1 px-2 pb-2 md:order-none md:flex md:w-auto md:px-0 md:pb-0">
          {SECCIONES.filter((s) => s.id !== "ajustes").map((s) => (
            <a
              key={s.id}
              href={`#${s.id}`}
              aria-current={s.id === seccion.id ? "page" : undefined}
              className={cn(
                "flex min-w-0 flex-col items-center gap-1 rounded-md px-0.5 py-2 text-[10px] text-muted-foreground outline-none hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring md:flex-row md:gap-2 md:px-3 md:py-1.5 md:text-sm",
                s.id === seccion.id && "bg-accent font-medium text-primary hover:text-primary",
              )}
            >
              <s.icono className="size-4 shrink-0" />
              <span className="max-w-full truncate md:hidden">{s.corto ?? s.nombre}</span>
              <span className="hidden max-w-full truncate md:inline">{s.nombre}</span>
            </a>
          ))}
        </nav>
      </header>

      <AvisoInicial enAjustes={seccion.id === "ajustes"} />

      <main className="flex min-w-0 flex-1 flex-col">
        <div className="border-b px-4 py-3 md:px-6">
          <h1 className="text-base font-semibold">{seccion.nombre}</h1>
          <p className="text-xs text-muted-foreground">{seccion.descripcion}</p>
        </div>

        <div className="flex flex-1 flex-col p-4 md:p-6">
          {motor === "cargando" && (
            <Estado texto="Conectando con el motor de la app…" />
          )}
          {motor === "error" && (
            <Estado texto="No se puede conectar con el motor de la app. Comprueba que la ventana de Iniciar.bat sigue abierta.">
              <Button variant="outline" onClick={comprobar}>Reintentar</Button>
            </Estado>
          )}
          {/* Informes sigue montado al cambiar de apartado para no perder la búsqueda */}
          {motor === "ok" && (
            <div className={seccion.id === "informes" ? "flex flex-1 flex-col" : "hidden"}>
              <Informes oscuro={oscuro} abrir={seccion.id === "informes" ? termino : null} />
            </div>
          )}
          {/* Seguimiento sigue montado para no perder una importación a medias al cambiar de apartado */}
          {motor === "ok" && (
            <div className={seccion.id === "seguimiento" ? "flex flex-1 flex-col" : "hidden"}>
              <Seguimiento visible={seccion.id === "seguimiento"} />
            </div>
          )}
          {/* El Radar también sigue montado: así una búsqueda en marcha no se pierde al cambiar de apartado */}
          {motor === "ok" && (
            <div className={seccion.id === "radar" ? "flex flex-1 flex-col" : "hidden"}>
              <PantallaRadar />
            </div>
          )}
          {/* Chicharros también sigue montado, por la misma razón que el Radar */}
          {motor === "ok" && (
            <div className={seccion.id === "chicharros" ? "flex flex-1 flex-col" : "hidden"}>
              <Chicharros />
            </div>
          )}
          {motor === "ok" && seccion.id === "historial" && <Historial />}
          {motor === "ok" && seccion.id === "aprender" && <Aprender termino={termino} />}
          {motor === "ok" && seccion.id === "ajustes" && <Ajustes />}
          {motor === "ok" && !["informes", "seguimiento", "radar", "chicharros", "historial", "aprender", "ajustes"].includes(seccion.id) && (
            <Estado texto={seccion.vacio}>
              <Icono className="order-first size-6 text-muted-foreground" />
            </Estado>
          )}
        </div>

        <footer className="border-t px-4 py-2 text-[11px] text-muted-foreground md:px-6">
          Herramienta de análisis. Señales, probabilidad y riesgo: ninguna subida está garantizada.
          <span className="mt-0.5 block">
            TradingView Lightweight Charts™ · Copyright (с) 2025 TradingView, Inc.{" "}
            <a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
              https://www.tradingview.com/
            </a>
          </span>
        </footer>
      </main>
    </div>
  )
}

function Estado({ texto, children }: { texto: string; children?: React.ReactNode }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 rounded-md border border-dashed px-6 py-16 text-center">
      <p className="max-w-md text-muted-foreground">{texto}</p>
      {children}
    </div>
  )
}
