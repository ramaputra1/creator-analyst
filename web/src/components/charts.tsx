import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const short = (iso: string) => new Date(iso + "T00:00:00").toLocaleDateString("en-US", { day: "numeric", month: "short" });
const compact = (n: number) => new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(n);

type Point = { date: string; value: number };

function TooltipBox({ active, payload, unit }: { active?: boolean; payload?: { payload: Point }[]; unit: string }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="rounded-lg border border-black/10 bg-[var(--surface)] px-3 py-2 text-xs shadow-md dark:border-white/10">
      <p className="text-[var(--text-secondary)]">{new Date(p.date + "T00:00:00").toLocaleDateString("en-US", { weekday: "short", day: "numeric", month: "long" })}</p>
      <p className="mt-0.5 font-semibold tabular-nums text-[var(--text-primary)]">
        {p.value.toLocaleString("en-US", { maximumFractionDigits: 1 })} {unit}
      </p>
    </div>
  );
}

const axisProps = {
  stroke: "var(--axis)",
  tick: { fill: "var(--text-secondary)", fontSize: 11 },
  tickLine: false,
  axisLine: false,
} as const;

export function TrendLine({ data, unit, label }: { data: Point[]; unit: string; label: string }) {
  return (
    <div className="h-56" role="img" aria-label={label}>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -12 }}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis dataKey="date" tickFormatter={short} minTickGap={40} {...axisProps} />
          <YAxis tickFormatter={compact} width={48} {...axisProps} />
          <Tooltip content={<TooltipBox unit={unit} />} cursor={{ stroke: "var(--axis)", strokeDasharray: "3 3" }} />
          <Line type="monotone" dataKey="value" stroke="var(--series-1)" strokeWidth={2} dot={false}
            activeDot={{ r: 4, stroke: "var(--surface)", strokeWidth: 2 }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function DailyBars({ data, unit, label }: { data: Point[]; unit: string; label: string }) {
  return (
    <div className="h-56" role="img" aria-label={label}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -12 }} barCategoryGap={2}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis dataKey="date" tickFormatter={short} minTickGap={40} {...axisProps} />
          <YAxis tickFormatter={compact} width={48} {...axisProps} />
          <Tooltip content={<TooltipBox unit={unit} />} cursor={{ fill: "var(--grid)", opacity: 0.5 }} />
          <Bar dataKey="value" fill="var(--series-1)" radius={[4, 4, 0, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Simple retention row: share of viewers remaining at 5/25/50/90% of the duration. */
export function RetentionRow({ points }: { points: Record<string, number> }) {
  const keys = ["5%", "25%", "50%", "90%"];
  return (
    <div className="grid grid-cols-4 gap-2">
      {keys.map((k) => (
        <div key={k}>
          <div className="h-16 overflow-hidden rounded-md bg-[var(--grid)]/60 flex items-end">
            <div className="w-full rounded-t-[4px] bg-[var(--series-1)]" style={{ height: `${Math.min(100, points[k] ?? 0)}%` }} />
          </div>
          <p className="mt-1 text-center text-xs tabular-nums">{(points[k] ?? 0).toLocaleString("en-US")}%</p>
          <p className="text-center text-[10px] text-[var(--text-secondary)]">at {k}</p>
        </div>
      ))}
    </div>
  );
}
