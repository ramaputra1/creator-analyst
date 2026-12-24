import { useState } from "react";
import Markdown from "react-markdown";
import { api, CLOUD, fmtDate, fmtUsd, type Report } from "../api";
import { Button, Card, Empty, ErrorNote, Loading, PageHeader, useApi } from "../components/ui";

export default function Reports() {
  const { data, error, loading } = useApi<Report[]>("/reports");
  const [selected, setSelected] = useState<number | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  async function generate() {
    try {
      await api("/jobs/report", { method: "POST" });
      setMsg("Claude is writing the report (1–2 minutes). The result is also sent to Telegram. Reload this page later.");
    } catch (e) {
      setMsg((e as Error).message);
    }
  }

  if (loading) return <Loading />;
  if (error) return <ErrorNote message={error} />;
  const reports = data ?? [];
  const current = reports.find((r) => r.id === selected) ?? reports[0];

  return (
    <>
      <PageHeader title="Weekly reports" subtitle="Written automatically by the AI analyst every Monday at 07:00 (scheduler time zone)."
        actions={CLOUD ? undefined : <Button onClick={generate}>Write report now</Button>} />
      {msg && <p className="mb-4 text-sm text-[var(--text-secondary)]">{msg}</p>}
      {!current ? <Empty>No reports yet.</Empty> : (
        <div className="grid gap-5 lg:grid-cols-[220px_1fr]">
          <Card className="h-fit p-2">
            <ul>
              {reports.map((r) => (
                <li key={r.id}>
                  <button onClick={() => setSelected(r.id)}
                    className={`w-full rounded-lg px-3 py-2 text-left text-sm ${r.id === current.id ? "bg-black/5 font-medium dark:bg-white/10" : "hover:bg-black/5 dark:hover:bg-white/5"}`}>
                    {fmtDate(r.created_at)}
                    <span className="block text-xs text-[var(--text-secondary)]">data through {fmtDate(r.period_end)}</span>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
          <Card>
            <p className="mb-4 text-xs text-[var(--text-secondary)]">
              Created {fmtDate(current.created_at)} · AI cost {fmtUsd(current.cost_usd)}
            </p>
            <div className="prose-report text-sm"><Markdown>{current.markdown}</Markdown></div>
          </Card>
        </div>
      )}
    </>
  );
}
