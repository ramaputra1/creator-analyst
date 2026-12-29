// Settings page: BLUEPRINT section 12.1.
import { useEffect, useState, type ReactNode } from "react";
import {
  api, fmtCost, fmtDateTime, fmtUsd, PLATFORM_LABEL, saveSettings,
  type AccountProfile, type AiModel, type AiProviderName, type AiProviders, type AiUsage, type ClaudeCodeLink,
  type SecretStatus, type SettingsValues, type Status,
} from "../api";
import {
  CloudConnect, FacebookConnect, InstagramConnect, SecretField, TelegramConnect, TikTokConnect, TikTokCsvImport, useConnections,
  YouTubeConnect,
} from "../components/connect";
import { Button, Card, ErrorNote, Field, Loading, Note, PageHeader, Select, TextInput, Toggle, useApi } from "../components/ui";
import { PlatformIcon } from "../components/icons";

const SECTIONS = [
  { id: "ai", label: "AI" },
  { id: "accounts", label: "Accounts" },
  { id: "telegram", label: "Telegram" },
  { id: "schedule", label: "Schedule" },
  { id: "goals", label: "Goals" },
  { id: "profile", label: "Profile" },
  { id: "cloud", label: "Cloud history" },
  { id: "app", label: "App" },
] as const;
type SectionId = (typeof SECTIONS)[number]["id"];

const JOBS: Record<string, string> = {
  collect: "Collect data",
  alerts: "Check alerts",
  report: "Weekly report + proposals",
  backup: "Back up the database",
  refresh_tokens: "Refresh Instagram and TikTok logins",
  outcomes: "Check the effect of applied changes",
};

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].map((d) => ({
  value: d,
  label: { mon: "Monday", tue: "Tuesday", wed: "Wednesday", thu: "Thursday", fri: "Friday", sat: "Saturday", sun: "Sunday" }[d]!,
}));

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
const PROVIDER_HINT: Record<AiProviderName, string> = {
  anthropic: "Claude API key from platform.claude.com > API keys. Leave it empty if you signed in with `ant auth login`.",
  claude_code: "Uses your Claude Pro or Max plan through Claude Code on this computer. No API key: it shares your plan's usage limits with your other Claude use.",
  openai: "OpenAI API key from the OpenAI platform dashboard.",
  gemini: "Gemini API key from Google AI Studio. Read the free tier's data-use terms before using it.",
  ollama: "Free and local: install Ollama from ollama.com, then run `ollama pull <model>`. Needs 16 GB of RAM or more.",
};
const PURPOSE: Record<string, string> = { report: "Reports", proposals: "Proposals", chat: "Ask AI", comment: "Comments", test: "Tests" };

function ModelField({ label, value, onChange, models, plan }: {
  label: string; value: string; onChange: (v: string) => void; models: AiModel[]; plan: boolean;
}) {
  const known = models.find((m) => m.id === value);
  const hint = !value ? "Choose or type a model name."
    : plan ? "default, opus, sonnet, or haiku. No API cost: it uses your Claude plan."
    : known?.price ? `US$${known.price.input} input / US$${known.price.output} output per 1M tokens.`
    : "Price not set: its cost is recorded as US$0.";
  return (
    <Field label={label} hint={hint}>
      <TextInput value={value} list="ai-models" onChange={onChange} />
    </Field>
  );
}

function AiSection({ settings, secrets, onSaved, reloadSecrets }: {
  settings: SettingsValues; secrets: SecretStatus | null;
  onSaved: (s: SettingsValues) => void; reloadSecrets: () => void;
}) {
  const d = useDraft(settings, ["ai.provider", "ai.model_report", "ai.model_chat", "ai.effort", "ai.monthly_budget_usd", "ai.chat_refresh_minutes", "ai.ollama_url"], onSaved);
  const providers = useApi<AiProviders>("/ai/providers");
  const usage = useApi<AiUsage>("/ai/usage");
  const provider = d.draft["ai.provider"] as AiProviderName;
  const models = useApi<AiModel[]>(`/ai/models?provider=${provider}`);
  const [test, setTest] = useState<{ tone: "good" | "error" | "info"; text: string } | null>(null);
  const info = providers.data?.providers.find((p) => p.name === provider);
  const plan = providers.data?.providers.find((p) => p.name === "claude_code");

  function choose(name: AiProviderName) {
    const p = providers.data?.providers.find((x) => x.name === name);
    d.set("ai.provider", name);
    const [report, chat] = p?.default_models ?? ["", ""];
    if (report) d.set("ai.model_report", report);
    if (chat) d.set("ai.model_chat", chat);
    setTest(null);
  }
  useEffect(() => {
    // Ollama has no fixed model names: suggest the first installed one.
    const ids = (models.data ?? []).map((m) => m.id);
    if (provider !== "ollama" || !ids.length) return;
    if (!ids.includes(d.draft["ai.model_report"])) d.set("ai.model_report", ids[0]);
    if (!ids.includes(d.draft["ai.model_chat"])) d.set("ai.model_chat", ids[0]);
  }, [provider, models.data]);

  async function runTest() {
    setTest({ tone: "info", text: "Testing…" });
    try {
      const r = await api<{ message: string }>("/ai/test", { method: "POST" });
      setTest({ tone: "good", text: r.message });
      void usage.reload();
    } catch (e) {
      setTest({ tone: "error", text: (e as Error).message });
    }
  }
  const refresh = () => {
    reloadSecrets();
    void providers.reload();
    void models.reload();
  };
  const u = usage.data;

  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <div className="space-y-5">
        <Card title="AI provider">
          <div className="space-y-4">
            <div role="radiogroup" aria-label="AI provider" className="grid grid-cols-2 gap-2">
              {(providers.data?.providers ?? []).map((p) => (
                <button key={p.name} role="radio" aria-checked={provider === p.name} onClick={() => choose(p.name)}
                  className={`rounded-lg border px-3 py-2 text-left text-sm transition ${provider === p.name
                    ? "border-[var(--series-1)] bg-[var(--series-1)]/5 font-medium" : "border-black/10 hover:bg-black/5 dark:border-white/15 dark:hover:bg-white/5"}`}>
                  {p.label}
                  <span className="block text-xs font-normal text-[var(--text-secondary)]">
                    {p.name === "ollama" ? "No key needed"
                      : p.name === "claude_code" ? (p.configured ? "✓ Claude Code found" : "– Claude Code not found")
                      : p.configured ? "✓ Key saved" : "– No key yet"}
                  </span>
                </button>
              ))}
            </div>
            <p className="text-xs text-[var(--text-secondary)]">{PROVIDER_HINT[provider]}</p>
            {info?.secret && <SecretField key={info.secret} name={info.secret} label={`${info.label} API key`} status={secrets} onSaved={refresh} />}
            {provider === "anthropic" && info && !info.configured && plan?.configured && (
              <div className="flex flex-wrap items-center gap-3">
                <Button variant="secondary" onClick={() => choose("claude_code")}>Use my Claude plan instead</Button>
                <span className="text-xs text-[var(--text-secondary)]">No API key needed. Save afterwards.</span>
              </div>
            )}
            {provider === "claude_code" && info && !info.configured && (
              <Note>Claude Code is not installed on this computer. Install it from claude.com/product/claude-code, run <code>claude</code> once in a terminal to sign in, then press Test.</Note>
            )}
            {provider === "ollama" && (
              <Field label="Ollama address" hint="Only this computer is supported for now.">
                <TextInput value={d.draft["ai.ollama_url"]} onChange={(v) => d.set("ai.ollama_url", v)} />
              </Field>
            )}
          </div>
        </Card>
        <Card title="Models and budget">
          <div className="space-y-4">
            <datalist id="ai-models">{(models.data ?? []).map((m) => <option key={m.id} value={m.id} />)}</datalist>
            <ModelField label="Model for reports and proposals" value={d.draft["ai.model_report"]} models={models.data ?? []}
              onChange={(v) => d.set("ai.model_report", v)} plan={provider === "claude_code"} />
            <ModelField label="Model for Ask AI" value={d.draft["ai.model_chat"]} models={models.data ?? []}
              onChange={(v) => d.set("ai.model_chat", v)} plan={provider === "claude_code"} />
            <Field label="Effort" hint="Higher effort writes better reports and costs more. Ollama ignores it.">
              <Select value={d.draft["ai.effort"]} onChange={(v) => d.set("ai.effort", v)} options={EFFORTS} />
            </Field>
            <Field label="Monthly budget (USD)" hint="AI calls stop when the next call would go over it. You get one Telegram message per month.">
              <TextInput type="number" min={0} step="any" value={d.draft["ai.monthly_budget_usd"]}
                onChange={(v) => d.set("ai.monthly_budget_usd", num(v))} />
            </Field>
            <Field label="Fresh data for Ask AI (minutes)" hint="Before answering, the app collects new data when the last collection is older than this, so new uploads and live view counts are included. 0 = never.">
              <TextInput type="number" min={0} step={1} value={d.draft["ai.chat_refresh_minutes"]}
                onChange={(v) => d.set("ai.chat_refresh_minutes", Math.round(num(v)))} />
            </Field>
            <SaveRow dirty={d.dirty} saving={d.saving} onSave={async () => { await d.save(); refresh(); }} msg={d.msg} />
            <div className="flex flex-wrap items-center gap-3 border-t border-black/5 pt-4 dark:border-white/10">
              <Button variant="secondary" onClick={runTest} disabled={d.dirty}>Test {registryLabel(providers.data, settings["ai.provider"])}</Button>
              <span className="text-xs text-[var(--text-secondary)]">{d.dirty ? "Save first, then test." : "Sends one tiny request."}</span>
            </div>
            {test && <Note tone={test.tone}>{test.text}</Note>}
          </div>
        </Card>
        <ClaudeCodeCard />
      </div>
      <Card title="Cost this month" action={<button className="text-xs text-[var(--text-secondary)] hover:underline" onClick={() => void usage.reload()}>Reload</button>}>
        {!u ? <Loading /> : (
          <div className="space-y-4">
            <BudgetBar spent={u.total_usd} budget={u.budget_usd} />
            {!u.items.length ? <p className="text-sm text-[var(--text-secondary)]">No AI calls yet this month.</p> : (
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-[var(--text-secondary)]">
                  <tr><th className="py-1 font-medium">Used for</th><th className="font-medium">Model</th><th className="text-right font-medium">Calls</th><th className="text-right font-medium">Cost</th></tr>
                </thead>
                <tbody className="tabular-nums">
                  {u.items.map((i) => (
                    <tr key={`${i.provider}-${i.model}-${i.purpose}`} className="border-t border-black/5 dark:border-white/5">
                      <td className="py-1.5">{PURPOSE[i.purpose] ?? i.purpose}</td>
                      <td className="max-w-[10rem] truncate" title={i.model}>{i.model}</td>
                      <td className="text-right">{i.calls}</td>
                      <td className="text-right">{fmtCost(i.cost_usd)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}
      </Card>
    </div>
  );
}

// Claude Code in a terminal reads this app through MCP (BLUEPRINT section 26.4).
function ClaudeCodeCard() {
  const link = useApi<ClaudeCodeLink>("/ai/claude-code");
  const [msg, setMsg] = useState<{ tone: "good" | "error" | "info"; text: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const l = link.data;

  async function connect() {
    setMsg({ tone: "info", text: "Connecting…" });
    try {
      const r = await api<{ message: string }>("/ai/claude-code/connect", { method: "POST" });
      setMsg({ tone: "good", text: r.message });
    } catch (e) {
      setMsg({ tone: "error", text: (e as Error).message });
    }
  }
  async function copy() {
    if (!l) return;
    try {
      await navigator.clipboard.writeText(l.command);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setMsg({ tone: "error", text: "Copying is not allowed here. Select the command and copy it by hand." });
    }
  }
  return (
    <Card title="Use with Claude Code">
      {!l ? <Loading /> : (
        <div className="space-y-3 text-sm">
          <p className="text-[var(--text-secondary)]">
            Ask Claude Code in a terminal about your channels, with your Claude plan. It reads this app's numbers and
            reports, and can suggest changes. A suggestion waits in Proposals until you approve it here.
          </p>
          {!l.found && (
            <Note>Claude Code is not installed on this computer. Install it from claude.com/product/claude-code and run <code>claude</code> once in a terminal to sign in.</Note>
          )}
          <div className="flex flex-wrap items-center gap-3">
            <Button onClick={connect} disabled={!l.found}>Connect Claude Code</Button>
            <span className="text-xs text-[var(--text-secondary)]">Then run <code>claude</code> in a terminal and ask: "How did my channel do this week?"</span>
          </div>
          {msg && <Note tone={msg.tone}>{msg.text}</Note>}
          <div>
            <div className="mb-1 flex items-center justify-between text-xs text-[var(--text-secondary)]">
              <span>Or run this once in a terminal:</span>
              <button className="hover:underline" onClick={copy}>{copied ? "Copied" : "Copy"}</button>
            </div>
            <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded-lg bg-black/5 p-3 font-mono text-xs dark:bg-white/5">{l.command}</pre>
          </div>
        </div>
      )}
    </Card>
  );
}

function BudgetBar({ spent, budget }: { spent: number; budget: number }) {
  const pct = budget > 0 ? Math.min(100, (spent / budget) * 100) : 100;
  const over = spent >= budget;
  return (
    <div>
      <div className="flex items-baseline justify-between text-sm">
        <span className="text-2xl font-semibold tabular-nums">{fmtUsd(spent)}</span>
        <span className="text-[var(--text-secondary)]">of {fmtUsd(budget)} budget</span>
      </div>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-[var(--grid)]" role="progressbar" aria-label="AI budget used"
        aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
        <div className={`h-full rounded-full ${over ? "bg-[var(--critical)]" : "bg-[var(--series-1)]"}`} style={{ width: `${pct}%` }} />
      </div>
      {over && <p className="mt-1 text-xs text-[var(--critical)]">✕ Budget used up: AI calls are stopped until next month.</p>}
    </div>
  );
}

const registryLabel = (p: AiProviders | null, name: string) => p?.providers.find((x) => x.name === name)?.label ?? "AI";

function AccountsSection({ secrets, reloadSecrets }: { secrets: SecretStatus | null; reloadSecrets: () => void }) {
  const { data, error, reload } = useConnections();
  if (error) return <ErrorNote message={error} />;
  if (!data) return <Loading />;
  const onChange = async () => {
    reloadSecrets();
    return reload();
  };
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card title="YouTube" icon={<PlatformIcon platform="youtube" />}><YouTubeConnect conn={data.youtube} onChange={reload} /></Card>
      <Card title="Instagram" icon={<PlatformIcon platform="instagram" />}><InstagramConnect conn={data.instagram} secrets={secrets} onChange={onChange} /></Card>
      <Card title="Facebook Page" icon={<PlatformIcon platform="facebook" />}><FacebookConnect conn={data.facebook} secrets={secrets} onChange={onChange} /></Card>
      <Card title="TikTok" icon={<PlatformIcon platform="tiktok" />}><TikTokConnect conn={data.tiktok} secrets={secrets} onChange={onChange} /></Card>
      <Card title="TikTok CSV import" icon={<PlatformIcon platform="tiktok" />} className="lg:col-span-2"><TikTokCsvImport /></Card>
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
      <Card title="Telegram bot" icon={<PlatformIcon platform="telegram" />}><TelegramConnect conn={data.telegram} secrets={secrets} onChange={onChange} /></Card>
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
    ai: <AiSection settings={s} secrets={secrets.data} onSaved={onSaved} reloadSecrets={reloadSecrets} />,
    accounts: <AccountsSection secrets={secrets.data} reloadSecrets={reloadSecrets} />,
    telegram: <TelegramSection secrets={secrets.data} reloadSecrets={reloadSecrets} />,
    schedule: <ScheduleSection settings={s} status={st} onSaved={onSaved} />,
    goals: <GoalsSection settings={s} onSaved={onSaved} />,
    profile: <ProfileSection settings={s} onSaved={onSaved} />,
    cloud: <div className="max-w-2xl"><Card title="Cloud history (Google Drive)"><CloudConnect /></Card></div>,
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
