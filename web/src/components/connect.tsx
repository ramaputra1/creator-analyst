// Connection widgets shared by the Settings page and the Welcome wizard.
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import {
  api, deleteSecret, fmtDateTime, putSecret, saveSettings,
  type AiProviderName, type AiProviders, type Connection, type Connections, type SecretStatus,
} from "../api";
import { Badge, Button, Field, Note, TextInput, useApi } from "./ui";

// Status is shown with an icon and text, never color alone (BLUEPRINT section 12).
const STATUS: Record<string, { icon: string; text: string; tone: string }> = {
  connected: { icon: "✓", text: "Connected", tone: "executed" },
  needs_login: { icon: "!", text: "Login needed", tone: "failed" },
  error: { icon: "!", text: "Error", tone: "failed" },
  not_connected: { icon: "–", text: "Not connected", tone: "rejected" },
};

export function StatusBadge({ status }: { status: string }) {
  const s = STATUS[status] ?? STATUS.not_connected;
  return <Badge tone={s.tone}><span aria-hidden="true" className="mr-1">{s.icon}</span>{s.text}</Badge>;
}

export function useConnections() {
  const [data, setData] = useState<Connections | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reload = async () => {
    try {
      const c = await api<Connections>("/connections");
      setData(c);
      setError(null);
      return c;
    } catch (e) {
      setError((e as Error).message);
      return null;
    }
  };
  useEffect(() => {
    void reload();
  }, []);
  return { data, error, reload };
}

/** Poll every 2 seconds until done(c) is true or 5 minutes pass. */
function usePoll() {
  const timer = useRef<number | null>(null);
  useEffect(() => () => { if (timer.current) window.clearInterval(timer.current); }, []);
  return (check: () => Promise<boolean>) => {
    if (timer.current) window.clearInterval(timer.current);
    const started = Date.now();
    timer.current = window.setInterval(async () => {
      if ((await check()) || Date.now() - started > 5 * 60_000) {
        window.clearInterval(timer.current!);
        timer.current = null;
      }
    }, 2000);
  };
}

function Problem({ account }: { account: Connection }) {
  if (account.status !== "needs_login" && account.status !== "error") return null;
  return <Note tone="error">{account.last_error ?? "Connection problem."}</Note>;
}

// ---- secret field (password input + Save / Remove) ----
export function SecretField({ name, label, hint, status, onSaved }: {
  name: string;
  label: string;
  hint?: string;
  status: SecretStatus | null;
  onSaved?: () => void;
}) {
  const [value, setValue] = useState("");
  const [msg, setMsg] = useState<{ tone: "good" | "error"; text: string } | null>(null);
  const current = status?.[name];
  async function save() {
    try {
      await putSecret(name, value);
      setValue("");
      setMsg({ tone: "good", text: "Saved in the system keychain." });
      onSaved?.();
    } catch (e) {
      setMsg({ tone: "error", text: (e as Error).message });
    }
  }
  async function remove() {
    await deleteSecret(name);
    setMsg({ tone: "good", text: "Removed." });
    onSaved?.();
  }
  return (
    <div className="space-y-2">
      <Field label={label} hint={current?.set ? `Saved (${current.hint ?? "…"}). Type a new value to replace it.` : hint}>
        <div className="flex gap-2">
          <TextInput type="password" value={value} onChange={setValue} placeholder={current?.set ? "••••••••" : ""} />
          <Button onClick={save} disabled={!value.trim()}>Save</Button>
          {current?.set && <Button variant="danger" onClick={remove}>Remove</Button>}
        </div>
      </Field>
      {msg && <Note tone={msg.tone}>{msg.text}</Note>}
    </div>
  );
}

// ---- YouTube ----
export function YouTubeConnect({ conn, onChange }: { conn: Connections["youtube"]; onChange: () => Promise<Connections | null> }) {
  const [msg, setMsg] = useState<{ tone: "info" | "good" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const poll = usePoll();

  async function upload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try {
      await putSecret("google_oauth_client", await file.text());
      setMsg({ tone: "good", text: `${file.name} saved in the system keychain.` });
      await onChange();
    } catch (err) {
      setMsg({ tone: "error", text: (err as Error).message });
    }
  }

  async function connect(write: boolean) {
    setBusy(true);
    const before = conn.updated_at;
    try {
      const r = await api<{ auth_url: string; opened: boolean }>("/connections/youtube/start", { method: "POST", json: { write } });
      setMsg({ tone: "info", text: r.opened
        ? "Your browser opened Google's sign-in page. Finish there, then come back here."
        : `Open this link in your browser to sign in: ${r.auth_url}` });
      poll(async () => {
        const c = await onChange();
        const done = !!c && c.youtube.status === "connected" && c.youtube.updated_at !== before;
        if (done) {
          setMsg({ tone: "good", text: `Connected to ${c!.youtube.display_name}.` });
          setBusy(false);
        }
        return done;
      });
    } catch (err) {
      setMsg({ tone: "error", text: (err as Error).message });
      setBusy(false);
    }
  }

  async function test() {
    try {
      const r = await api<{ message: string }>("/connections/youtube/test", { method: "POST" });
      setMsg({ tone: "good", text: r.message });
    } catch (err) {
      setMsg({ tone: "error", text: (err as Error).message });
    }
    await onChange();
  }

  async function disconnect() {
    await deleteSecret("youtube_refresh_token");
    setMsg({ tone: "good", text: "YouTube disconnected." });
    await onChange();
  }

  const connected = conn.status !== "not_connected";
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm">
          {conn.display_name ? <span className="font-medium">{conn.display_name}</span> : <span className="text-[var(--text-secondary)]">No channel yet</span>}
          {connected && (
            <span className="block text-xs text-[var(--text-secondary)]">
              {conn.can_write ? "Read and change titles, descriptions, tags" : "Read only"}
              {conn.last_ok_at && ` · last OK ${fmtDateTime(conn.last_ok_at)}`}
            </span>
          )}
        </div>
        <StatusBadge status={conn.status} />
      </div>
      <Problem account={conn} />
      <Field label="1. Google OAuth client (JSON)" hint={conn.client_json_set ? "Saved. Upload again to replace it." : "Desktop-type client from Google Cloud. See docs/SETUP-API.md."}>
        <input type="file" accept="application/json,.json" onChange={upload} className="text-sm" />
      </Field>
      <div>
        <p className="text-sm font-medium">2. Sign in with the Google account that owns the channel</p>
        <div className="mt-2 flex flex-wrap gap-2">
          <Button onClick={() => connect(false)} disabled={!conn.client_json_set || busy}>{connected ? "Connect again" : "Connect YouTube"}</Button>
          <Button variant="secondary" onClick={() => connect(true)} disabled={!conn.client_json_set || busy}>Allow changing titles, descriptions, tags</Button>
          {connected && <Button variant="secondary" onClick={test}>Test</Button>}
          {connected && <Button variant="danger" onClick={disconnect}>Disconnect</Button>}
        </div>
        <p className="mt-1 text-xs text-[var(--text-secondary)]">Changes are only made after you approve each proposal.</p>
      </div>
      {msg && <Note tone={msg.tone}>{msg.text}</Note>}
    </div>
  );
}

// ---- Telegram ----
export function TelegramConnect({ conn, secrets, onChange }: {
  conn: Connections["telegram"];
  secrets: SecretStatus | null;
  onChange: () => Promise<Connections | null>;
}) {
  const [code, setCode] = useState<{ code: string; until: number } | null>(null);
  const [now, setNow] = useState(Date.now());
  const [msg, setMsg] = useState<{ tone: "good" | "error"; text: string } | null>(null);
  const poll = usePoll();

  useEffect(() => {
    if (!code) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [code]);

  async function pair() {
    try {
      const before = conn.account_id;
      const r = await api<{ code: string; valid_seconds: number }>("/connections/telegram/pair", { method: "POST" });
      setCode({ code: r.code, until: Date.now() + r.valid_seconds * 1000 });
      setMsg(null);
      poll(async () => {
        const c = await onChange();
        const done = !!c && c.telegram.paired && c.telegram.account_id !== before;
        if (done) {
          setCode(null);
          setMsg({ tone: "good", text: "Paired. Reports and alerts now go to that chat." });
        }
        return done;
      });
    } catch (e) {
      setMsg({ tone: "error", text: (e as Error).message });
    }
  }

  const left = code ? Math.max(0, Math.round((code.until - now) / 1000)) : 0;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm">
          {conn.display_name ? <span className="font-medium">{conn.display_name}</span> : <span className="text-[var(--text-secondary)]">No bot yet</span>}
          <span className="block text-xs text-[var(--text-secondary)]">{conn.paired ? "Paired with your chat" : "Not paired yet"}</span>
        </div>
        <StatusBadge status={conn.status} />
      </div>
      <Problem account={conn} />
      <SecretField name="telegram_bot_token" label="1. Bot token" hint="From @BotFather: send /newbot and copy the token." status={secrets} onSaved={() => void onChange()} />
      <div>
        <p className="text-sm font-medium">2. Pair your chat</p>
        <div className="mt-2 flex items-center gap-3">
          <Button variant="secondary" onClick={pair} disabled={!conn.token_set}>{conn.paired ? "Pair again" : "Show pairing code"}</Button>
          {code && left > 0 && (
            <span className="text-sm">Send <span className="font-mono text-lg font-semibold tracking-widest">{code.code}</span> to your bot ({Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")} left)</span>
          )}
          {code && left === 0 && <span className="text-sm text-[var(--text-secondary)]">Code expired. Show a new one.</span>}
        </div>
      </div>
      {msg && <Note tone={msg.tone}>{msg.text}</Note>}
    </div>
  );
}

// ---- AI (Welcome wizard; the full form is Settings > AI) ----
export function AiQuickSetup({ secrets, onSaved }: { secrets: SecretStatus | null; onSaved: () => void }) {
  const providers = useApi<AiProviders>("/ai/providers");
  const [error, setError] = useState<string | null>(null);
  const data = providers.data;
  const active = data?.providers.find((p) => p.name === data.active);

  async function choose(name: AiProviderName) {
    const p = data?.providers.find((x) => x.name === name);
    const [report, chat] = p?.default_models ?? ["", ""];
    try {
      await saveSettings({ "ai.provider": name, ...(report ? { "ai.model_report": report, "ai.model_chat": chat } : {}) });
      setError(null);
      await providers.reload();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  if (!data) return null;
  return (
    <div className="space-y-4">
      <div role="radiogroup" aria-label="AI provider" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {data.providers.map((p) => (
          <button key={p.name} role="radio" aria-checked={data.active === p.name} onClick={() => choose(p.name)}
            className={`rounded-lg border px-3 py-2 text-sm transition ${data.active === p.name
              ? "border-[var(--series-1)] bg-[var(--series-1)]/5 font-medium" : "border-black/10 hover:bg-black/5 dark:border-white/15 dark:hover:bg-white/5"}`}>
            {p.label}
          </button>
        ))}
      </div>
      {error && <Note tone="error">{error}</Note>}
      {active?.secret
        ? <SecretField key={active.secret} name={active.secret} label={`${active.label} API key`} status={secrets}
            onSaved={() => { onSaved(); void providers.reload(); }} hint="Set a small monthly spend limit on the provider's site too." />
        : <Note>Ollama runs on this computer and needs no key. Pick its model later in Settings &gt; AI.</Note>}
    </div>
  );
}
