// The setup guide page: it covers the whole window, so it also works in the Welcome wizard, and the form
// underneath keeps what was typed while the guide is open.
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Icon, PlatformIcon } from "../components/icons";
import { Button, ExternalLink } from "../components/ui";
import { GUIDES, type GuideId } from "./content";

function CopyText({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex items-center gap-2">
      <code className="min-w-0 flex-1 truncate rounded-md bg-black/5 px-2 py-1.5 text-xs dark:bg-white/10">{value}</code>
      <Button variant="secondary" onClick={() => {
        void navigator.clipboard.writeText(value).then(() => {
          setCopied(true);
          window.setTimeout(() => setCopied(false), 2000);
        });
      }}>{copied ? "Copied" : "Copy"}</Button>
    </div>
  );
}

const LINK_BUTTON =
  "inline-flex items-center gap-1.5 rounded-lg border border-[var(--series-1)]/40 bg-[var(--series-1)]/5 px-3 py-1.5 text-sm font-medium text-[var(--series-1)] hover:bg-[var(--series-1)]/10";

export function GuidePage({ id, onClose }: { id: GuideId; onClose: () => void }) {
  const g = GUIDES[id];
  const back = useRef<HTMLButtonElement>(null);
  const close = useRef(onClose);
  close.current = onClose;

  useEffect(() => {
    const before = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    back.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") close.current(); };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = before;
      window.removeEventListener("keydown", onKey);
    };
  }, []);

  // A portal to <body>, so no parent element can clip or shift the full-window page.
  return createPortal(
    <div role="dialog" aria-modal="true" aria-label={g.title} className="fixed inset-0 z-50 overflow-y-auto bg-[var(--surface-2)]">
      <header className="sticky top-0 z-10 border-b border-black/5 bg-[var(--surface)]/95 backdrop-blur dark:border-white/10">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-3 px-4 py-3">
          <button ref={back} type="button" onClick={onClose}
            className="inline-flex items-center gap-1 rounded-lg px-2 py-1.5 text-sm font-medium hover:bg-black/5 dark:hover:bg-white/5">
            <Icon name="back" />Back
          </button>
          <PlatformIcon platform={g.platform} className="h-6 w-6" />
          <h1 className="text-lg font-semibold">{g.title}</h1>
          <span className="ml-auto text-sm text-[var(--text-secondary)]">About {g.minutes} minutes · {g.steps.length} steps</span>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-6 px-4 py-6">
        <section className="space-y-3 rounded-xl border border-black/5 bg-[var(--surface)] p-5 text-sm leading-relaxed dark:border-white/5">
          {g.intro}
          <div>
            <p className="font-medium">You need:</p>
            <ul className="mt-1 list-disc pl-5">{g.needs.map((n) => <li key={n}>{n}</li>)}</ul>
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            The pictures are simple drawings of each screen, not screenshots. A numbered red ring shows what to click or
            fill in. Labels on the real pages can differ slightly.
          </p>
        </section>

        <ol className="space-y-5">
          {g.steps.map((s, i) => (
            <li key={s.title} className="grid gap-5 rounded-xl border border-black/5 bg-[var(--surface)] p-5 dark:border-white/5 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
              <div className="min-w-0">
                <div className="flex items-center gap-3">
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[var(--series-1)] text-sm font-semibold text-white">{i + 1}</span>
                  <h2 className="font-semibold">{s.title}</h2>
                </div>
                <div className="mt-3 space-y-2 text-sm leading-relaxed">{s.body}</div>
                {s.copy && <div className="mt-3"><CopyText value={s.copy} /></div>}
                {s.links && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {s.links.map((l) => (
                      <ExternalLink key={l.url} href={l.url} className={LINK_BUTTON}>{l.label}<Icon name="external" className="h-3.5 w-3.5" /></ExternalLink>
                    ))}
                  </div>
                )}
              </div>
              {s.picture && <div className="min-w-0" aria-hidden="true">{s.picture}</div>}
            </li>
          ))}
        </ol>

        <section className="rounded-xl border border-emerald-500/30 bg-emerald-50 p-5 text-sm leading-relaxed text-emerald-950 dark:bg-emerald-500/10 dark:text-emerald-100">
          <p className="mb-1 flex items-center gap-2 font-semibold"><Icon name="check" />Done</p>
          {g.done}
        </section>

        {g.trouble.length > 0 && (
          <section className="rounded-xl border border-black/5 bg-[var(--surface)] p-5 dark:border-white/5">
            <h2 className="mb-3 font-semibold">If something goes wrong</h2>
            <div className="space-y-2">
              {g.trouble.map((t) => (
                <details key={t.q} className="rounded-lg border border-black/10 p-3 text-sm dark:border-white/15">
                  <summary className="cursor-pointer font-medium">{t.q}</summary>
                  <div className="mt-2 text-[var(--text-secondary)]">{t.a}</div>
                </details>
              ))}
            </div>
          </section>
        )}

        <div className="pb-6 text-center"><Button onClick={onClose}>Back to the app</Button></div>
      </main>
    </div>,
    document.body,
  );
}

/** "First time? Follow the guide" box at the top of a connection card. Smaller once the account works. */
export function GuideCallout({ ids, connected = false }: { ids: GuideId[]; connected?: boolean }) {
  const [open, setOpen] = useState<GuideId | null>(null);
  const close = () => setOpen(null);
  const buttons = ids.map((id) => (
    <button key={id} type="button" onClick={() => setOpen(id)} className={LINK_BUTTON}>
      <Icon name="book" />{ids.length > 1 ? GUIDES[id].title : "Step-by-step guide"}
    </button>
  ));
  return (
    <>
      {connected ? (
        <div className="flex flex-wrap gap-2">{buttons}</div>
      ) : (
        <div className="flex flex-wrap items-center gap-3 rounded-lg border border-[var(--series-1)]/25 bg-[var(--series-1)]/5 p-3">
          <p className="min-w-0 flex-1 text-sm">
            <b>First time?</b> Follow the guide with pictures
            {ids.length === 1 ? ` (about ${GUIDES[ids[0]].minutes} minutes)` : ""}.
          </p>
          <div className="flex flex-wrap gap-2">{buttons}</div>
        </div>
      )}
      {open && <GuidePage id={open} onClose={close} />}
    </>
  );
}
