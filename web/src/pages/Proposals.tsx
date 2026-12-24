import { useState } from "react";
import {
  api, CLOUD, fmtDate, fmtDateTime, fmtInt, PLATFORM_LABEL,
  type Comments, type Outcome, type OutcomeCheck, type Outcomes, type Proposal,
} from "../api";
import { Badge, Button, Card, Empty, ErrorNote, Loading, Note, PageHeader, useApi } from "../components/ui";

const KIND: Record<string, string> = {
  title: "Change title",
  description: "Change description opening",
  tags: "Change tags",
  thumbnail: "New thumbnail",
  comment_reply: "Reply to a comment",
  playlist: "Add to a playlist",
  note: "Manual suggestion",
};
const EDITABLE = new Set(["title", "description", "tags", "thumbnail", "comment_reply", "note"]);
const RETRY = new Set(["failed", "reverted"]);
const VIA: Record<string, string> = { telegram: "Telegram", web: "the app", cloud: "the web page" };

type Tab = "pending" | "all" | "outcomes";

export default function Proposals({ onChange }: { onChange: (n: number) => void }) {
  const { data, error, loading, setData, reload } = useApi<Proposal[]>("/proposals");
  const [tab, setTab] = useState<Tab>("pending");

  function update(p: Proposal) {
    const next = (data ?? []).map((x) => (x.id === p.id ? p : x));
    setData(next);
    onChange(next.filter((x) => x.status === "pending").length);
  }

  async function reloadAll() {
    await reload();
  }

  const list = (data ?? []).filter((p) => tab === "all" || p.status === "pending");

  return (
    <>
      <PageHeader title="Change proposals"
        subtitle={CLOUD
          ? "The AI proposes, you decide. After you approve here, the app on your computer applies the change the next time it syncs (every few minutes while it runs)."
          : "The AI proposes, you decide. A change is only applied to the platform after you press Approve. The same buttons are in Telegram."}
        actions={
          <div className="flex rounded-lg border border-black/10 p-0.5 text-sm dark:border-white/15">
            {(["pending", "all", "outcomes"] as const).map((f) => (
              <button key={f} onClick={() => setTab(f)}
                className={`rounded-md px-3 py-1.5 ${tab === f ? "bg-black/5 font-medium dark:bg-white/10" : "text-[var(--text-secondary)]"}`}>
                {{ pending: "Pending", all: "All", outcomes: "Outcomes" }[f]}
              </button>
            ))}
          </div>
        } />
      {tab === "outcomes" ? <OutcomesView /> : loading && !data ? <Loading /> : error ? <ErrorNote message={error} /> : (
        <>
          {tab === "pending" && !CLOUD && <CommentsBar onDrafted={reloadAll} />}
          {!list.length ? <Empty>{tab === "pending" ? "No proposals are waiting." : "No proposals yet."}</Empty> : (
            <div className="space-y-4">
              {list.map((p) => <ProposalCard key={p.id} p={p} onUpdate={update} />)}
            </div>
          )}
        </>
      )}
    </>
  );
}

function CommentsBar({ onDrafted }: { onDrafted: () => Promise<void> }) {
  const { data } = useApi<Comments>("/comments");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "good" | "error"; text: string } | null>(null);
  const fresh = data?.new.length ?? 0;
  if (!data || (!fresh && !msg)) return null;

  async function draft() {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api<{ created: number; cost_usd: number }>("/comments/draft", { method: "POST" });
      setMsg({ tone: "good", text: r.created ? `${r.created} reply draft(s) added below. Edit them before you approve.` : "The AI found no comments that need a reply." });
      await onDrafted();
    } catch (e) {
      setMsg({ tone: "error", text: (e as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mb-4">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm">
            <span className="font-medium">{fresh} new YouTube comment{fresh === 1 ? "" : "s"}</span> without a reply.
            The AI drafts replies; nothing is posted until you approve each one.
          </p>
          {fresh > 0 && <Button variant="secondary" onClick={draft} disabled={busy}>{busy ? "Drafting…" : "Draft replies"}</Button>}
        </div>
        {msg && <div className="mt-3"><Note tone={msg.tone}>{msg.text}</Note></div>}
      </Card>
    </div>
  );
}

function ValueBox({ label, children, accent, wide }: { label: string; children: React.ReactNode; accent?: boolean; wide?: boolean }) {
  return (
    <div className={`rounded-lg p-3 ${accent ? "border border-[var(--series-1)]/30 bg-[var(--series-1)]/5" : "bg-black/[0.03] dark:bg-white/[0.04]"} ${wide ? "md:col-span-2" : ""}`}>
      <p className="text-xs font-medium text-[var(--text-secondary)]">{label}</p>
      <div className="mt-1 whitespace-pre-wrap text-sm">{children}</div>
    </div>
  );
}

function ProposalCard({ p, onUpdate }: { p: Proposal; onUpdate: (p: Proposal) => void }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [confirmRevert, setConfirmRevert] = useState(false);
  const [confirmCloud, setConfirmCloud] = useState<boolean | null>(null); // cloud page: approve (true) or reject (false), asked twice
  const [imageKey, setImageKey] = useState(0);

  async function run(fn: () => Promise<Proposal>) {
    setBusy(true);
    setErr(null);
    try {
      onUpdate(await fn());
      return true;
    } catch (e) {
      setErr((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  }

  const send = (approve: boolean) => run(() => api<Proposal>(`/proposals/${p.id}`, { method: "POST", json: { approve } }));
  const decide = (approve: boolean) => (CLOUD ? Promise.resolve(setConfirmCloud(approve)) : send(approve));
  const revert = () => run(() => api<Proposal>(`/proposals/${p.id}/revert`, { method: "POST" })).then(() => setConfirmRevert(false));
  const save = async () => {
    if (await run(() => api<Proposal>(`/proposals/${p.id}`, { method: "PATCH", json: { proposed_value: editing } }))) setEditing(null);
  };

  async function upload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) {
      setErr("The thumbnail must be 2 MB or smaller.");
      return;
    }
    const bytes = new Uint8Array(await file.arrayBuffer());
    let bin = "";
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    if (await run(() => api<Proposal>(`/proposals/${p.id}/asset`, { method: "POST", json: { data_base64: btoa(bin) } }))) {
      setImageKey((k) => k + 1);
    }
  }

  const isReply = p.kind === "comment_reply";
  const hasImage = !!(p.asset_path || p.has_asset);
  const needsImage = p.kind === "thumbnail" && !hasImage;
  const waiting = CLOUD && !!p.cloud_sent;
  const approveLabel = !p.executable ? "Approve (do it manually)" : isReply ? "Approve and post reply" : "Approve and apply";

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs text-[var(--text-secondary)]">
            #{p.id} · {PLATFORM_LABEL[p.platform] ?? p.platform} · {fmtDateTime(p.created_at)}
            {p.approved_via && p.status !== "pending" ? ` · decided in ${VIA[p.approved_via] ?? p.approved_via}` : ""}
          </p>
          <h3 className="mt-1 font-semibold">{KIND[p.kind] ?? p.kind}</h3>
          {p.post_title && (
            <p className="mt-0.5 truncate text-sm text-[var(--text-secondary)]">
              {p.post_url ? <a href={p.post_url} target="_blank" rel="noreferrer" className="hover:underline">{p.post_title}</a> : p.post_title}
            </p>
          )}
        </div>
        {waiting ? <Badge tone="pending">sent, waiting for the app</Badge> : <Badge tone={p.status}>{p.status}</Badge>}
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-2">
        {p.kind === "thumbnail" ? (
          <>
            <ValueBox label="Current thumbnail">
              {p.post_thumbnail ? <img src={p.post_thumbnail} alt="" className="aspect-video w-full rounded object-cover" /> : "–"}
            </ValueBox>
            <ValueBox label="New thumbnail" accent>
              {hasImage && CLOUD
                ? <span className="text-[var(--text-secondary)]">Uploaded in the app.</span>
                : hasImage
                ? <img key={imageKey} src={`/api/proposals/${p.id}/asset?v=${imageKey}`} alt="" className="aspect-video w-full rounded object-cover" />
                : <span className="text-[var(--text-secondary)]">{CLOUD ? "Not uploaded yet. Upload it in the app on your computer." : "Not uploaded yet."}</span>}
            </ValueBox>
          </>
        ) : p.current_value ? (
          <ValueBox label={isReply ? "Comment" : "Current"}>{p.current_value}</ValueBox>
        ) : null}
        <ValueBox label={p.kind === "thumbnail" ? "Direction from the AI" : isReply ? "Reply" : "Proposed"} accent
          wide={p.kind === "thumbnail" || !p.current_value}>
          {editing !== null ? (
            <textarea value={editing} onChange={(e) => setEditing(e.target.value)} rows={Math.max(2, Math.min(8, editing.split("\n").length + 1))}
              className="w-full rounded-md border border-black/10 bg-[var(--surface)] p-2 text-sm outline-none focus:border-[var(--series-1)] dark:border-white/15" />
          ) : p.proposed_value}
        </ValueBox>
      </div>
      {p.reason && <p className="mt-3 text-sm"><span className="font-medium">Reason:</span> {p.reason}</p>}
      {p.result && <p className="mt-2 text-sm text-[var(--text-secondary)]">{p.result}</p>}
      {p.kind === "thumbnail" && p.status === "pending" && (
        <p className="mt-2 text-xs text-[var(--text-secondary)]">
          Make the image yourself (JPG or PNG, 16:9, 1280×720 is best, at most 2 MB). Custom thumbnails need a verified channel.
          For an A/B test, use Test &amp; compare in YouTube Studio instead.
        </p>
      )}
      {p.cloud_note && !waiting && <div className="mt-3"><Note tone="error">{p.cloud_note}</Note></div>}
      {waiting && (
        <div className="mt-3">
          <Note>
            Sent: {p.cloud_sent === "approve" ? "approve" : "reject"}. The app on your computer does it the next time it syncs
            (every few minutes while it runs). Press Reload in the sidebar later to see the result.
          </Note>
        </div>
      )}
      {err && <div className="mt-3"><ErrorNote message={err} /></div>}

      {CLOUD && confirmCloud !== null && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-sm">
            {confirmCloud
              ? p.executable
                ? `Apply this ${KIND[p.kind]?.toLowerCase() ?? p.kind} on ${PLATFORM_LABEL[p.platform] ?? p.platform}? The app on your computer applies it.`
                : "Mark this suggestion as approved? You make the change yourself."
              : "Reject this proposal?"}
          </span>
          <Button variant={confirmCloud ? "primary" : "danger"} disabled={busy}
            onClick={() => void send(confirmCloud).then((ok) => ok && setConfirmCloud(null))}>
            {busy ? "Sending…" : confirmCloud ? "Yes, approve" : "Yes, reject"}
          </Button>
          <Button variant="secondary" onClick={() => setConfirmCloud(null)} disabled={busy}>Cancel</Button>
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        {CLOUD && p.status === "pending" && !waiting && confirmCloud === null && (
          <>
            <Button onClick={() => decide(true)} disabled={busy || needsImage}>{approveLabel}</Button>
            <Button variant="secondary" onClick={() => decide(false)} disabled={busy}>Reject</Button>
          </>
        )}
        {!CLOUD && p.status === "pending" && editing === null && (
          <>
            <Button onClick={() => decide(true)} disabled={busy || needsImage}>{busy ? "Processing…" : approveLabel}</Button>
            <Button variant="secondary" onClick={() => decide(false)} disabled={busy}>Reject</Button>
            {EDITABLE.has(p.kind) && <Button variant="secondary" onClick={() => setEditing(p.proposed_value)} disabled={busy}>Edit</Button>}
            {p.kind === "thumbnail" && (
              <label className="cursor-pointer rounded-lg border border-black/10 px-3.5 py-2 text-sm font-medium hover:bg-black/5 dark:border-white/15 dark:hover:bg-white/5">
                {hasImage ? "Replace image" : "Upload image"}
                <input type="file" accept="image/jpeg,image/png" onChange={upload} className="hidden" />
              </label>
            )}
          </>
        )}
        {editing !== null && (
          <>
            <Button onClick={save} disabled={busy}>Save</Button>
            <Button variant="secondary" onClick={() => setEditing(null)} disabled={busy}>Cancel</Button>
          </>
        )}
        {!CLOUD && p.revertible && !confirmRevert && (
          <Button variant="secondary" onClick={() => setConfirmRevert(true)} disabled={busy}>Revert</Button>
        )}
        {confirmRevert && (
          <>
            <span className="text-sm">Put the old {p.kind === "playlist" ? "playlist state" : p.kind} back on {PLATFORM_LABEL[p.platform] ?? p.platform}?</span>
            <Button variant="danger" onClick={revert} disabled={busy}>{busy ? "Reverting…" : "Yes, revert"}</Button>
            <Button variant="secondary" onClick={() => setConfirmRevert(false)} disabled={busy}>Cancel</Button>
          </>
        )}
        {!CLOUD && RETRY.has(p.status) && p.executable && (
          <Button variant="secondary" onClick={() => decide(true)} disabled={busy}>
            {busy ? "Processing…" : p.status === "failed" ? "Try again" : "Apply again"}
          </Button>
        )}
      </div>
    </Card>
  );
}

const VERDICT_LABEL: Record<string, string> = {
  helped: "Helped", hurt: "Hurt", neutral: "No clear change", insufficient_data: "Not enough data",
};

function pct(v: number | null | undefined) {
  if (v === null || v === undefined) return "–";
  return `${v >= 0 ? "+" : ""}${Math.round(v * 100)}%`;
}

function CheckRow({ label, check, before, controlBefore }: { label: string; check: OutcomeCheck | null; before: number | null; controlBefore: number | null }) {
  return (
    <tr className="border-t border-black/5 dark:border-white/10">
      <td className="py-1.5 pr-3 text-[var(--text-secondary)]">{label}</td>
      <td className="py-1.5 pr-3 text-right tabular-nums">{check ? fmtInt(check.after?.views) : "–"}</td>
      <td className="py-1.5 pr-3 text-right tabular-nums">{check ? fmtInt(check.control_after) : "–"}</td>
      <td className="py-1.5 pr-3 text-right tabular-nums">{check ? pct(check.effect) : "–"}</td>
      <td className="py-1.5">{check ? VERDICT_LABEL[check.verdict] ?? check.verdict : before === null && controlBefore === null ? "–" : "Waiting"}</td>
    </tr>
  );
}

function OutcomesView() {
  const { data, error, loading } = useApi<Outcomes>("/outcomes");
  if (loading) return <Loading />;
  if (error) return <ErrorNote message={error} />;
  if (!data?.outcomes.length) return <Empty>No measured changes yet. Each applied title, description, tags, or thumbnail change is checked 7 and 14 days later.</Empty>;
  return (
    <div className="space-y-4">
      <Note>
        Each change is compared with similar videos (same format, similar age, not changed recently) over the same days.
        Verdicts need at least {data.rules.min_views} views in 7 days and a {data.rules.threshold_pct}% difference. {data.note}
      </Note>
      {data.outcomes.map((o) => <OutcomeCard key={o.proposal_id} o={o} />)}
    </div>
  );
}

function OutcomeCard({ o }: { o: Outcome }) {
  const b = o.baseline;
  const due = (days: number) => {
    const d = new Date(`${b.date}T00:00:00Z`);
    d.setUTCDate(d.getUTCDate() + days + 1);
    return d.toISOString().slice(0, 10);
  };
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs text-[var(--text-secondary)]">#{o.proposal_id} · {KIND[o.kind] ?? o.kind} · applied {fmtDate(o.applied_at)}</p>
          <h3 className="mt-1 truncate font-semibold">
            {o.post_url ? <a href={o.post_url} target="_blank" rel="noreferrer" className="hover:underline">{o.post_title ?? o.post_id}</a> : o.post_title ?? o.post_id}
          </h3>
          {o.kind !== "thumbnail" && o.current_value && (
            <p className="mt-0.5 text-sm text-[var(--text-secondary)]">{o.current_value} → {o.proposed_value}</p>
          )}
        </div>
        <div className="flex gap-2">
          {o.status === "reverted" && <Badge tone="reverted">reverted</Badge>}
          <Badge tone={o.verdict ?? "pending"}>{o.verdict ? VERDICT_LABEL[o.verdict] ?? o.verdict : "Measuring"}</Badge>
        </div>
      </div>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-[var(--text-secondary)]">
              <th className="pb-1.5 pr-3 font-medium">7-day window</th>
              <th className="pb-1.5 pr-3 text-right font-medium">Views</th>
              <th className="pb-1.5 pr-3 text-right font-medium">Similar videos (median)</th>
              <th className="pb-1.5 pr-3 text-right font-medium">Effect</th>
              <th className="pb-1.5 font-medium">Verdict</th>
            </tr>
          </thead>
          <tbody>
            <tr className="border-t border-black/5 dark:border-white/10">
              <td className="py-1.5 pr-3 text-[var(--text-secondary)]">Before the change</td>
              <td className="py-1.5 pr-3 text-right tabular-nums">{fmtInt(b.before?.views)}</td>
              <td className="py-1.5 pr-3 text-right tabular-nums">{fmtInt(b.control_before)}</td>
              <td className="py-1.5 pr-3" />
              <td className="py-1.5 text-[var(--text-secondary)]">{b.control_count} similar video{b.control_count === 1 ? "" : "s"}</td>
            </tr>
            <CheckRow label={o.check_7 ? "Days 1–7 after" : `Days 1–7 after (checked ${due(7)})`} check={o.check_7} before={b.before?.views ?? null} controlBefore={b.control_before} />
            <CheckRow label={o.check_14 ? "Days 8–14 after" : `Days 8–14 after (checked ${due(14)})`} check={o.check_14} before={b.before?.views ?? null} controlBefore={b.control_before} />
          </tbody>
        </table>
      </div>
      {o.verdict_note && <p className="mt-2 text-sm text-[var(--text-secondary)]">{o.verdict_note}</p>}
    </Card>
  );
}
