import { useId } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import type { BenchmarkMetric } from '../lib/api'
import { PARSERS } from '../lib/parsers'

type Row = {
  id: string
  name: string
  color: string
  first: number | null
  second: number | null
}

type ChartSpec = {
  title: string
  subtitle: string
  firstLabel: string
  secondLabel: string
  unit: string
  rows: Row[]
  domainMax?: number
}

function chartColor(parserId: string): string {
  return PARSERS.find((p) => p.id === parserId)?.chartColor ?? '#475569'
}

function format(value: number | null, unit: string): string {
  if (value == null) return 'Not measured'
  return unit === 's' ? `${value.toFixed(2)} s` : `${value.toFixed(1)}%`
}

/** Solid swatch for the first series, striped for the second. */
function Swatch({ striped, patternId }: { striped: boolean; patternId: string }) {
  return (
    <svg width="14" height="14" aria-hidden="true" className="shrink-0">
      <rect
        x="1" y="1" width="12" height="12" rx="3"
        fill={striped ? `url(#${patternId})` : '#475569'}
        stroke="#475569"
        strokeWidth={striped ? 1.5 : 0}
      />
    </svg>
  )
}

function PairedBarChart({ spec }: { spec: ChartSpec }) {
  const uid = useId().replace(/:/g, '')
  const hatch = (id: string) => `hatch-${uid}-${id}`
  const legendHatch = `hatch-${uid}-legend`

  return (
    <article className="rounded-xl border border-slate-200 p-4">
      {/* Patterns live in a hidden SVG; url(#id) references work page-wide. */}
      <svg width="0" height="0" className="absolute" aria-hidden="true">
        <defs>
          {[...spec.rows.map((row) => ({ id: hatch(row.id), color: row.color })), { id: legendHatch, color: '#475569' }].map(
            ({ id, color }) => (
              <pattern key={id} id={id} patternUnits="userSpaceOnUse" width="6" height="6" patternTransform="rotate(45)">
                <rect width="6" height="6" fill="#ffffff" />
                <line x1="0" y1="0" x2="0" y2="6" stroke={color} strokeWidth="3" />
              </pattern>
            ),
          )}
        </defs>
      </svg>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-bold text-slate-900">{spec.title}</h3>
          <p className="mt-0.5 text-[11px] text-slate-500">{spec.subtitle}</p>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-slate-600">
          <span className="inline-flex items-center gap-1.5"><Swatch striped={false} patternId={legendHatch} />{spec.firstLabel}</span>
          <span className="inline-flex items-center gap-1.5"><Swatch striped patternId={legendHatch} />{spec.secondLabel}</span>
        </div>
      </div>

      <div className="mt-3 h-[220px]">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={spec.rows} barGap={2} barCategoryGap="30%" margin={{ top: 8, right: 4, bottom: 0, left: -8 }}>
            <CartesianGrid vertical={false} stroke="#eef2f7" />
            <XAxis
              dataKey="name"
              tickLine={false}
              axisLine={{ stroke: '#cbd5e1' }}
              tick={{ fontSize: 11, fill: '#475569' }}
            />
            <YAxis
              tickLine={false}
              axisLine={false}
              width={44}
              domain={[0, spec.domainMax ?? 'auto']}
              tick={{ fontSize: 10, fill: '#94a3b8' }}
              tickFormatter={(value: number) => (spec.unit === 's' ? `${value}s` : `${value}%`)}
            />
            <Tooltip
              cursor={{ fill: '#f1f5f9' }}
              content={({ active, payload }) => {
                if (!active || !payload?.length) return null
                const row = payload[0].payload as Row
                return (
                  <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-[11px] shadow-lg">
                    <div className="mb-1 flex items-center gap-1.5 font-bold text-slate-900">
                      <span className="h-2 w-2 rounded-full" style={{ backgroundColor: row.color }} />
                      {row.name}
                    </div>
                    <div className="flex justify-between gap-4 text-slate-600"><span>{spec.firstLabel}</span><strong className="text-slate-900">{format(row.first, spec.unit)}</strong></div>
                    <div className="flex justify-between gap-4 text-slate-600"><span>{spec.secondLabel}</span><strong className="text-slate-900">{format(row.second, spec.unit)}</strong></div>
                  </div>
                )
              }}
            />
            <Bar dataKey="first" name={spec.firstLabel} radius={[4, 4, 0, 0]} maxBarSize={26} isAnimationActive={false}>
              {spec.rows.map((row) => <Cell key={row.id} fill={row.color} />)}
            </Bar>
            <Bar dataKey="second" name={spec.secondLabel} radius={[4, 4, 0, 0]} maxBarSize={26} isAnimationActive={false}>
              {spec.rows.map((row) => (
                <Cell key={row.id} fill={`url(#${hatch(row.id)})`} stroke={row.color} strokeWidth={1.5} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </article>
  )
}

export default function BenchmarkCharts({ metrics }: { metrics: BenchmarkMetric[] }) {
  if (metrics.length === 0) return null

  const latency: ChartSpec = {
    title: 'Latency',
    subtitle: 'Seconds per document from the saved benchmark runs (lower is faster)',
    firstLabel: 'Median',
    secondLabel: 'P95',
    unit: 's',
    rows: metrics.map((m) => ({
      id: m.parser_id,
      name: m.parser_name,
      color: chartColor(m.parser_id),
      first: m.median_latency_seconds,
      second: m.p95_latency_seconds,
    })),
  }

  const accuracy: ChartSpec = {
    title: 'Invoice accuracy',
    subtitle: 'Targeted synthetic-invoice checks (higher is better)',
    firstLabel: 'Field recovery',
    secondLabel: 'Table preservation',
    unit: '%',
    domainMax: 100,
    rows: metrics.map((m) => ({
      id: m.parser_id,
      name: m.parser_name,
      color: chartColor(m.parser_id),
      first: m.field_accuracy_percent,
      second: m.structure_accuracy_percent,
    })),
  }

  return (
    <div className="mt-5 grid grid-cols-1 gap-4 lg:grid-cols-2">
      <PairedBarChart spec={latency} />
      <PairedBarChart spec={accuracy} />
    </div>
  )
}
