import { useState } from "react";
import { api, fmtDateTime, type Status } from "../api";
import { Badge, Button, Card, ErrorNote, Loading, PageHeader, useApi } from "../components/ui";

const CONN: { key: string; label: string; how: string }[] = [
  { key: "youtube", label: "YouTube", how: "Set YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN in the server .env file. Create the refresh token once with: python -m analyst.cli youtube-login client_secret.json (add --write so Proposals can be applied)." },
  { key: "instagram", label: "Instagram", how: "Coming in a later phase (needs a Creator/Business account)." },
  { key: "facebook", label: "Facebook Page", how: "Coming in a later phase." },
  { key: "tiktok", label: "TikTok", how: "Coming after the TikTok developer app is approved." },
  { key: "telegram", label: "Telegram", how: "Set TELEGRAM_BOT_TOKEN (from @BotFather) and TELEGRAM_CHAT_ID. Message the bot to find your chat id." },
  { key: "claude", label: "Claude API", how: "Set ANTHROPIC_API_KEY from platform.claude.com. Set a small monthly spend limit." },
];

const JOBS: Record<string, string> = { collect: "Collect data", alerts: "Check alerts", report: "Weekly report + proposals" };

export default function Settings() {
  const { data, error, loading, reload } = useApi<Status>("/status");
  const [msg, setMsg] = useState<string | null>(null);

  async function run(job: string) {
    try {
      await api(`/jobs/${job}`, { method: "POST" });
      setMsg(`${JOBS[job]} started.`);
      setTimeout(() => void reload(), 1500);
    } catch (e) {
      setMsg((e as Error).message);
    }
  }

  async function logout() {
    await api("/logout", { method: "POST" });
    window.location.href = "/";
  }

  if (loading) return <Loading />;
  if (error) return <ErrorNote message={error} />;
  const s = data!;

  return (
    <>
      <PageHeader title="Settings" subtitle={`Scheduler time zone: ${s.timezone}`} actions={<Button variant="secondary" onClick={logout}>Sign out</Button>} />
      {msg && <p className="mb-4 text-sm text-[var(--text-secondary)]">{msg}</p>}
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Connected accounts">
          <ul className="divide-y divide-black/5 dark:divide-white/5">
            {CONN.map((c) => (
              <li key={c.key} className="py-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium">{c.label}</span>
                  <Badge tone={s.connections[c.key] ? "executed" : "rejected"}>{s.connections[c.key] ? "connected" : "not yet"}</Badge>
                </div>
                {!s.connections[c.key] && <p className="mt-1 text-xs text-[var(--text-secondary)]">{c.how}</p>}
              </li>
            ))}
          </ul>
        </Card>

        <div className="space-y-5">
          <Card title="Scheduled jobs">
            <ul className="space-y-3">
              {Object.entries(JOBS).map(([id, label]) => (
                <li key={id} className="flex items-center justify-between gap-3">
                  <div>
                    <p className="text-sm font-medium">{label}</p>
                    <p className="text-xs text-[var(--text-secondary)]">
                      {s.running_jobs.includes(id) ? "Running…" : s.next_runs[id] ? `Next ${fmtDateTime(s.next_runs[id])}` : "Scheduler off"}
                    </p>
                  </div>
                  <Button variant="secondary" onClick={() => run(id)} disabled={s.running_jobs.includes(id)}>Run</Button>
                </li>
              ))}
            </ul>
          </Card>

          <Card title="Job history" action={<button className="text-xs text-[var(--text-secondary)] hover:underline" onClick={() => void reload()}>Reload</button>}>
            {!s.job_history.length ? <p className="text-sm text-[var(--text-secondary)]">None yet.</p> : (
              <ul className="space-y-2 text-sm">
                {s.job_history.map((r) => (
                  <li key={r.id} className="flex justify-between gap-3">
                    <span className="min-w-0">
                      <span className="font-medium">{JOBS[r.job] ?? r.job}</span>
                      <span className="block truncate text-xs text-[var(--text-secondary)]" title={r.detail ?? ""}>{r.detail ?? "running…"}</span>
                    </span>
                    <span className="shrink-0 text-right text-xs text-[var(--text-secondary)]">
                      {fmtDateTime(r.started_at)}
                      <span className={`block ${r.ok === 0 ? "text-[var(--critical)]" : ""}`}>{r.ok === null ? "" : r.ok ? "succeeded" : "failed"}</span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </>
  );
}
