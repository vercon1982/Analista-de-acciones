import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  LineSeries,
  LineStyle,
  createChart,
} from "lightweight-charts"
import { useEffect, useRef } from "react"

export type Vela = { time: string; open: number; high: number; low: number; close: number; volume: number }
type Punto = { time: string; value: number }

export function Grafico({
  velas,
  series,
  oscuro,
}: {
  velas: Vela[]
  series: Record<"20" | "50" | "200", Punto[]>
  oscuro: boolean
}) {
  const caja = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!caja.current) return
    const css = getComputedStyle(document.documentElement)
    const color = (v: string) => css.getPropertyValue(v).trim()
    const sube = color("--sube")
    const baja = color("--baja")

    const grafico = createChart(caja.current, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: color("--card") },
        textColor: color("--muted-foreground"),
        attributionLogo: true,
      },
      grid: { vertLines: { color: color("--muted") }, horzLines: { color: color("--muted") } },
      rightPriceScale: { borderColor: color("--border") },
      timeScale: { borderColor: color("--border") },
      localization: { locale: "es-ES" },
    })

    const precio = grafico.addSeries(CandlestickSeries, {
      upColor: sube, borderUpColor: sube, wickUpColor: sube,
      downColor: baja, borderDownColor: baja, wickDownColor: baja,
    })
    precio.setData(velas)

    const estilos = [
      ["20", color("--media-20"), LineStyle.Solid],
      ["50", color("--media-50"), LineStyle.Solid],
      ["200", color("--media-200"), LineStyle.Dashed],
    ] as const
    for (const [n, c, estilo] of estilos) {
      grafico
        .addSeries(LineSeries, {
          color: c, lineStyle: estilo, lineWidth: 1,
          priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
        })
        .setData(series[n])
    }

    const volumen = grafico.addSeries(
      HistogramSeries,
      { color: color("--border"), priceFormat: { type: "volume" }, priceLineVisible: false, lastValueVisible: false },
      1,
    )
    volumen.setData(velas.map((v) => ({ time: v.time, value: v.volume })))
    grafico.panes()[0]?.setStretchFactor(4)
    grafico.panes()[1]?.setStretchFactor(1)

    const desde = Math.max(0, velas.length - 180)
    grafico.timeScale().setVisibleLogicalRange({ from: desde, to: velas.length + 2 })

    return () => grafico.remove()
  }, [velas, series, oscuro])

  return <div ref={caja} className="h-[360px] w-full md:h-[460px]" />
}
