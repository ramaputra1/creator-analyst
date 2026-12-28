// Simple drawings of the screens a setup guide talks about. They are not screenshots: they show the layout
// and the words to look for, and mark what to click with a numbered ring.
import type { ReactNode } from "react";

/** A numbered ring around the thing to click or fill in. */
export function Mark({ n, children, block = false }: { n?: number; children: ReactNode; block?: boolean }) {
  return (
    <span className={`relative ${block ? "block" : "inline-flex"} rounded-md outline outline-[2.5px] outline-offset-[3px] outline-rose-500`}>
      {children}
      {n !== undefined && (
        <span className="absolute -right-3 -top-3 flex h-5 w-5 items-center justify-center rounded-full bg-rose-500 text-[11px] font-bold text-white shadow">
          {n}
        </span>
      )}
    </span>
  );
}

function maybeMark(mark: number | boolean | undefined, node: ReactNode, block = false) {
  if (mark === undefined || mark === false) return node;
  return <Mark n={typeof mark === "number" ? mark : undefined} block={block}>{node}</Mark>;
}

/** A browser window with an address bar. */
export function Screen({ url, sidebar, children }: { url: string; sidebar?: ReactNode; children: ReactNode }) {
  return (
    <div className="overflow-hidden rounded-xl border border-black/10 bg-white text-[13px] text-neutral-800 shadow-sm dark:border-white/10 dark:bg-neutral-900 dark:text-neutral-200">
      <div className="flex items-center gap-2 border-b border-black/10 bg-neutral-100 px-3 py-2 dark:border-white/10 dark:bg-neutral-800">
        <span className="flex gap-1" aria-hidden="true">
          <span className="h-2.5 w-2.5 rounded-full bg-red-400" />
          <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
          <span className="h-2.5 w-2.5 rounded-full bg-green-400" />
        </span>
        <span className="min-w-0 flex-1 truncate rounded-md bg-white px-2 py-0.5 text-[11px] text-neutral-500 dark:bg-neutral-900 dark:text-neutral-400">{url}</span>
      </div>
      <div className="relative flex min-h-[12rem]">
        {sidebar && <div className="w-40 shrink-0 border-r border-black/10 p-2 dark:border-white/10">{sidebar}</div>}
        <div className="min-w-0 flex-1 space-y-3 p-4">{children}</div>
      </div>
    </div>
  );
}

/** A phone-style chat, for Telegram. */
export function Phone({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-xs overflow-hidden rounded-2xl border border-black/10 bg-[#e7ebf0] text-[13px] text-neutral-800 shadow-sm dark:border-white/10 dark:bg-neutral-800 dark:text-neutral-200">
      <div className="border-b border-black/10 bg-white px-3 py-2 font-semibold dark:border-white/10 dark:bg-neutral-900">{title}</div>
      <div className="space-y-2 p-3">{children}</div>
    </div>
  );
}

export function Bubble({ me = false, mark, children }: { me?: boolean; mark?: number | boolean; children: ReactNode }) {
  const bubble = (
    <span className={`inline-block max-w-[15rem] rounded-xl px-3 py-1.5 ${me ? "bg-[#d9fdd3] dark:bg-emerald-900" : "bg-white dark:bg-neutral-900"}`}>{children}</span>
  );
  return <div className={me ? "text-right" : ""}>{maybeMark(mark, bubble)}</div>;
}

export function Title({ children }: { children: ReactNode }) {
  return <p className="text-base font-semibold">{children}</p>;
}

export function Text({ children }: { children: ReactNode }) {
  return <p className="text-xs text-neutral-500 dark:text-neutral-400">{children}</p>;
}

/** Grey bars standing in for text the reader can ignore. */
export function Lines({ n = 2 }: { n?: number }) {
  return (
    <div className="space-y-1.5" aria-hidden="true">
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="h-2 rounded bg-neutral-200 dark:bg-neutral-700" style={{ width: `${90 - i * 18}%` }} />
      ))}
    </div>
  );
}

export function Field({ label, value, placeholder, mark, secret = false }: {
  label: string; value?: string; placeholder?: string; mark?: number | boolean; secret?: boolean;
}) {
  const box = (
    <span className="block rounded-md border border-neutral-300 px-2 py-1.5 dark:border-neutral-600">
      {value ? (secret ? "••••••••••••••" : value) : <span className="text-neutral-400">{placeholder ?? " "}</span>}
    </span>
  );
  return (
    <div>
      <p className="mb-1 text-xs font-medium">{label}</p>
      {maybeMark(mark, box, true)}
    </div>
  );
}

export function Dropdown({ label, value, mark }: { label: string; value: string; mark?: number | boolean }) {
  const box = (
    <span className="flex items-center justify-between rounded-md border border-neutral-300 px-2 py-1.5 dark:border-neutral-600">
      {value}<span aria-hidden="true" className="text-neutral-400">▾</span>
    </span>
  );
  return (
    <div className="min-w-[11rem]">
      <p className="mb-1 text-xs font-medium">{label}</p>
      {maybeMark(mark, box, true)}
    </div>
  );
}

export function Choices({ label, options, selected, mark }: { label?: string; options: string[]; selected: number; mark?: number | boolean }) {
  return (
    <div>
      {label && <p className="mb-1 text-xs font-medium">{label}</p>}
      <div className="space-y-1">
        {options.map((o, i) => {
          const row = (
            <span className="flex items-center gap-2">
              <span className={`flex h-3.5 w-3.5 items-center justify-center rounded-full border ${i === selected ? "border-blue-600" : "border-neutral-400"}`}>
                {i === selected && <span className="h-2 w-2 rounded-full bg-blue-600" />}
              </span>
              {o}
            </span>
          );
          return <div key={o}>{i === selected ? maybeMark(mark, row) : row}</div>;
        })}
      </div>
    </div>
  );
}

export function Check({ label, checked = true, mark }: { label: string; checked?: boolean; mark?: number | boolean }) {
  const row = (
    <span className="flex items-center gap-2">
      <span className={`flex h-3.5 w-3.5 items-center justify-center rounded-sm border text-[10px] leading-none text-white ${checked ? "border-blue-600 bg-blue-600" : "border-neutral-400"}`}>
        {checked ? "✓" : ""}
      </span>
      {label}
    </span>
  );
  return <div>{maybeMark(mark, row)}</div>;
}

export function Btn({ children, primary = false, mark }: { children: ReactNode; primary?: boolean; mark?: number | boolean }) {
  const b = (
    <span className={`inline-block rounded-md px-3 py-1.5 font-medium ${primary ? "bg-blue-600 text-white" : "border border-neutral-300 dark:border-neutral-600"}`}>
      {children}
    </span>
  );
  return maybeMark(mark, b);
}

export function Row({ children, end = false }: { children: ReactNode; end?: boolean }) {
  return <div className={`flex flex-wrap items-end gap-3 ${end ? "justify-end" : ""}`}>{children}</div>;
}

/** Left menu of a console. */
export function Nav({ items, active, mark }: { items: string[]; active?: string; mark?: number | boolean }) {
  return (
    <ul className="space-y-0.5 text-xs">
      {items.map((it) => {
        const row = (
          <span className={`block rounded px-2 py-1 ${it === active ? "bg-blue-100 font-medium text-blue-800 dark:bg-blue-500/20 dark:text-blue-200" : ""}`}>{it}</span>
        );
        return <li key={it}>{it === active ? maybeMark(mark, row, true) : row}</li>;
      })}
    </ul>
  );
}

/** A dialog box over a dimmed page. It fills the screen's body and grows with its content. */
export function Dialog({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="-m-4 flex min-h-[12rem] items-center justify-center bg-black/30 p-6">
      <div className="w-full max-w-sm space-y-3 rounded-lg bg-white p-4 shadow-lg dark:bg-neutral-800">
        <p className="font-semibold">{title}</p>
        {children}
      </div>
    </div>
  );
}

/** A small box that copies text, like the token boxes in developer consoles. */
export function CopyBox({ value, mark }: { value: string; mark?: number | boolean }) {
  const box = (
    <span className="flex items-center justify-between gap-2 rounded-md bg-neutral-100 px-2 py-1.5 font-mono text-[11px] dark:bg-neutral-800">
      <span className="truncate">{value}</span>
      <span className="shrink-0 rounded border border-neutral-300 px-1.5 font-sans text-[11px] dark:border-neutral-600">Copy</span>
    </span>
  );
  return maybeMark(mark, box, true);
}
