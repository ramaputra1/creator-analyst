import { useState } from "react";
import { Link } from "react-router-dom";
import { api, CLOUD, fmt, fmtDate, fmtInt, fmtUsd, PLATFORM_LABEL, type Daily, type Post, type Proposal, type Summary } from "../api";
import { DailyBars, RetentionRow, TrendLine } from "../components/charts";
import { Button, Card, Empty, ErrorNote, Loading, Meter, PageHeader, StatTile, useApi } from "../components/ui";

const TRAFFIC: Record<string, string> = {
  YT_SEARCH: "YouTube search",
  RELATED_VIDEO: "Suggested videos",
  SHORTS: "Shorts feed",
  BROWSE: "Browse features",
  SUBSCRIBER: "Subscribers",
  EXT_URL: "External",
  PLAYLIST: "Playlist",
  NO_LINK_OTHER: "Direct / other",
  YT_CHANNEL: "Channel pages",
  NOTIFICATION: "Notifications",
  END_SCREEN: "End screens",
};

function PostList({ posts, empty }: { posts: Post[]; empty: string }) {
  if (!posts.length) return <Empty>{empty}</Empty>;
  return (
    <ul className="divide-y divide-black/5 dark:divide-white/5">
      {posts.map((p) => (
        <li key={p.post_id} className="flex items-center justify-between gap-3 py-2.5">
          <div className="min-w-0">
            <p className="truncate text-sm font-medium">{p.title}</p>
            <p className="text-xs text-[var(--text-secondary)]">
              {p.format === "long" ? "Long video" : p.format === "short" ? "Short" : "Clip"} · {p.age_days} days old
            </p>
          </div>
          <div className="shrink-0 text-right">
            <p className="text-sm font-semibold tabular-nums">{fmtInt(p.views_7d ?? p.views_total)}</p>
            <p className="text-xs tabular-nums text-[var(--text-secondary)]">
              {p.views_7d == null ? "total views" : p.ratio_vs_median == null ? "7-day views" : `${fmt(p.ratio_vs_median, 1)}× median`}
            </p>
          </div>
        </li>
      ))}
    </ul>
  );
}

function ShareBars({ rows, labels }: { rows: { name: string; views_pct: number }[]; labels?: Record<string, string> }) {
  const max = Math.max(...rows.map((r) => r.views_pct), 1);
  return (
    <ul className="space-y-2.5">
      {rows.map((r) => (
        <li key={r.name}>
          <div className="flex justify-between text-sm">
            <span>{labels?.[r.name] ?? r.name}</span>
            <span className="tabular-nums text-[var(--text-secondary)]">{fmt(r.views_pct, 1)}%</span>
          </div>
          <div className="mt-1 h-1.5 rounded-full bg-[var(--grid)]">
            <div className="h-full rounded-full bg-[var(--series-1)]" style={{ width: `${(r.views_pct / max) * 100}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

export default function Overview() {
  const summary = useApi<Summary>("/summary");
  const daily = useApi<Daily[]>("/daily?days=90");
  const props = useApi<Proposal[]>("/proposals");
  const [msg, setMsg] = useState<string | null>(null);

  async function collect() {
    try {
      await api("/jobs/collect", { method: "POST" });
      setMsg("Data collection started. Reload this page in 1–2 minutes.");
    } catch (e) {
      setMsg((e as Error).message);
    }
  }

  if (summary.loading && !summary.data) return <Loading />;
  if (summary.error) return <ErrorNote message={summary.error} />;
  const s = summary.data!;
  const yt = s.accounts.find((a) => a.platform === "youtube");
  const pending = (props.data ?? []).filter((p) => p.status === "pending").length;
  const ytDaily = (daily.data ?? []).filter((d) => d.platform === "youtube");

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle={yt?.data_until ? `YouTube data through ${fmtDate(yt.data_until)} (YouTube lags 2–3 days)` : "No daily data yet"}
        actions={CLOUD ? undefined : <Button variant="secondary" onClick={collect}>Collect data now</Button>}
      />
      {msg && <p className="mb-4 text-sm text-[var(--text-secondary)]">{msg}</p>}

      {!s.accounts.length ? (
        <Empty>{CLOUD ? "No data yet. Connect an account in the Social Analyst app on your computer."
          : <>No data yet. Connect an account on the <Link className="underline" to="/settings">Settings</Link> page.</>}</Empty>
      ) : (
        <div className="space-y-5">
          {pending > 0 && (
            <Link to="/proposals" className="block rounded-xl border border-[var(--series-1)]/30 bg-[var(--series-1)]/5 px-5 py-3 text-sm">
              <span className="font-semibold">{pending} change proposal(s)</span> from the AI waiting for approval →
            </Link>
          )}

          {yt?.this_week && (
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <StatTile label="Views, 7 days" value={fmtInt(yt.this_week.views)} delta={yt.change_pct?.views} hint="vs last week" />
              <StatTile label="Watch hours, 7 days" value={fmt(yt.this_week.watch_hours, 1)} delta={yt.change_pct?.watch_hours} hint="vs last week" />
              <StatTile label="Net subscribers, 7 days" value={`${yt.this_week.subs_net >= 0 ? "+" : ""}${fmtInt(yt.this_week.subs_net)}`} delta={yt.change_pct?.subs_net} />
              <StatTile label="Estimated Whop payout" value={fmtUsd(s.whop_total_estimate_usd)} hint={`${s.whop.length} clips`} />
            </div>
          )}

          {s.accounts.some((a) => a.platform !== "youtube") && (
            <Card title="All platforms, last 7 days">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-[var(--text-secondary)]">
                  <tr><th className="py-1 font-medium">Platform</th><th className="text-right font-medium">Views</th>
                    <th className="text-right font-medium">vs last week</th><th className="text-right font-medium">Followers</th>
                    <th className="text-right font-medium">Data through</th></tr>
                </thead>
                <tbody className="tabular-nums">
                  {s.accounts.map((a) => {
                    const d = a.change_pct?.views;
                    return (
                      <tr key={a.platform + a.account} className="border-t border-black/5 dark:border-white/5">
                        <td className="py-2 font-medium">{PLATFORM_LABEL[a.platform] ?? a.platform}</td>
                        <td className="text-right">{a.this_week ? fmtInt(a.this_week.views) : "–"}</td>
                        <td className={`text-right ${d == null ? "" : d >= 0 ? "text-[var(--good)]" : "text-[var(--critical)]"}`}>
                          {d == null ? "–" : `${d >= 0 ? "▲" : "▼"} ${fmt(Math.abs(d), 1)}%`}
                        </td>
                        <td className="text-right">{fmtInt(a.followers)}</td>
                        <td className="text-right text-[var(--text-secondary)]">{a.data_until ? fmtDate(a.data_until) : "–"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Card>
          )}

          {yt?.monetization_progress && (
            <Card title="YouTube monetization progress">
              <div className="grid gap-6 md:grid-cols-2">
                <Meter label="Watch hours, 12 months" value={yt.monetization_progress.watch_hours_365d} target={yt.monetization_progress.target_hours} unit="hours" eta={yt.monetization_progress.eta_days_to_target_hours} />
                <Meter label="Subscribers" value={yt.monetization_progress.subscribers} target={yt.monetization_progress.target_subscribers} unit="" eta={yt.monetization_progress.eta_days_to_target_subscribers} />
              </div>
              <p className="mt-4 text-xs text-[var(--text-secondary)]">{yt.monetization_progress.note}</p>
            </Card>
          )}

          {ytDaily.length > 0 && (
            <div className="grid gap-5 lg:grid-cols-2">
              <Card title="YouTube daily views, 90 days">
                <TrendLine data={ytDaily.map((d) => ({ date: d.date, value: d.views }))} unit="views" label="Chart of YouTube daily views over the last 90 days" />
              </Card>
              <Card title="YouTube daily watch hours, 90 days">
                <DailyBars data={ytDaily.map((d) => ({ date: d.date, value: d.watch_minutes / 60 }))} unit="hours" label="Chart of YouTube daily watch hours over the last 90 days" />
              </Card>
            </div>
          )}

          {[...s.accounts].sort((a, b) => Number(b.platform === "youtube") - Number(a.platform === "youtube")).map((a) => (
            <div key={a.platform + a.account} className="grid gap-5 lg:grid-cols-2">
              <Card title={`${PLATFORM_LABEL[a.platform] ?? a.platform}: fastest growing this week`}>
                <PostList posts={a.top_posts_7d} empty="No 7-day data yet." />
              </Card>
              <Card title={`${PLATFORM_LABEL[a.platform] ?? a.platform}: needs attention`}>
                <PostList posts={a.weakest_posts_7d} empty="No recent posts are falling behind." />
              </Card>
            </div>
          ))}

          {yt && (yt.breakdown_28d.traffic_source || yt.breakdown_28d.country) && (
            <div className="grid gap-5 lg:grid-cols-2">
              {yt.breakdown_28d.traffic_source && (
                <Card title="YouTube traffic sources, 28 days"><ShareBars rows={yt.breakdown_28d.traffic_source} labels={TRAFFIC} /></Card>
              )}
              {yt.breakdown_28d.country && (
                <Card title="YouTube viewer countries, 28 days"><ShareBars rows={yt.breakdown_28d.country} /></Card>
              )}
            </div>
          )}

          {yt?.latest_long_video_retention && yt.latest_long_video_retention.length > 0 && (
            <Card title="Viewers still watching, latest long videos">
              <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
                {yt.latest_long_video_retention.map((r) => (
                  <div key={r.post_id}>
                    <p className="mb-2 truncate text-sm font-medium" title={r.title}>{r.title}</p>
                    <RetentionRow points={r.audience_remaining_pct} />
                  </div>
                ))}
              </div>
            </Card>
          )}
        </div>
      )}
    </>
  );
}
