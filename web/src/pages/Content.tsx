import { useMemo, useState } from "react";
import { fmt, fmtInt, PLATFORM_LABEL, type Post } from "../api";
import { Card, Empty, ErrorNote, Loading, PageHeader, useApi } from "../components/ui";

type Key = "title" | "age_days" | "views_total" | "views_7d" | "ratio_vs_median" | "avg_pct_viewed" | "watch_hours_total";

const COLS: { key: Key; label: string; num?: boolean }[] = [
  { key: "title", label: "Title" },
  { key: "age_days", label: "Age (days)", num: true },
  { key: "views_total", label: "Total views", num: true },
  { key: "views_7d", label: "7-day views", num: true },
  { key: "ratio_vs_median", label: "vs median", num: true },
  { key: "avg_pct_viewed", label: "% viewed", num: true },
  { key: "watch_hours_total", label: "Watch hours", num: true },
];

const FORMAT: Record<string, string> = { long: "Long", short: "Short", clip: "Clip" };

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
  const select = "rounded-lg border border-black/10 bg-[var(--surface)] px-3 py-2 text-sm dark:border-white/15";

  return (
    <>
      <PageHeader title="Content" subtitle="Every video and clip. Click a column header to sort. “vs median” compares 7-day views with recent posts of the same format." />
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
        </select>
      </div>
      <Card className="overflow-hidden p-0">
        {!rows.length ? <div className="p-5"><Empty>No matching content.</Empty></div> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="border-b border-black/5 text-left text-xs text-[var(--text-secondary)] dark:border-white/5">
                <tr>
                  {COLS.map((c) => (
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
                      {p.url ? <a href={p.url} target="_blank" rel="noreferrer" className="font-medium hover:underline">{p.title}</a> : <span className="font-medium">{p.title}</span>}
                      <p className="text-xs text-[var(--text-secondary)]">
                        {PLATFORM_LABEL[p.platform!] ?? p.platform} · {FORMAT[p.format] ?? p.format}
                        {p.campaign_id ? ` · campaign ${p.campaign_id}` : ""}
                      </p>
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{fmtInt(p.age_days)}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{fmtInt(p.views_total)}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{fmtInt(p.views_7d)}</td>
                    <td className={`px-4 py-2.5 text-right tabular-nums ${p.ratio_vs_median !== null && p.ratio_vs_median < 0.5 ? "text-[var(--critical)]" : ""}`}>
                      {p.ratio_vs_median === null ? "–" : `${fmt(p.ratio_vs_median, 2)}×`}
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{p.avg_pct_viewed === null ? "–" : `${fmt(p.avg_pct_viewed, 1)}%`}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{fmt(p.watch_hours_total, 1)}</td>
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
