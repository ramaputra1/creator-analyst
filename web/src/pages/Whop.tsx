import { useState, type FormEvent } from "react";
import { api, fmtInt, fmtUsd, PLATFORM_LABEL, type Campaign, type Post, type Summary } from "../api";
import { PlatformName } from "../components/icons";
import { Button, Card, Empty, ErrorNote, ExternalLink, Loading, PageHeader, StatTile, useApi } from "../components/ui";

const input = "w-full rounded-lg border border-black/10 bg-transparent px-3 py-2 text-sm outline-none focus:border-[var(--series-1)] dark:border-white/15";

export default function WhopPage() {
  const summary = useApi<Summary>("/summary");
  const campaigns = useApi<Campaign[]>("/campaigns");
  const posts = useApi<Post[]>("/posts");
  const [form, setForm] = useState({ campaign_id: "", name: "", platforms: "", cpm_usd: "", max_payout_usd: "", window_days: "30" });
  const [link, setLink] = useState({ post: "", campaign_id: "" });
  const [err, setErr] = useState<string | null>(null);

  const reload = () => Promise.all([summary.reload(), campaigns.reload(), posts.reload()]);

  async function addCampaign(e: FormEvent) {
    e.preventDefault();
    setErr(null);
    try {
      await api("/campaigns", { method: "POST", json: {
        campaign_id: form.campaign_id.trim(), name: form.name.trim(), platforms: form.platforms.trim(),
        cpm_usd: Number(form.cpm_usd), max_payout_usd: form.max_payout_usd ? Number(form.max_payout_usd) : null,
        window_days: Number(form.window_days) || 30,
      } });
      setForm({ campaign_id: "", name: "", platforms: "", cpm_usd: "", max_payout_usd: "", window_days: "30" });
      await reload();
    } catch (e2) {
      setErr((e2 as Error).message);
    }
  }

  async function linkClip(e: FormEvent) {
    e.preventDefault();
    const [platform, post_id] = link.post.split("|");
    try {
      await api("/campaigns/link", { method: "POST", json: { platform, post_id, campaign_id: link.campaign_id } });
      setLink({ post: "", campaign_id: "" });
      await reload();
    } catch (e2) {
      setErr((e2 as Error).message);
    }
  }

  async function remove(cid: string) {
    if (!window.confirm(`Delete campaign ${cid}? Linked clips will be unlinked.`)) return;
    await api(`/campaigns/${encodeURIComponent(cid)}`, { method: "DELETE" });
    await reload();
  }

  if (summary.loading || campaigns.loading) return <Loading />;
  if (summary.error) return <ErrorNote message={summary.error} />;
  const s = summary.data!;
  const unlinked = (posts.data ?? []).filter((p) => !p.campaign_id);

  return (
    <>
      <PageHeader title="Whop Content Rewards"
        subtitle="Estimated payout = views ÷ 1,000 × campaign rate, capped at the maximum payout. Official numbers still come from the Whop dashboard." />
      {err && <div className="mb-4"><ErrorNote message={err} /></div>}
      <div className="grid gap-4 sm:grid-cols-3">
        <StatTile label="Estimated total payout" value={fmtUsd(s.whop_total_estimate_usd)} />
        <StatTile label="Linked clips" value={fmtInt(s.whop.length)} />
        <StatTile label="Campaigns" value={fmtInt(campaigns.data?.length ?? 0)} />
      </div>

      <Card title="Clips per campaign" className="mt-5">
        {!s.whop.length ? <Empty>No clips linked to a campaign yet.</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-[var(--text-secondary)]">
                <tr>
                  <th className="pb-2 font-medium">Clip</th><th className="pb-2 font-medium">Campaign</th>
                  <th className="pb-2 text-right font-medium">Views</th><th className="pb-2 text-right font-medium">Rate /1,000</th>
                  <th className="pb-2 text-right font-medium">Estimate</th><th className="pb-2 text-right font-medium">Days left</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-black/5 dark:divide-white/5">
                {s.whop.map((w) => (
                  <tr key={w.url}>
                    <td className="py-2"><ExternalLink href={w.url} className="font-medium hover:underline">{w.clip}</ExternalLink>
                      <span className="block text-xs text-[var(--text-secondary)]"><PlatformName platform={w.platform} /></span></td>
                    <td className="py-2">{w.campaign}</td>
                    <td className="py-2 text-right tabular-nums">{fmtInt(w.views)}</td>
                    <td className="py-2 text-right tabular-nums">{fmtUsd(w.rate_per_1000_usd)}</td>
                    <td className="py-2 text-right font-medium tabular-nums">{fmtUsd(w.estimated_payout_usd)}</td>
                    <td className={`py-2 text-right tabular-nums ${w.days_left_in_window !== null && w.days_left_in_window <= 3 ? "text-[var(--critical)]" : ""}`}>
                      {w.days_left_in_window === null ? "–" : Math.max(0, w.days_left_in_window)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <Card title="Campaigns">
          {!campaigns.data?.length ? <Empty>No campaigns yet.</Empty> : (
            <ul className="divide-y divide-black/5 dark:divide-white/5">
              {campaigns.data.map((c) => (
                <li key={c.campaign_id} className="flex items-center justify-between gap-3 py-2.5">
                  <div>
                    <p className="text-sm font-medium">{c.name}</p>
                    <p className="text-xs text-[var(--text-secondary)]">
                      {c.campaign_id} · {fmtUsd(c.cpm_usd)}/1,000 views{c.max_payout_usd ? ` · max ${fmtUsd(c.max_payout_usd)}` : ""} · {c.window_days} days{c.platforms ? ` · ${c.platforms}` : ""}
                    </p>
                  </div>
                  <Button variant="danger" onClick={() => remove(c.campaign_id)}>Delete</Button>
                </li>
              ))}
            </ul>
          )}
          <form onSubmit={addCampaign} className="mt-5 grid grid-cols-2 gap-3 border-t border-black/5 pt-5 dark:border-white/5">
            <p className="col-span-2 text-sm font-medium">Add campaign</p>
            <input className={input} placeholder="Short ID, e.g. podcastx" required value={form.campaign_id} onChange={(e) => setForm({ ...form, campaign_id: e.target.value })} />
            <input className={input} placeholder="Campaign name" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            <input className={input} placeholder="Rate in US$ per 1,000 views" required type="number" step="0.01" min="0.01" value={form.cpm_usd} onChange={(e) => setForm({ ...form, cpm_usd: e.target.value })} />
            <input className={input} placeholder="Max payout per clip (optional)" type="number" step="0.01" value={form.max_payout_usd} onChange={(e) => setForm({ ...form, max_payout_usd: e.target.value })} />
            <input className={input} placeholder="Platforms, e.g. tiktok,instagram" value={form.platforms} onChange={(e) => setForm({ ...form, platforms: e.target.value })} />
            <input className={input} placeholder="Days counted (default 30)" type="number" value={form.window_days} onChange={(e) => setForm({ ...form, window_days: e.target.value })} />
            <div className="col-span-2"><Button type="submit">Save campaign</Button></div>
          </form>
        </Card>

        <Card title="Link a clip to a campaign">
          <form onSubmit={linkClip} className="space-y-3">
            <select className={input} required value={link.post} onChange={(e) => setLink({ ...link, post: e.target.value })} aria-label="Clip">
              <option value="">Choose a clip…</option>
              {unlinked.map((p) => <option key={`${p.platform}|${p.post_id}`} value={`${p.platform}|${p.post_id}`}>{PLATFORM_LABEL[p.platform!] ?? p.platform}: {p.title}</option>)}
            </select>
            <select className={input} required value={link.campaign_id} onChange={(e) => setLink({ ...link, campaign_id: e.target.value })} aria-label="Campaign">
              <option value="">Choose a campaign…</option>
              {(campaigns.data ?? []).map((c) => <option key={c.campaign_id} value={c.campaign_id}>{c.name}</option>)}
            </select>
            <Button type="submit" disabled={!link.post || !link.campaign_id}>Link</Button>
          </form>
          <p className="mt-4 text-xs text-[var(--text-secondary)]">The AI will never propose edits to linked clips, so campaign rules are not broken.</p>
        </Card>
      </div>
    </>
  );
}
