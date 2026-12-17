// Settings page: BLUEPRINT section 12.1.
import { useEffect, useState, type ReactNode } from "react";
import {
  api, fmtDateTime, fmtUsd, PLATFORM_LABEL, saveSettings,
  type AccountProfile, type SecretStatus, type SettingsValues, type Status,
} from "../api";
import { SecretField, StatusBadge, TelegramConnect, useConnections, YouTubeConnect } from "../components/connect";
import { Button, Card, ErrorNote, Field, Loading, Note, PageHeader, Select, TextInput, Toggle, useApi } from "../components/ui";

const SECTIONS = [
  { id: "ai", label: "AI" },
  { id: "accounts", label: "Accounts" },
  { id: "telegram", label: "Telegram" },
  { id: "schedule", label: "Schedule" },
  { id: "goals", label: "Goals" },
  { id: "profile", label: "Profile" },
  { id: "app", label: "App" },
] as const;
type SectionId = (typeof SECTIONS)[number]["id"];

const JOBS: Record<string, string> = {
  collect: "Collect data",
  alerts: "Check alerts",
  report: "Weekly report + proposals",
  backup: "Back up the database",
};

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].map((d) => ({
  value: d,
  label: { mon: "Monday", tue: "Tuesday", wed: "Wednesday", thu: "Thursday", fri: "Friday", sat: "Saturday", sun: "Sunday" }[d]!,
}));

const MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"];
const EFFORTS = ["low", "medium", "high", "xhigh", "max"].map((e) => ({ value: e, label: e }));

type Msg = { tone: "good" | "error"; text: string } | null;

/** Edit a copy of some settings keys and save them together. */
function useDraft<K extends keyof SettingsValues>(settings: SettingsValues, keys: K[], onSaved: (s: SettingsValues) => void) {
  const pick = () => Object.fromEntries(keys.map((k) => [k, settings[k]])) as Pick<SettingsValues, K>;
  const [draft, setDraft] = useState(pick);
  const [msg, setMsg] = useState<Msg>(null);
  const [saving, setSaving] = useState(false);
  const dirty = JSON.stringify(draft) !== JSON.stringify(pick());
  const set = <F extends K>(key: F, value: SettingsValues[F]) => setDraft((d) => ({ ...d, [key]: value }));
  async function save() {
    setSaving(true);
    try {
      onSaved(await saveSettings(draft));
      setMsg({ tone: "good", text: "Saved." });
    } catch (e) {
      setMsg({ tone: "error", text: (e as Error).message });
    } finally {
      setSaving(false);
    }
  }
  return { draft, set, save, dirty, saving, msg };
}

function SaveRow({ dirty, saving, onSave, msg }: { dirty: boolean; saving: boolean; onSave: () => void; msg: Msg }) {
  return (
    <div className="flex flex-wrap items-center gap-3 pt-2">
      <Button onClick={onSave} disabled={!dirty || saving}>{saving ? "Saving…" : "Save"}</Button>
      {msg && <span className={`text-sm ${msg.tone === "error" ? "text-[var(--critical)]" : "text-[var(--text-secondary)]"}`}>{msg.text}</span>}
    </div>
  );
}

const num = (v: string) => (v.trim() === "" ? NaN : Number(v));

// ---- sections ------------------------------------------------------------
function AiSection({ settings, secrets, status, onSaved, reloadSecrets }: {
  settings: SettingsValues; secrets: SecretStatus | null; status: Status;
  onSaved: (s: SettingsValues) => void; reloadSecrets: () => void;
}) {
  const d = useDraft(settings, ["ai.model_report", "ai.model_chat", "ai.effort", "ai.monthly_budget_usd"], onSaved);
  const budget = settings["ai.monthly_budget_usd"];
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title="Claude API key">
        <div className="space-y-3">
          <SecretField name="anthropic_api_key" label="API key" status={secrets} onSaved={reloadSecrets}
            hint="From platform.claude.com > API keys. Set a small monthly spend limit there too." />
          <p className="text-xs text-[var(--text-secondary)]">Other AI providers (OpenAI, Gemini, Ollama) arrive in a later update.</p>
        </div>
      </Card>
      <Card title="Models and budget">
        <div className="space-y-4">
          <datalist id="models">{MODELS.map((m) => <option key={m} value={m} />)}</datalist>
          <Field label="Model for reports and proposals">
            <TextInput value={d.draft["ai.model_report"]} list="models" onChange={(v) => d.set("ai.model_report", v)} />
          </Field>
          <Field label="Model for Ask AI">
            <TextInput value={d.draft["ai.model_chat"]} list="models" onChange={(v) => d.set("ai.model_chat", v)} />
          </Field>
          <Field label="Effort" hint="Higher effort writes better reports and costs more.">
            <Select value={d.draft["ai.effort"]} onChange={(v) => d.set("ai.effort", v)} options={EFFORTS} />
          </Field>
          <Field label="Monthly budget (USD)" hint={`Spent this month: ${fmtUsd(status.ai_cost_month)} of ${fmtUsd(budget)}.`}>
            <TextInput type="number" min={0} step="any" value={d.draft["ai.monthly_budget_usd"]}
              onChange={(v) => d.set("ai.monthly_budget_usd", num(v))} />
          </Field>
          <SaveRow dirty={d.dirty} saving={d.saving} onSave={d.save} msg={d.msg} />
        </div>
      </Card>
    </div>
  );
}

function AccountsSection() {
  const { data, error, reload } = useConnections();
  if (error) return <ErrorNote message={error} />;
  if (!data) return <Loading />;
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title="YouTube"><YouTubeConnect conn={data.youtube} onChange={reload} /></Card>
      <Card title="Other platforms">
        <ul className="divide-y divide-black/5 dark:divide-white/5">
          {(["instagram", "facebook", "tiktok"] as const).map((p) => (
            <li key={p} className="flex items-center justify-between py-3 text-sm">
              <span className="font-medium">{PLATFORM_LABEL[p]}</span>
              <span className="flex items-center gap-2">
                <span className="text-xs text-[var(--text-secondary)]">Coming in a later update</span>
                <StatusBadge status={data[p].status} />
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function TelegramSection({ secrets, reloadSecrets }: { secrets: SecretStatus | null; reloadSecrets: () => void }) {
  const { data, error, reload } = useConnections();
  if (error) return <ErrorNote message={error} />;
  if (!data) return <Loading />;
  const onChange = async () => {
    reloadSecrets();
    return reload();
  };
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title="Telegram bot"><TelegramConnect conn={data.telegram} secrets={secrets} onChange={onChange} /></Card>
      <Card title="Commands">
        <ul className="space-y-1 text-sm text-[var(--text-secondary)]">
          <li><code>/summary</code> numbers for the last 7 days</li>
          <li><code>/proposals</code> pending proposals with Approve and Reject buttons</li>
          <li><code>/report</code> the latest weekly report</li>
          <li><code>/collect</code> collect data now</li>
          <li><code>/cost</code> AI cost this month</li>
          <li><code>/pause</code>, <code>/resume</code> stop or restart the schedule</li>
          <li>Any other message is answered by Ask AI.</li>
        </ul>
      </Card>
    </div>
  );
}

function ScheduleSection({ settings, status, onSaved }: { settings: SettingsValues; status: Status; onSaved: (s: SettingsValues) => void }) {
  const d = useDraft(settings, ["schedule.collect", "schedule.alerts", "schedule.weekly", "general.timezone", "schedule.collect_on_open"], onSaved);
  const zones = Intl.supportedValuesOf("timeZone");
  const [paused, setPaused] = useState(settings["schedule.paused"]);
  const [pauseMsg, setPauseMsg] = useState<Msg>(null);
  async function togglePause() {
    try {
      const s = await saveSettings({ "schedule.paused": !paused });
      setPaused(s["schedule.paused"]);
      onSaved(s);
      setPauseMsg(null);
    } catch (e) {
      setPauseMsg({ tone: "error", text: (e as Error).message });
    }
  }
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title="Times">
        <div className="space-y-4">
          <Field label="Collect data every day at">
            <TextInput type="time" value={d.draft["schedule.collect"]} onChange={(v) => d.set("schedule.collect", v)} />
          </Field>
          <Field label="Check alerts every day at">
            <TextInput type="time" value={d.draft["schedule.alerts"]} onChange={(v) => d.set("schedule.alerts", v)} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Weekly report on">
              <Select value={d.draft["schedule.weekly"].day} options={DAYS}
                onChange={(v) => d.set("schedule.weekly", { ...d.draft["schedule.weekly"], day: v })} />
            </Field>
            <Field label="at">
              <TextInput type="time" value={d.draft["schedule.weekly"].time}
                onChange={(v) => d.set("schedule.weekly", { ...d.draft["schedule.weekly"], time: v })} />
            </Field>
          </div>
          <Field label="Time zone" hint={`"auto" follows this computer's time zone (now ${status.timezone}).`}>
            <Select value={d.draft["general.timezone"]} onChange={(v) => d.set("general.timezone", v)}
              options={[{ value: "auto", label: "auto" }, ...zones.map((z) => ({ value: z, label: z }))]} />
          </Field>
          <Toggle label="Also collect data each time the app opens" checked={d.draft["schedule.collect_on_open"]}
            onChange={(v) => d.set("schedule.collect_on_open", v)} />
          <SaveRow dirty={d.dirty} saving={d.saving} onSave={d.save} msg={d.msg} />
        </div>
      </Card>
      <Card title="Status">
        <div className="space-y-4">
          <p className="text-sm">
            {paused ? "⏸ Every scheduled job is paused." : "▶ The schedule is running."}
          </p>
          <Button variant="secondary" onClick={togglePause}>{paused ? "Resume schedule" : "Pause schedule"}</Button>
          {pauseMsg && <Note tone="error">{pauseMsg.text}</Note>}
          <ul className="space-y-1 text-sm">
            {Object.entries(JOBS).map(([id, label]) => (
              <li key={id} className="flex justify-between gap-3">
                <span>{label}</span>
                <span className="text-[var(--text-secondary)]">{status.next_runs[id] ? fmtDateTime(status.next_runs[id]) : "–"}</span>
              </li>
            ))}
          </ul>
          <p className="text-xs text-[var(--text-secondary)]">A job missed while the laptop slept runs when it wakes up (within 6 hours).</p>
        </div>
      </Card>
    </div>
  );
}

function GoalsSection({ settings, onSaved }: { settings: SettingsValues; onSaved: (s: SettingsValues) => void }) {
  const d = useDraft(settings, ["targets", "alerts", "outcomes"], onSaved);
  const t = d.draft.targets, a = d.draft.alerts, o = d.draft.outcomes;
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title="YouTube Partner Program goals">
        <div className="space-y-4">
          <Field label="Watch hours in the last 12 months">
            <TextInput type="number" min={1} value={t.yt_watch_hours_12m} onChange={(v) => d.set("targets", { ...t, yt_watch_hours_12m: num(v) })} />
          </Field>
          <Field label="Subscribers">
            <TextInput type="number" min={1} value={t.yt_subscribers} onChange={(v) => d.set("targets", { ...t, yt_subscribers: num(v) })} />
          </Field>
        </div>
      </Card>
      <Card title="Alerts and outcome tracking">
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Spike: views ≥ median ×">
              <TextInput type="number" step="any" value={a.spike_x_median} onChange={(v) => d.set("alerts", { ...a, spike_x_median: num(v) })} />
            </Field>
            <Field label="Drop: views ≤ median ×">
              <TextInput type="number" step="any" value={a.drop_x_median} onChange={(v) => d.set("alerts", { ...a, drop_x_median: num(v) })} />
            </Field>
          </div>
          <Field label="Ignore days with fewer views than">
            <TextInput type="number" min={0} value={a.min_daily_views} onChange={(v) => d.set("alerts", { ...a, min_daily_views: num(v) })} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Outcome: minimum views">
              <TextInput type="number" min={0} value={o.min_views} onChange={(v) => d.set("outcomes", { ...o, min_views: num(v) })} />
            </Field>
            <Field label="Outcome: change threshold (%)">
              <TextInput type="number" step="any" value={o.threshold_pct} onChange={(v) => d.set("outcomes", { ...o, threshold_pct: num(v) })} />
            </Field>
          </div>
          <SaveRow dirty={d.dirty} saving={d.saving} onSave={d.save} msg={d.msg} />
        </div>
      </Card>
    </div>
  );
}

const PLATFORMS = ["youtube", "instagram", "facebook", "tiktok"].map((p) => ({ value: p, label: PLATFORM_LABEL[p] }));

function ProfileSection({ settings, onSaved }: { settings: SettingsValues; onSaved: (s: SettingsValues) => void }) {
  const d = useDraft(settings, ["general.owner", "general.language", "profile.accounts"], onSaved);
  const list = d.draft["profile.accounts"];
  const edit = (i: number, patch: Partial<AccountProfile>) =>
    d.set("profile.accounts", list.map((acc, j) => (j === i ? { ...acc, ...patch } : acc)));
  return (
    <Card title="Channel profile" action={<span className="text-xs text-[var(--text-secondary)]">Used in every AI prompt</span>}>
      <div className="space-y-5">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Your name"><TextInput value={d.draft["general.owner"]} onChange={(v) => d.set("general.owner", v)} /></Field>
          <Field label="Language for reports and answers"><TextInput value={d.draft["general.language"]} onChange={(v) => d.set("general.language", v)} /></Field>
        </div>
        {list.map((acc, i) => (
          <fieldset key={i} className="space-y-3 rounded-lg border border-black/5 p-4 dark:border-white/10">
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Platform"><Select value={acc.platform} options={PLATFORMS} onChange={(v) => edit(i, { platform: v })} /></Field>
              <Field label="Account name"><TextInput value={acc.name} onChange={(v) => edit(i, { name: v })} /></Field>
              <Field label="Target country"><TextInput value={acc.target_country ?? ""} onChange={(v) => edit(i, { target_country: v })} /></Field>
            </div>
            <Field label="Niche"><TextInput value={acc.niche} onChange={(v) => edit(i, { niche: v })} /></Field>
            <Field label="Goal"><TextInput value={acc.goal} onChange={(v) => edit(i, { goal: v })} /></Field>
            <Button variant="danger" onClick={() => d.set("profile.accounts", list.filter((_, j) => j !== i))}>Remove account</Button>
          </fieldset>
        ))}
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={() => d.set("profile.accounts", [...list, { platform: "youtube", name: "", niche: "", goal: "" }])}>
            Add account
          </Button>
        </div>
        <SaveRow dirty={d.dirty} saving={d.saving} onSave={d.save} msg={d.msg} />
      </div>
    </Card>
  );
}

function AppSection({ status, reload }: { status: Status; reload: () => void }) {
  const [msg, setMsg] = useState<Msg>(null);
  async function call(path: string, body: unknown, ok: string) {
    try {
      await api(path, { method: "POST", json: body });
      setMsg({ tone: "good", text: ok });
      setTimeout(reload, 1500);
    } catch (e) {
      setMsg({ tone: "error", text: (e as Error).message });
    }
  }
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <div className="space-y-5">
        <Card title="Social Analyst">
          <div className="space-y-4">
            <p className="text-sm">Version {status.version}</p>
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" onClick={() => call("/system/open-folder", { which: "data" }, "Data folder opened.")}>Open data folder</Button>
              <Button variant="secondary" onClick={() => call("/system/open-folder", { which: "logs" }, "Log folder opened.")}>Open log folder</Button>
              <Button variant="secondary" onClick={() => call("/system/backup", undefined, "Backup started.")}>Back up now</Button>
            </div>
            <p className="text-xs text-[var(--text-secondary)]">A backup is also made every day at 05:00; the newest 14 are kept. "Start at login" is in the tray menu.</p>
            {msg && <Note tone={msg.tone}>{msg.text}</Note>}
          </div>
        </Card>
        <Card title="Run a job now">
          <ul className="space-y-3">
            {Object.entries(JOBS).map(([id, label]) => (
              <li key={id} className="flex items-center justify-between gap-3">
                <span className="text-sm">{label}{status.running_jobs.includes(id) && <span className="text-[var(--text-secondary)]"> · running…</span>}</span>
                <Button variant="secondary" disabled={status.running_jobs.includes(id)}
                  onClick={() => call(`/jobs/${id}`, undefined, `${label} started.`)}>Run</Button>
              </li>
            ))}
          </ul>
        </Card>
      </div>
      <Card title="Job history" action={<button className="text-xs text-[var(--text-secondary)] hover:underline" onClick={reload}>Reload</button>}>
        {!status.job_history.length ? <p className="text-sm text-[var(--text-secondary)]">None yet.</p> : (
          <ul className="space-y-2 text-sm">
            {status.job_history.map((r) => (
              <li key={r.id} className="flex justify-between gap-3">
                <span className="min-w-0">
                  <span className="font-medium">{JOBS[r.job] ?? r.job}</span>
                  <span className="block truncate text-xs text-[var(--text-secondary)]" title={r.detail ?? ""}>{r.detail ?? "running…"}</span>
                </span>
                <span className="shrink-0 text-right text-xs text-[var(--text-secondary)]">
                  {fmtDateTime(r.started_at)}
                  <span className={`block ${r.ok === 0 ? "text-[var(--critical)]" : ""}`}>
                    {r.ok === null ? "" : r.ok ? "✓ succeeded" : "✕ failed"}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

// ---- page ------------------------------------------------------------------
export default function Settings() {
  const status = useApi<Status>("/status");
  const settings = useApi<SettingsValues>("/settings");
  const secrets = useApi<SecretStatus>("/secrets");
  const [section, setSection] = useState<SectionId>(() => {
    const hash = window.location.hash.slice(1);
    return (SECTIONS.find((s) => s.id === hash)?.id ?? "ai") as SectionId;
  });
  useEffect(() => {
    window.history.replaceState(null, "", `#${section}`);
  }, [section]);

  const error = status.error ?? settings.error;
  if (error) return <ErrorNote message={error} />;
  if (!status.data || !settings.data) return <Loading />;
  const s = settings.data, st = status.data;
  const onSaved = (v: SettingsValues) => {
    settings.setData(v);
    void status.reload();
  };
  const reloadSecrets = () => void secrets.reload();

  const body: Record<SectionId, ReactNode> = {
    ai: <AiSection settings={s} secrets={secrets.data} status={st} onSaved={onSaved} reloadSecrets={reloadSecrets} />,
    accounts: <AccountsSection />,
    telegram: <TelegramSection secrets={secrets.data} reloadSecrets={reloadSecrets} />,
    schedule: <ScheduleSection settings={s} status={st} onSaved={onSaved} />,
    goals: <GoalsSection settings={s} onSaved={onSaved} />,
    profile: <ProfileSection settings={s} onSaved={onSaved} />,
    app: <AppSection status={st} reload={() => void status.reload()} />,
  };

  return (
    <>
      <PageHeader title="Settings" subtitle={st.paused ? "⏸ The schedule is paused." : `Time zone: ${st.timezone}`} />
      <nav className="mb-5 flex gap-1 overflow-x-auto border-b border-black/5 dark:border-white/10" aria-label="Settings sections">
        {SECTIONS.map((x) => (
          <button key={x.id} onClick={() => setSection(x.id)} aria-current={section === x.id ? "page" : undefined}
            className={`-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm transition ${
              section === x.id ? "border-[var(--series-1)] font-medium" : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}>
            {x.label}
          </button>
        ))}
      </nav>
      {/* key: a section's draft starts from the saved values each time it opens */}
      <div key={section}>{body[section]}</div>
    </>
  );
}
