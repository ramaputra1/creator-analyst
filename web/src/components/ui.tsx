import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api, CLOUD, fmtDateTime, openLink, type Post } from "../api";
import { Icon } from "./icons";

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

export function Card({ title, icon, children, className = "", action }: {
  title?: ReactNode; icon?: ReactNode; children: ReactNode; className?: string; action?: ReactNode;
}) {
  return (
    <section className={`min-w-0 rounded-xl border border-black/5 bg-[var(--surface)] p-5 shadow-sm dark:border-white/5 ${className}`}>
      {(title || action) && (
        <div className="mb-4 flex items-center justify-between gap-2">
          {title && <h2 className="flex items-center gap-2 text-sm font-semibold">{icon}{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

/** A post that is not public: an icon and text (never color alone). Nothing for public posts. */
export function PostStatus({ post }: { post: Pick<Post, "status" | "scheduled_for"> }) {
  const label = post.status === "scheduled" ? `Scheduled · ${fmtDateTime(post.scheduled_for)}`
    : post.status === "private" ? "Private" : post.status === "unlisted" ? "Unlisted" : null;
  if (!label) return null;
  const icon = post.status === "scheduled" ? "clock" : post.status === "private" ? "lock" : "link";
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-[var(--series-1)]/10 px-2 py-0.5 text-xs font-medium text-[var(--series-1)]">
      <Icon name={icon} className="h-3 w-3" />{label}
    </span>
  );
}

export function StatTile({ label, value, delta, hint, icon }: {
  label: string; value: string; delta?: number | null; hint?: string; icon?: ReactNode;
}) {
  return (
    <Card>
      <p className="flex items-center gap-1.5 text-xs font-medium text-[var(--text-secondary)]">{icon}{label}</p>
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
  helped: "bg-emerald-100 text-emerald-900 dark:bg-emerald-500/15 dark:text-emerald-300",
  hurt: "bg-red-100 text-red-900 dark:bg-red-500/15 dark:text-red-300",
  reverted: "bg-sky-100 text-sky-900 dark:bg-sky-500/15 dark:text-sky-300",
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
      className={`inline-flex items-center justify-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${styles}`}>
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

// ---- form controls ----
const INPUT =
  "w-full rounded-lg border border-black/10 bg-transparent px-3 py-2 text-sm outline-none focus:border-[var(--series-1)] dark:border-white/15";

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block">
      <span className="text-sm font-medium">{label}</span>
      <div className="mt-1.5">{children}</div>
      {hint && <span className="mt-1 block text-xs text-[var(--text-secondary)]">{hint}</span>}
    </label>
  );
}

export function TextInput({ value, onChange, type = "text", placeholder, list, min, step, autoComplete = "off" }: {
  value: string | number;
  onChange: (v: string) => void;
  type?: "text" | "password" | "number" | "time";
  placeholder?: string;
  list?: string;
  min?: number;
  step?: number | "any";
  autoComplete?: string;
}) {
  return (
    <input className={INPUT} type={type} value={value} placeholder={placeholder} list={list} min={min} step={step}
      autoComplete={autoComplete} spellCheck={false} onChange={(e) => onChange(e.target.value)} />
  );
}

export function Select({ value, onChange, options }: {
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <select className={INPUT} value={value} onChange={(e) => onChange(e.target.value)}>
      {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
    </select>
  );
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="flex cursor-pointer items-center gap-2 text-sm">
      <input type="checkbox" className="h-4 w-4 accent-[var(--series-1)]" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  );
}

export function Note({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "good" | "error" }) {
  const styles = {
    info: "bg-black/5 text-[var(--text-secondary)] dark:bg-white/5",
    good: "bg-emerald-50 text-emerald-900 dark:bg-emerald-500/10 dark:text-emerald-300",
    error: "bg-red-50 text-red-800 dark:bg-red-500/10 dark:text-red-300",
  }[tone];
  return <p className={`rounded-lg p-3 text-sm ${styles}`}>{children}</p>;
}

/** A "How do I get this?" box that opens on click: step-by-step help next to a form field. */
export function Guide({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details className="rounded-lg border border-black/10 p-3 text-sm dark:border-white/15">
      <summary className="cursor-pointer font-medium text-[var(--series-1)]">{title}</summary>
      <div className="mt-2 space-y-2 text-[var(--text-secondary)]">{children}</div>
    </details>
  );
}

/** A real button for choosing a file (the browser's own file input is easy to miss). */
export function FileButton({ accept, onFile, label = "Choose file…", status }: {
  accept: string;
  onFile: (file: File) => void;
  label?: string;
  status?: ReactNode;
}) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="flex flex-wrap items-center gap-3">
      <input ref={input} type="file" accept={accept} className="hidden" tabIndex={-1} onChange={(e) => {
        const file = e.target.files?.[0];
        e.target.value = "";
        if (file) onFile(file);
      }} />
      <Button variant="secondary" onClick={() => input.current?.click()}><Icon name="upload" />{label}</Button>
      {status && <span className="text-sm text-[var(--text-secondary)]">{status}</span>}
    </div>
  );
}

/** A link that opens in the default browser. The desktop window does not open new windows itself. */
export function ExternalLink({ href, children, className = "" }: { href: string; children: ReactNode; className?: string }) {
  if (CLOUD) return <a href={href} target="_blank" rel="noreferrer" className={className}>{children}</a>;
  return (
    <a href={href} className={className} onClick={(e) => {
      e.preventDefault();
      void openLink(href);
    }}>{children}</a>
  );
}
