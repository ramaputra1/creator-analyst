import { useState } from "react";
import { api, fmtDateTime, PLATFORM_LABEL, type Proposal } from "../api";
import { Badge, Button, Card, Empty, ErrorNote, Loading, PageHeader, useApi } from "../components/ui";

const KIND: Record<string, string> = { title: "Change title", description: "Change description opening", tags: "Change tags", note: "Manual suggestion" };

export default function Proposals({ onChange }: { onChange: (n: number) => void }) {
  const { data, error, loading, setData } = useApi<Proposal[]>("/proposals");
  const [filter, setFilter] = useState<"pending" | "all">("pending");
  const [busy, setBusy] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function decide(p: Proposal, approve: boolean) {
    setBusy(p.id);
    setErr(null);
    try {
      const updated = await api<Proposal>(`/proposals/${p.id}`, { method: "POST", json: { approve } });
      const next = (data ?? []).map((x) => (x.id === p.id ? { ...x, ...updated } : x));
      setData(next);
      onChange(next.filter((x) => x.status === "pending").length);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  if (loading) return <Loading />;
  if (error) return <ErrorNote message={error} />;
  const list = (data ?? []).filter((p) => filter === "all" || p.status === "pending");

  return (
    <>
      <PageHeader title="Change proposals"
        subtitle="The AI proposes, you decide. A change is only applied to the platform after you press Approve. The same buttons are in Telegram."
        actions={
          <div className="flex rounded-lg border border-black/10 p-0.5 text-sm dark:border-white/15">
            {(["pending", "all"] as const).map((f) => (
              <button key={f} onClick={() => setFilter(f)}
                className={`rounded-md px-3 py-1.5 ${filter === f ? "bg-black/5 font-medium dark:bg-white/10" : "text-[var(--text-secondary)]"}`}>
                {f === "pending" ? "Pending" : "All"}
              </button>
            ))}
          </div>
        } />
      {err && <div className="mb-4"><ErrorNote message={err} /></div>}
      {!list.length ? <Empty>{filter === "pending" ? "No proposals are waiting." : "No proposals yet."}</Empty> : (
        <div className="space-y-4">
          {list.map((p) => (
            <Card key={p.id}>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-xs text-[var(--text-secondary)]">
                    #{p.id} · {PLATFORM_LABEL[p.platform] ?? p.platform} · {fmtDateTime(p.created_at)}
                  </p>
                  <h3 className="mt-1 font-semibold">{KIND[p.kind] ?? p.kind}</h3>
                  {p.post_title && (
                    <p className="mt-0.5 truncate text-sm text-[var(--text-secondary)]">
                      {p.post_url ? <a href={p.post_url} target="_blank" rel="noreferrer" className="hover:underline">{p.post_title}</a> : p.post_title}
                    </p>
                  )}
                </div>
                <Badge tone={p.status}>{p.status}</Badge>
              </div>

              <div className="mt-4 grid gap-3 md:grid-cols-2">
                {p.current_value && (
                  <div className="rounded-lg bg-black/[0.03] p-3 dark:bg-white/[0.04]">
                    <p className="text-xs font-medium text-[var(--text-secondary)]">Current</p>
                    <p className="mt-1 whitespace-pre-wrap text-sm">{p.current_value}</p>
                  </div>
                )}
                <div className={`rounded-lg border border-[var(--series-1)]/30 bg-[var(--series-1)]/5 p-3 ${p.current_value ? "" : "md:col-span-2"}`}>
                  <p className="text-xs font-medium text-[var(--text-secondary)]">Proposed</p>
                  <p className="mt-1 whitespace-pre-wrap text-sm">{p.proposed_value}</p>
                </div>
              </div>
              {p.reason && <p className="mt-3 text-sm"><span className="font-medium">Reason:</span> {p.reason}</p>}
              {p.result && <p className="mt-2 text-sm text-[var(--text-secondary)]">{p.result}</p>}

              {p.status === "pending" && (
                <div className="mt-4 flex flex-wrap items-center gap-2">
                  <Button onClick={() => decide(p, true)} disabled={busy === p.id}>
                    {busy === p.id ? "Processing…" : p.executable ? "Approve and apply" : "Approve (do it manually)"}
                  </Button>
                  <Button variant="secondary" onClick={() => decide(p, false)} disabled={busy === p.id}>Reject</Button>
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
