/** Charts. Colours follow a validated palette; every chart has a text equivalent. */
import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Button } from "@/components/common/Button";
import type { Affinity } from "@/types/api";
import { count } from "@/utils/format";

export const SERIES = [1, 2, 3, 4, 5].map((n) => `var(--color-series-${n})`);
const AXIS = { stroke: "transparent", tick: { fill: "#a2a5b0", fontSize: 12 }, tickLine: false };
const TOOLTIP = {
  contentStyle: { background: "#1c1f27", border: "1px solid rgb(255 255 255 / 0.16)", borderRadius: 10, fontSize: 12 },
  labelStyle: { color: "#eceae6" },
  itemStyle: { color: "#eceae6" },
};
export const LIKE = "#338ced";
export const DISLIKE = "#eb6263";

/** Learned preference per item: right of the axis liked, left disliked. */
export function AffinityBars({ liked, disliked, empty }: { liked: Affinity[]; disliked: Affinity[]; empty?: string }) {
  const rows = [...liked, ...[...disliked].reverse()];
  if (!rows.length) return <p className="text-sm text-faint">{empty ?? "Not enough evidence yet."}</p>;
  const scale = Math.max(...rows.map((r) => Math.abs(r.affinity)), 0.4);
  const both = disliked.length > 0;
  return (
    <ul className="space-y-1.5">
      {rows.map((row) => {
        const width = (Math.abs(row.affinity) / scale) * (both ? 50 : 100);
        const why = [row.titles ? count(row.titles, "title") : null, row.stated ? "stated by you" : null].filter(Boolean).join(", ");
        const direction = row.affinity >= 0 ? "liked" : "disliked";
        return (
          <li key={row.key} className="grid grid-cols-[minmax(5.5rem,9rem)_1fr_2.75rem] items-center gap-3 text-sm" title={`${row.label}: ${direction}, strength ${Math.abs(row.affinity).toFixed(2)}${why ? ` (${why})` : ""}`}>
            <span className="truncate">{row.label}</span>
            <span className="relative block h-3">
              {both && <span className="absolute inset-y-[-3px] left-1/2 w-px bg-line-strong" aria-hidden />}
              <span
                className="absolute inset-y-0"
                aria-hidden
                style={{
                  background: row.affinity >= 0 ? LIKE : DISLIKE,
                  width: `${Math.max(width, 1)}%`,
                  left: !both ? 0 : row.affinity >= 0 ? "50%" : `${50 - Math.max(width, 1)}%`,
                  borderRadius: row.affinity >= 0 ? "0 4px 4px 0" : "4px 0 0 4px",
                }}
              />
            </span>
            <span className="text-right text-xs tabular-nums text-muted">
              <span className="sr-only">{direction} </span>
              {row.affinity > 0 ? "+" : "−"}
              {Math.abs(row.affinity).toFixed(2)}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export function ColumnChart({ data, x, y, label, height = 220 }: { data: object[]; x: string; y: string; label: string; height?: number }) {
  return (
    <figure aria-label={label}>
      <ResponsiveContainer width="100%" height={height}>
        <BarChart data={data} margin={{ top: 8, right: 4, left: -24, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke="rgb(255 255 255 / 0.08)" />
          <XAxis dataKey={x} {...AXIS} />
          <YAxis allowDecimals={false} {...AXIS} />
          <Tooltip cursor={{ fill: "rgb(255 255 255 / 0.05)" }} {...TOOLTIP} />
          <Bar dataKey={y} fill="var(--color-series-1)" radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
      <table className="sr-only">
        <caption>{label}</caption>
        <tbody>
          {data.map((row, i) => (
            <tr key={i}>
              <th scope="row">{String((row as Record<string, unknown>)[x])}</th>
              <td>{String((row as Record<string, unknown>)[y])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

/** Share of positive attention per period for up to five leading categories. */
export function EvolutionChart({ periods, field }: { periods: { period: string; genres: Record<string, number>; traits: Record<string, number> }[]; field: "genres" | "traits" }) {
  const [table, setTable] = useState(false);
  const totals: Record<string, number> = {};
  periods.forEach((p) => Object.entries(p[field]).forEach(([k, v]) => (totals[k] = (totals[k] ?? 0) + v)));
  const names = Object.entries(totals)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .slice(0, 5)
    .map(([name]) => name);
  const data = periods.map((p) => ({
    period: p.period,
    ...Object.fromEntries(names.map((n) => [n, Math.round((p[field][n] ?? 0) * 100)])),
  }));
  if (!names.length) return <p className="text-sm text-faint">Nothing to chart yet.</p>;
  if (data.length < 2) {
    // One period is a comparison, not a trend: bars read better than a lone point.
    return (
      <figure>
        <figcaption className="mb-3 text-xs text-muted">{periods[0].period}</figcaption>
        <ul className="space-y-1.5">
          {names.map((name) => {
            const share = Math.round((periods[0][field][name] ?? 0) * 100);
            return (
              <li key={name} className="grid grid-cols-[minmax(6rem,11rem)_1fr_3rem] items-center gap-3 text-sm">
                <span className="truncate">{name}</span>
                <span className="h-3">
                  <span className="block h-full rounded-r" style={{ width: `${share}%`, background: SERIES[0] }} aria-hidden />
                </span>
                <span className="text-right text-xs tabular-nums text-muted">{share}%</span>
              </li>
            );
          })}
        </ul>
      </figure>
    );
  }
  return (
    <figure>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <figcaption className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
          {names.map((name, i) => (
            <span key={name} className="flex items-center gap-1.5">
              <span className="h-0.5 w-4" style={{ background: SERIES[i] }} aria-hidden />
              {name}
            </span>
          ))}
        </figcaption>
        <Button size="sm" variant="ghost" onClick={() => setTable((v) => !v)} aria-pressed={table}>
          {table ? "Show chart" : "Show table"}
        </Button>
      </div>
      {table ? (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-faint">
                <th className="py-1 pr-4 font-normal">Period</th>
                {names.map((n) => <th key={n} className="py-1 pr-4 font-normal">{n}</th>)}
              </tr>
            </thead>
            <tbody>
              {data.map((row) => (
                <tr key={row.period} className="border-t border-line">
                  <th scope="row" className="py-1.5 pr-4 text-left font-medium">{row.period}</th>
                  {names.map((n) => <td key={n} className="py-1.5 pr-4 tabular-nums">{(row as unknown as Record<string, number>)[n]}%</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <ResponsiveContainer width="100%" height={260}>
          <LineChart data={data} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
            <CartesianGrid vertical={false} stroke="rgb(255 255 255 / 0.08)" />
            <XAxis dataKey="period" {...AXIS} />
            <YAxis unit="%" {...AXIS} />
            <Tooltip formatter={(value) => `${value}%`} {...TOOLTIP} />
            {names.map((name, i) => (
              <Line key={name} dataKey={name} stroke={SERIES[i]} strokeWidth={2} dot={{ r: 4, fill: SERIES[i], stroke: "#15171d", strokeWidth: 2 }} isAnimationActive={false} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      )}
    </figure>
  );
}

export function StatTile({ label, value, note }: { label: string; value: string | number; note?: string }) {
  return (
    <div className="rounded-2xl border border-line bg-surface p-4">
      <p className="text-xs text-faint">{label}</p>
      <p className="mt-1 text-2xl font-semibold">{value}</p>
      {note && <p className="mt-1 text-xs text-faint">{note}</p>}
    </div>
  );
}
