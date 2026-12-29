import { useMemo, useState } from "react";
import { fmt, fmtInt, PLATFORM_LABEL, type Post } from "../api";
import { PlatformIcon } from "../components/icons";
import { Card, Empty, ErrorNote, ExternalLink, Loading, PageHeader, PostStatus, useApi } from "../components/ui";

type Key = "title" | "age_days" | "views_total" | "views_7d" | "views_now" | "ratio_vs_median" | "avg_pct_viewed" | "watch_hours_total"
  | "avg_view_sec" | "likes" | "comments" | "shares" | "saves" | "reach" | "skip_rate";
type Col = { key: Key; label: string; num?: boolean; show?: (p: Post) => string };

const pct = (v: number | null) => (v === null ? "–" : `${fmt(v, 1)}%`);
const sec = (v: number | null) => (v === null ? "–" : `${fmt(v, 1)} s`);

const BASE: Col[] = [
  { key: "title", label: "Title" },
  { key: "age_days", label: "Age (days)", num: true, show: (p) => fmtInt(p.age_days) },
  { key: "views_total", label: "Total views", num: true, show: (p) => fmtInt(p.views_total) },
  { key: "views_7d", label: "7-day views", num: true, show: (p) => fmtInt(p.views_7d) },
  { key: "ratio_vs_median", label: "vs median", num: true, show: (p) => (p.ratio_vs_median === null ? "–" : `${fmt(p.ratio_vs_median, 2)}×`) },
];
const C: Record<string, Col> = {
  views_now: { key: "views_now", label: "Views now", num: true, show: (p) => fmtInt(p.views_now) },
  avg_pct_viewed: { key: "avg_pct_viewed", label: "% viewed", num: true, show: (p) => pct(p.avg_pct_viewed) },
  watch_hours_total: { key: "watch_hours_total", label: "Watch hours", num: true, show: (p) => (p.watch_hours_total === null ? "–" : fmt(p.watch_hours_total, 1)) },
  avg_view_sec: { key: "avg_view_sec", label: "Avg watch", num: true, show: (p) => sec(p.avg_view_sec) },
  likes: { key: "likes", label: "Likes", num: true, show: (p) => fmtInt(p.likes) },
  comments: { key: "comments", label: "Comments", num: true, show: (p) => fmtInt(p.comments) },
  shares: { key: "shares", label: "Shares", num: true, show: (p) => fmtInt(p.shares) },
  saves: { key: "saves", label: "Saves", num: true, show: (p) => fmtInt(p.saves) },
  reach: { key: "reach", label: "Reach", num: true, show: (p) => fmtInt(p.reach) },
  skip_rate: { key: "skip_rate", label: "Skip rate", num: true, show: (p) => pct(p.skip_rate) },
};
// Each platform reports different numbers: show the ones it has.
const EXTRA: Record<string, Col[]> = {
  all: [C.likes, C.comments, C.shares],
  youtube: [C.views_now, C.avg_pct_viewed, C.watch_hours_total, C.likes],
  instagram: [C.reach, C.avg_view_sec, C.skip_rate, C.likes, C.saves, C.shares],
  facebook: [C.avg_view_sec, C.watch_hours_total],
  tiktok: [C.likes, C.comments, C.shares, C.saves],
};

const FORMAT: Record<string, string> = { long: "Long", short: "Short", clip: "Clip", post: "Photo post" };

export default function Content() {
  const { data, error, loading } = useApi<Post[]>("/posts");
  const [platform, setPlatform] = useState("all");
  const [format, setFormat] = useState("all");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<{ key: Key; desc: boolean }>({ key: "views_7d", desc: true });

  const rows = useMemo(() => {
    const list = (data ?? []).filter((p) =>
      (platform === "all" || p.platform === platform) &&
      (format === "all" || p.format === format) &&
      p.title.toLowerCase().includes(q.toLowerCase()));
    return list.sort((a, b) => {
      const av = a[sort.key] ?? -Infinity, bv = b[sort.key] ?? -Infinity;
      const cmp = typeof av === "string" ? av.localeCompare(String(bv)) : (av as number) - (bv as number);
      return sort.desc ? -cmp : cmp;
    });
  }, [data, platform, format, q, sort]);

  if (loading) return <Loading />;
  if (error) return <ErrorNote message={error} />;
  const platforms = [...new Set((data ?? []).map((p) => p.platform!))];
  const cols = [...BASE, ...(EXTRA[platform] ?? EXTRA.all)];
  const select = "rounded-lg border border-black/10 bg-[var(--surface)] px-3 py-2 text-sm dark:border-white/15";

  return (
    <>
      <PageHeader title="Content" subtitle="Every video and clip, including scheduled and private ones. Click a column header to sort. “vs median” compares 7-day views with recent posts of the same format. “Views now” is YouTube’s live counter; the other numbers arrive 2–3 days later." />
      <div className="mb-4 flex flex-wrap gap-2">
        <input placeholder="Search titles…" value={q} onChange={(e) => setQ(e.target.value)} className={`${select} min-w-56 flex-1 sm:flex-none`} />
        <select value={platform} onChange={(e) => setPlatform(e.target.value)} className={select} aria-label="Platform">
          <option value="all">All platforms</option>
          {platforms.map((p) => <option key={p} value={p}>{PLATFORM_LABEL[p] ?? p}</option>)}
        </select>
        <select value={format} onChange={(e) => setFormat(e.target.value)} className={select} aria-label="Format">
          <option value="all">All formats</option>
          <option value="long">Long video</option>
          <option value="short">Short</option>
          <option value="clip">Clip</option>
          <option value="post">Photo post</option>
        </select>
      </div>
      <Card className="overflow-hidden p-0">
        {!rows.length ? <div className="p-5"><Empty>No matching content.</Empty></div> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="border-b border-black/5 text-left text-xs text-[var(--text-secondary)] dark:border-white/5">
                <tr>
                  {cols.map((c) => (
                    <th key={c.key} className={`cursor-pointer select-none px-4 py-3 font-medium ${c.num ? "text-right" : ""}`}
                      onClick={() => setSort((s) => ({ key: c.key, desc: s.key === c.key ? !s.desc : true }))}>
                      {c.label}{sort.key === c.key ? (sort.desc ? " ↓" : " ↑") : ""}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-black/5 dark:divide-white/5">
                {rows.map((p) => (
                  <tr key={`${p.platform}-${p.post_id}`} className="hover:bg-black/[0.02] dark:hover:bg-white/[0.03]">
                    <td className="max-w-md px-4 py-2.5">
                      {p.url ? <ExternalLink href={p.url} className="font-medium hover:underline">{p.title}</ExternalLink> : <span className="font-medium">{p.title}</span>}
                      <p className="flex flex-wrap items-center gap-1.5 text-xs text-[var(--text-secondary)]">
                        <PlatformIcon platform={p.platform!} className="h-3.5 w-3.5" />
                        {PLATFORM_LABEL[p.platform!] ?? p.platform} · {FORMAT[p.format] ?? p.format}
                        {p.campaign_id ? ` · campaign ${p.campaign_id}` : ""}
                        <PostStatus post={p} />
                      </p>
                    </td>
                    {cols.slice(1).map((c) => (
                      <td key={c.key} className={`px-4 py-2.5 text-right tabular-nums ${
                        c.key === "ratio_vs_median" && p.ratio_vs_median !== null && p.ratio_vs_median < 0.5 ? "text-[var(--critical)]" : ""}`}>
                        {c.show!(p)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
