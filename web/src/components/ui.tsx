import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api } from "../api";

export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const reload = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    try {
      setData(await api<T>(path));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [path]);
  useEffect(() => {
    void reload();
  }, [reload]);
  return { data, error, loading, reload, setData };
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-[var(--text-secondary)]">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function Card({ title, children, className = "", action }: { title?: ReactNode; children: ReactNode; className?: string; action?: ReactNode }) {
  return (
    <section className={`min-w-0 rounded-xl border border-black/5 bg-[var(--surface)] p-5 shadow-sm dark:border-white/5 ${className}`}>
      {(title || action) && (
        <div className="mb-4 flex items-center justify-between gap-2">
          {title && <h2 className="text-sm font-semibold">{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function StatTile({ label, value, delta, hint }: { label: string; value: string; delta?: number | null; hint?: string }) {
  return (
    <Card>
      <p className="text-xs font-medium text-[var(--text-secondary)]">{label}</p>
      <p className="mt-2 text-2xl font-semibold tabular-nums">{value}</p>
      <p className="mt-1 h-4 text-xs text-[var(--text-secondary)]">
        {delta !== undefined && delta !== null && (
          <span className={delta >= 0 ? "text-[var(--good)]" : "text-[var(--critical)]"}>
            {delta >= 0 ? "▲" : "▼"} {Math.abs(delta).toLocaleString("en-US", { maximumFractionDigits: 1 })}%
          </span>
        )}
        {hint && <span>{delta !== undefined && delta !== null ? " " : ""}{hint}</span>}
      </p>
    </Card>
  );
}

export function Meter({ label, value, target, unit, eta }: { label: string; value: number; target: number; unit: string; eta: number | null }) {
  const pct = Math.min(100, (value / target) * 100);
  return (
    <div>
      <div className="flex items-baseline justify-between gap-2 text-sm">
        <span className="font-medium">{label}</span>
        <span className="tabular-nums text-[var(--text-secondary)]">
          {value.toLocaleString("en-US", { maximumFractionDigits: 0 })} / {target.toLocaleString("en-US")} {unit}
        </span>
      </div>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-[var(--grid)]" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
        <div className="h-full rounded-full bg-[var(--series-1)]" style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-1 text-xs text-[var(--text-secondary)]">
        {pct >= 100 ? "Goal reached" : eta === null ? "Cannot estimate yet" : `Estimated to reach in ${eta.toLocaleString("en-US")} days`}
      </p>
    </div>
  );
}

const BADGE: Record<string, string> = {
  pending: "bg-amber-100 text-amber-900 dark:bg-amber-500/15 dark:text-amber-300",
  executed: "bg-emerald-100 text-emerald-900 dark:bg-emerald-500/15 dark:text-emerald-300",
  approved: "bg-emerald-100 text-emerald-900 dark:bg-emerald-500/15 dark:text-emerald-300",
  rejected: "bg-neutral-200 text-neutral-700 dark:bg-white/10 dark:text-neutral-300",
  failed: "bg-red-100 text-red-900 dark:bg-red-500/15 dark:text-red-300",
};

export function Badge({ children, tone }: { children: ReactNode; tone?: string }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${BADGE[tone ?? ""] ?? "bg-neutral-100 text-neutral-700 dark:bg-white/10 dark:text-neutral-300"}`}>
      {children}
    </span>
  );
}

export function Button({ children, onClick, variant = "primary", disabled, type = "button" }: {
  children: ReactNode;
  onClick?: () => void;
  variant?: "primary" | "secondary" | "danger";
  disabled?: boolean;
  type?: "button" | "submit";
}) {
  const styles = {
    primary: "bg-neutral-900 text-white hover:bg-neutral-700 dark:bg-white dark:text-neutral-900 dark:hover:bg-neutral-200",
    secondary: "border border-black/10 bg-[var(--surface)] hover:bg-black/5 dark:border-white/15 dark:hover:bg-white/5",
    danger: "border border-black/10 bg-[var(--surface)] text-[var(--critical)] hover:bg-red-50 dark:border-white/15 dark:hover:bg-red-500/10",
  }[variant];
  return (
    <button type={type} onClick={onClick} disabled={disabled}
      className={`rounded-lg px-3.5 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${styles}`}>
      {children}
    </button>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="rounded-lg border border-dashed border-black/10 p-6 text-center text-sm text-[var(--text-secondary)] dark:border-white/10">{children}</p>;
}

export function ErrorNote({ message }: { message: string }) {
  return <p className="rounded-lg bg-red-50 p-3 text-sm text-red-800 dark:bg-red-500/10 dark:text-red-300">{message}</p>;
}

export function Loading() {
  return <p className="text-sm text-[var(--text-secondary)]">Loading…</p>;
}
