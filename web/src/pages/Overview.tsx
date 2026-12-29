import { useState } from "react";
import { Link } from "react-router-dom";
import type { ReactNode } from "react";
import { api, CLOUD, fmt, fmtDate, fmtInt, fmtUsd, PLATFORM_LABEL, type Daily, type Post, type Proposal, type Summary } from "../api";
import { DailyBars, RetentionRow, TrendLine } from "../components/charts";
import { Icon, PlatformIcon, PlatformName } from "../components/icons";
import { Button, Card, Empty, ErrorNote, Loading, Meter, PageHeader, PostStatus, StatTile, useApi } from "../components/ui";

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

// Same rule as metrics.new_and_upcoming: scheduled; private or unlisted uploads from the last 30 days;
// public posts from the last 3 days.
function isNewOrUpcoming(p: Post): boolean {
  if (p.status === "scheduled") return true;
  if (p.status === "private" || p.status === "unlisted") {
    return !!p.published_at && Date.now() - Date.parse(p.published_at) <= 30 * 86_400_000;
  }
  return p.age_days !== null && p.age_days <= 3;
}

function newAndUpcoming(posts: Post[], platform: string): Post[] {
  const mine = posts.filter((p) => p.platform === platform && isNewOrUpcoming(p));
  const scheduled = mine.filter((p) => p.status === "scheduled")
    .sort((a, b) => (a.scheduled_for ?? "").localeCompare(b.scheduled_for ?? ""));
  const others = mine.filter((p) => p.status !== "scheduled")
    .sort((a, b) => (b.published_at ?? "").localeCompare(a.published_at ?? ""));
  return [...scheduled, ...others].slice(0, 6);
}

function checkPrompt(p: Post): string {
  return p.status === "scheduled" || p.status === "private" || p.status === "unlisted"
    ? `Check my video "${p.title}" before it goes public: title, description, tags, length, and publish time.`
    : `How is my new video "${p.title}" doing so far, and what should I change?`;
}

function UpcomingList({ posts }: { posts: Post[] }) {
  return (
    <ul className="divide-y divide-black/5 dark:divide-white/5">
      {posts.map((p) => (
        <li key={p.post_id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium" title={p.title}>{p.title}</p>
            <p className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-[var(--text-secondary)]">
              <PostStatus post={p} />
              {!p.status || p.status === "public" ? (p.age_days === 0 ? "Published today" : `Published ${p.age_days} days ago`) : null}
              <span>{p.format === "long" ? "Long video" : p.format === "short" ? "Short" : "Clip"} · {fmt(p.duration_min, 0)} min</span>
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-4">
            <div className="text-right">
              <p className="text-sm font-semibold tabular-nums">{fmtInt(p.views_now ?? p.views_total)}</p>
              <p className="text-xs text-[var(--text-secondary)]">{p.views_now != null ? "views now" : "views"}</p>
            </div>
            {!CLOUD && (
              <Link to={`/ask?q=${encodeURIComponent(checkPrompt(p))}`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-black/10 px-3 py-1.5 text-xs font-medium hover:bg-black/5 dark:border-white/15 dark:hover:bg-white/5">
                <Icon name="bulb" className="h-3.5 w-3.5" />Check with Ask AI
              </Link>
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}

/** One block per platform: its logo and name on top, then its cards. */
function PlatformSection({ platform, detail, children }: { platform: string; detail?: string; children: ReactNode }) {
  return (
    <section className="space-y-4" aria-label={PLATFORM_LABEL[platform] ?? platform}>
      <div className="flex flex-wrap items-center gap-3 border-b border-black/5 pb-2 pt-3 dark:border-white/10">
        <PlatformIcon platform={platform} className="h-7 w-7" />
        <h2 className="text-lg font-semibold">{PLATFORM_LABEL[platform] ?? platform}</h2>
        {detail && <span className="text-sm text-[var(--text-secondary)]">{detail}</span>}
      </div>
      {children}
    </section>
  );
}

export default function Overview() {
  const summary = useApi<Summary>("/summary");
  const daily = useApi<Daily[]>("/daily?days=90");
  const props = useApi<Proposal[]>("/proposals");
  const posts = useApi<Post[]>("/posts");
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
              <StatTile icon={<PlatformIcon platform="youtube" />} label="YouTube views, 7 days" value={fmtInt(yt.this_week.views)} delta={yt.change_pct?.views} hint="vs last week" />
              <StatTile icon={<PlatformIcon platform="youtube" />} label="YouTube watch hours, 7 days" value={fmt(yt.this_week.watch_hours, 1)} delta={yt.change_pct?.watch_hours} hint="vs last week" />
              <StatTile icon={<PlatformIcon platform="youtube" />} label="YouTube net subscribers, 7 days" value={`${yt.this_week.subs_net >= 0 ? "+" : ""}${fmtInt(yt.this_week.subs_net)}`} delta={yt.change_pct?.subs_net} />
              <StatTile icon={<Icon name="coin" className="h-4 w-4 text-[var(--series-4)]" />} label="Estimated Whop payout" value={fmtUsd(s.whop_total_estimate_usd)} hint={`${s.whop.length} clips`} />
            </div>
          )}

          {s.accounts.some((a) => a.platform !== "youtube") && (
            <Card title="All platforms, last 7 days" icon={<Icon name="all" />}>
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
                        <td className="py-2 font-medium"><PlatformName platform={a.platform} /></td>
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

          {[...s.accounts].sort((a, b) => Number(b.platform === "youtube") - Number(a.platform === "youtube")).map((a) => (
            <PlatformSection key={a.platform + a.account} platform={a.platform}
              detail={a.data_until ? `Data through ${fmtDate(a.data_until)}` : undefined}>
              {newAndUpcoming(posts.data ?? [], a.platform).length > 0 && (
                <Card title="New and scheduled" icon={<Icon name="clock" />}>
                  <p className="-mt-1 mb-2 text-xs text-[var(--text-secondary)]">Not public yet, or published in the last 3 days. Ask AI can review them before they go live.</p>
                  <UpcomingList posts={newAndUpcoming(posts.data ?? [], a.platform)} />
                </Card>
              )}
              {a.platform === "youtube" && yt?.monetization_progress && (
                <Card title="Monetization progress" icon={<Icon name="target" />}>
                  <div className="grid gap-6 md:grid-cols-2">
                    <Meter label="Watch hours, 12 months" value={yt.monetization_progress.watch_hours_365d} target={yt.monetization_progress.target_hours} unit="hours" eta={yt.monetization_progress.eta_days_to_target_hours} />
                    <Meter label="Subscribers" value={yt.monetization_progress.subscribers} target={yt.monetization_progress.target_subscribers} unit="" eta={yt.monetization_progress.eta_days_to_target_subscribers} />
                  </div>
                  <p className="mt-4 text-xs text-[var(--text-secondary)]">{yt.monetization_progress.note}</p>
                </Card>
              )}

              {a.platform === "youtube" && ytDaily.length > 0 && (
                <div className="grid gap-5 lg:grid-cols-2">
                  <Card title="Daily views, 90 days" icon={<Icon name="chart" />}>
                    <TrendLine data={ytDaily.map((d) => ({ date: d.date, value: d.views }))} unit="views" label="Chart of YouTube daily views over the last 90 days" />
                  </Card>
                  <Card title="Daily watch hours, 90 days" icon={<Icon name="clock" />}>
                    <DailyBars data={ytDaily.map((d) => ({ date: d.date, value: d.watch_minutes / 60 }))} unit="hours" label="Chart of YouTube daily watch hours over the last 90 days" />
                  </Card>
                </div>
              )}

              <div className="grid gap-5 lg:grid-cols-2">
                <Card title="Fastest growing this week" icon={<Icon name="up" className="h-4 w-4 text-[var(--good)]" />}>
                  <PostList posts={a.top_posts_7d} empty="No 7-day data yet." />
                </Card>
                <Card title="Needs attention" icon={<Icon name="alert" className="h-4 w-4 text-[var(--critical)]" />}>
                  <PostList posts={a.weakest_posts_7d} empty="No recent posts are falling behind." />
                </Card>
              </div>

              {a.platform === "youtube" && (a.breakdown_28d.traffic_source || a.breakdown_28d.country) && (
                <div className="grid gap-5 lg:grid-cols-2">
                  {a.breakdown_28d.traffic_source && (
                    <Card title="Traffic sources, 28 days" icon={<Icon name="compass" />}><ShareBars rows={a.breakdown_28d.traffic_source} labels={TRAFFIC} /></Card>
                  )}
                  {a.breakdown_28d.country && (
                    <Card title="Viewer countries, 28 days" icon={<Icon name="globe" />}><ShareBars rows={a.breakdown_28d.country} /></Card>
                  )}
                </div>
              )}

              {a.platform === "youtube" && a.latest_long_video_retention && a.latest_long_video_retention.length > 0 && (
                <Card title="Viewers still watching, latest long videos" icon={<Icon name="eye" />}>
                  <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
                    {a.latest_long_video_retention.map((r) => (
                      <div key={r.post_id}>
                        <p className="mb-2 truncate text-sm font-medium" title={r.title}>{r.title}</p>
                        <RetentionRow points={r.audience_remaining_pct} />
                      </div>
                    ))}
                  </div>
                </Card>
              )}
            </PlatformSection>
          ))}
        </div>
      )}
    </>
  );
}
