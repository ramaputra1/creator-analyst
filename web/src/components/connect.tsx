// Connection widgets shared by the Settings page and the Welcome wizard.
import { useEffect, useRef, useState, type ChangeEvent } from "react";
import {
  api, deleteSecret, fmtDateTime, putSecret, saveSettings,
  fmtDate, fmtInt, type AiProviderName, type AiProviders, type CloudStatus, type Connection, type Connections, type CsvPreview,
  type SecretStatus,
} from "../api";
import { Badge, Button, Field, Guide, Note, Select, TextInput, useApi } from "./ui";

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
              {conn.can_write ? "Read and apply approved changes" : "Read only"}
              {conn.last_ok_at && ` · last OK ${fmtDateTime(conn.last_ok_at)}`}
            </span>
          )}
        </div>
        <StatusBadge status={conn.status} />
      </div>
      <Problem account={conn} />
      {!connected && (
        <p className="text-sm text-[var(--text-secondary)]">
          YouTube only shares a channel's private numbers (watch time, retention, traffic sources) after its owner signs
          in with Google. Google requires each app to bring its own sign-in key, a small file you create once for free
          in Google Cloud (about 10 minutes). Then you sign in, and the app reads your channel from then on.
        </p>
      )}
      <Field label="1. Google sign-in file (client_secret.json)" hint={conn.client_json_set ? "Saved. Upload again to replace it." : "Not uploaded yet."}>
        <input type="file" accept="application/json,.json" onChange={upload} className="text-sm" />
      </Field>
      {!conn.client_json_set && (
        <Guide title="How do I get this file?">
          <ol className="list-decimal space-y-1.5 pl-5">
            <li>Open <b>console.cloud.google.com</b> and sign in. Create a new project, for example <code>social-analyst</code>.</li>
            <li><b>APIs &amp; Services &gt; Library</b>: enable <b>YouTube Data API v3</b>, <b>YouTube Analytics API</b>, and <b>YouTube Reporting API</b>.</li>
            <li><b>Google Auth Platform</b> (OAuth consent screen): choose <b>External</b>, enter an app name and your email. Under Audience, set the status to <b>In production</b> (in Testing the sign-in expires every 7 days).</li>
            <li><b>Clients &gt; Create client</b>: type <b>Desktop app</b>. Download the JSON file.</li>
            <li>Upload that file above, then delete it from Downloads: the app keeps it in the keychain.</li>
          </ol>
          <p>When you sign in, Google says "Google hasn't verified this app". That is expected for an app you made yourself: click <b>Advanced</b>, then <b>Go to social-analyst</b>.</p>
        </Guide>
      )}
      <div>
        <p className="text-sm font-medium">2. Sign in with the Google account that owns the channel</p>
        {!conn.client_json_set && <p className="mt-1 text-xs text-[var(--text-secondary)]">Upload the file in step 1 first; the buttons turn on after that.</p>}
        <div className="mt-2 flex flex-wrap gap-2">
          <Button onClick={() => connect(false)} disabled={!conn.client_json_set || busy}>{connected ? "Connect again" : "Connect YouTube"}</Button>
          <Button variant="secondary" onClick={() => connect(true)} disabled={!conn.client_json_set || busy}>Allow applying approved changes</Button>
          {connected && <Button variant="secondary" onClick={test}>Test</Button>}
          {connected && <Button variant="danger" onClick={disconnect}>Disconnect</Button>}
        </div>
        <p className="mt-1 text-xs text-[var(--text-secondary)]">
          Connect YouTube gives read-only access. Allow applying approved changes also lets the app change a title,
          description, tags, or thumbnail, and only after you approve that proposal.
        </p>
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
      <SecretField name="telegram_bot_token" label="1. Bot token" hint="The key of your own Telegram bot." status={secrets} onSaved={() => void onChange()} />
      {!conn.token_set && (
        <Guide title="How do I make a bot?">
          <ol className="list-decimal space-y-1.5 pl-5">
            <li>In Telegram, open a chat with <b>@BotFather</b> (the official bot with a blue check mark).</li>
            <li>Send <code>/newbot</code>, then choose a name and a username ending in <code>bot</code>.</li>
            <li>BotFather replies with a token like <code>123456789:AA…</code>. Copy it into the field above.</li>
          </ol>
        </Guide>
      )}
      <div>
        <p className="text-sm font-medium">2. Pair your chat</p>
        <p className="mt-1 text-xs text-[var(--text-secondary)]">
          Anyone can find a Telegram bot and message it, so the app needs to know which chat is yours. Show a code here,
          send it to your bot, and from then on the bot only answers you and ignores everyone else.
        </p>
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

// ---- shared bits for the Meta and TikTok cards ----
type Msg = { tone: "info" | "good" | "error"; text: string } | null;

function useAction(onChange: () => Promise<Connections | null>) {
  const [msg, setMsg] = useState<Msg>(null);
  const [busy, setBusy] = useState(false);
  async function run<T>(fn: () => Promise<T>, ok: (r: T) => string) {
    setBusy(true);
    try {
      const r = await fn();
      setMsg({ tone: "good", text: ok(r) });
      await onChange();
      return r;
    } catch (e) {
      setMsg({ tone: "error", text: (e as Error).message });
      await onChange();
      return null;
    } finally {
      setBusy(false);
    }
  }
  return { msg, setMsg, busy, run };
}

function Header({ conn, empty, detail }: { conn: Connection; empty: string; detail?: string }) {
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="text-sm">
          {conn.display_name ? <span className="font-medium">{conn.display_name}</span> : <span className="text-[var(--text-secondary)]">{empty}</span>}
          {conn.status !== "not_connected" && (
            <span className="block text-xs text-[var(--text-secondary)]">
              Read only{conn.last_ok_at && ` · last OK ${fmtDateTime(conn.last_ok_at)}`}{detail ? ` · ${detail}` : ""}
            </span>
          )}
        </div>
        <StatusBadge status={conn.status} />
      </div>
      <Problem account={conn} />
    </>
  );
}

function Disconnect({ secret, onChange }: { secret: string; onChange: () => Promise<Connections | null> }) {
  return <Button variant="danger" onClick={async () => { await deleteSecret(secret); await onChange(); }}>Disconnect</Button>;
}

// ---- Instagram ----
export function InstagramConnect({ conn, secrets, onChange }: {
  conn: Connections["instagram"]; secrets: SecretStatus | null; onChange: () => Promise<Connections | null>;
}) {
  const a = useAction(onChange);
  const test = () => a.run(() => api<{ message: string }>("/connections/instagram/test", { method: "POST" }), (r) => r.message);
  return (
    <div className="space-y-3">
      <Header conn={conn} empty="No account yet"
        detail={conn.token_expires_at ? `token renews itself before ${fmtDate(conn.token_expires_at)}` : undefined} />
      <SecretField name="instagram_token" label="Access token" status={secrets} onSaved={() => void test()}
        hint="Long-lived token from the Meta app dashboard (Instagram API with Instagram login). See docs/SETUP-API.md." />
      {conn.token_set && (
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" onClick={test} disabled={a.busy}>Test</Button>
          <Disconnect secret="instagram_token" onChange={onChange} />
        </div>
      )}
      {a.msg && <Note tone={a.msg.tone}>{a.msg.text}</Note>}
    </div>
  );
}

// ---- Facebook Page ----
export function FacebookConnect({ conn, secrets, onChange }: {
  conn: Connections["facebook"]; secrets: SecretStatus | null; onChange: () => Promise<Connections | null>;
}) {
  const [appId, setAppId] = useState(conn.app_id ?? "");
  const [shortToken, setShortToken] = useState("");
  const [pages, setPages] = useState<{ id: string; name: string }[] | null>(null);
  const [page, setPage] = useState("");
  const a = useAction(onChange);

  async function exchange() {
    const r = await a.run(() => api<{ id: string; name: string }[]>("/connections/facebook/exchange",
      { method: "POST", json: { app_id: appId.trim(), short_token: shortToken.trim() } }),
      (list) => `Found ${list.length} Page(s). Choose one.`);
    if (r) {
      setPages(r);
      setPage(r[0]?.id ?? "");
      setShortToken("");
    }
  }
  async function choose() {
    await a.run(() => api<{ message: string }>("/connections/facebook/page", { method: "POST", json: { page_id: page } }), (r) => r.message);
    setPages(null);
  }
  return (
    <div className="space-y-3">
      <Header conn={conn} empty="No Page yet" detail={conn.page_id ? "Page token has no expiry date" : undefined} />
      <Field label="1. App ID"><TextInput value={appId} onChange={setAppId} placeholder="From the Meta app: App settings > Basic" /></Field>
      <SecretField name="meta_app_secret" label="2. App Secret" status={secrets} onSaved={() => void onChange()} />
      <Field label="3. Short-lived user token" hint="Graph API Explorer, with pages_show_list, pages_read_engagement, read_insights.">
        <div className="flex gap-2">
          <TextInput type="password" value={shortToken} onChange={setShortToken} />
          <Button onClick={exchange} disabled={a.busy || !appId.trim() || shortToken.trim().length < 20}>Exchange for Page token</Button>
        </div>
      </Field>
      {pages && pages.length > 0 && (
        <Field label="4. Choose your Page">
          <div className="flex gap-2">
            <Select value={page} onChange={setPage} options={pages.map((p) => ({ value: p.id, label: p.name }))} />
            <Button onClick={choose} disabled={a.busy || !page}>Connect</Button>
          </div>
        </Field>
      )}
      {conn.status !== "not_connected" && (
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" disabled={a.busy}
            onClick={() => a.run(() => api<{ message: string }>("/connections/facebook/test", { method: "POST" }), (r) => r.message)}>Test</Button>
          <Disconnect secret="facebook_page_token" onChange={onChange} />
        </div>
      )}
      {a.msg && <Note tone={a.msg.tone}>{a.msg.text}</Note>}
    </div>
  );
}

// ---- TikTok ----
export function TikTokConnect({ conn, secrets, onChange }: {
  conn: Connections["tiktok"]; secrets: SecretStatus | null; onChange: () => Promise<Connections | null>;
}) {
  const [key, setKey] = useState(conn.client_key ?? "");
  const a = useAction(onChange);
  const poll = usePoll();

  async function connect() {
    const before = conn.updated_at;
    const r = await a.run(() => api<{ auth_url: string; opened: boolean }>("/connections/tiktok/start", { method: "POST" }),
      (x) => (x.opened ? "Your browser opened TikTok's sign-in page. Finish there, then come back here."
        : `Open this link in your browser to sign in: ${x.auth_url}`));
    if (!r) return;
    poll(async () => {
      const c = await onChange();
      const done = !!c && c.tiktok.status === "connected" && c.tiktok.updated_at !== before;
      if (done) a.setMsg({ tone: "good", text: `Connected to ${c!.tiktok.display_name}.` });
      return done;
    });
  }
  return (
    <div className="space-y-3">
      <Header conn={conn} empty="No account yet" detail="the login renews itself daily" />
      <Field label="1. Client key" hint="From your TikTok for Developers app (sandbox). Redirect URI: http://127.0.0.1:*/oauth/tiktok/callback">
        <div className="flex gap-2">
          <TextInput value={key} onChange={setKey} />
          <Button variant="secondary" disabled={!key.trim() || key.trim() === conn.client_key}
            onClick={() => a.run(() => api("/connections/tiktok/client-key", { method: "PUT", json: { client_key: key.trim() } }), () => "Client key saved.")}>
            Save
          </Button>
        </div>
      </Field>
      <SecretField name="tiktok_client_secret" label="2. Client secret" status={secrets} onSaved={() => void onChange()} />
      <div className="flex flex-wrap gap-2">
        <Button onClick={connect} disabled={a.busy || !conn.client_key || !conn.client_secret_set}>
          {conn.status === "not_connected" ? "Connect TikTok" : "Connect again"}
        </Button>
        {conn.status !== "not_connected" && (
          <>
            <Button variant="secondary" disabled={a.busy}
              onClick={() => a.run(() => api<{ message: string }>("/connections/tiktok/test", { method: "POST" }), (r) => r.message)}>Test</Button>
            <Disconnect secret="tiktok_refresh_token" onChange={onChange} />
          </>
        )}
      </div>
      {a.msg && <Note tone={a.msg.tone}>{a.msg.text}</Note>}
    </div>
  );
}

// ---- TikTok CSV import ----
const FIELD_LABEL: Record<string, string> = {
  post_id: "Video ID", url: "Video link", title: "Title", published_at: "Posted at", views: "Views (required)",
  likes: "Likes", comments: "Comments", shares: "Shares", saves: "Saves", date: "Data date (empty = today)",
};

export function TikTokCsvImport() {
  const [preview, setPreview] = useState<CsvPreview | null>(null);
  const [mapping, setMapping] = useState<Record<string, string | null>>({});
  const [msg, setMsg] = useState<Msg>(null);

  async function choose(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try {
      const p = await api<CsvPreview>("/imports/tiktok-csv", { method: "POST", json: { filename: file.name, content: await file.text() } });
      setPreview(p);
      setMapping(p.mapping);
      setMsg(null);
    } catch (err) {
      setMsg({ tone: "error", text: (err as Error).message });
    }
  }
  async function save() {
    try {
      const r = await api<{ saved: number; skipped: number }>(`/imports/${preview!.id}/commit`, { method: "POST", json: { mapping } });
      setMsg({ tone: "good", text: `Saved ${r.saved} video(s)${r.skipped ? `, skipped ${r.skipped} row(s) without a video id or views` : ""}.` });
      setPreview(null);
    } catch (err) {
      setMsg({ tone: "error", text: (err as Error).message });
    }
  }
  async function cancel() {
    await api(`/imports/${preview!.id}/cancel`, { method: "POST" });
    setPreview(null);
  }
  const options = [{ value: "", label: "– not in file –" }, ...(preview?.headers ?? []).map((h) => ({ value: h, label: h }))];
  return (
    <div className="space-y-3">
      <Field label="TikTok Studio file (.csv)" hint="TikTok Studio > Analytics > download. Excel files: save as CSV first.">
        <input type="file" accept=".csv,text/csv" onChange={choose} className="text-sm" />
      </Field>
      {preview && (
        <>
          <p className="text-sm">{preview.filename}: {fmtInt(preview.total)} row(s). Check which column holds each number.</p>
          <div className="grid gap-2 sm:grid-cols-2">
            {preview.fields.map((f) => (
              <Field key={f} label={FIELD_LABEL[f] ?? f}>
                <Select value={mapping[f] ?? ""} options={options} onChange={(v) => setMapping({ ...mapping, [f]: v || null })} />
              </Field>
            ))}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="text-left text-[var(--text-secondary)]"><tr><th className="py-1">Video</th><th>Title</th><th className="text-right">Views</th><th className="text-right">Likes</th><th /></tr></thead>
              <tbody className="tabular-nums">
                {preview.sample.map((r, i) => (
                  <tr key={i} className="border-t border-black/5 dark:border-white/5">
                    <td className="py-1">{r.post_id || "–"}</td><td className="max-w-[12rem] truncate">{r.title ?? "–"}</td>
                    <td className="text-right">{fmtInt(r.views)}</td><td className="text-right">{fmtInt(r.likes)}</td>
                    <td className="pl-2 text-[var(--critical)]">{r.error ? `✕ ${r.error}` : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-[var(--text-secondary)]">The preview above uses the guessed columns; Save uses your choices.</p>
          <div className="flex gap-2">
            <Button onClick={save} disabled={!mapping.views || !(mapping.post_id || mapping.url)}>Save import</Button>
            <Button variant="secondary" onClick={cancel}>Cancel</Button>
          </div>
        </>
      )}
      {msg && <Note tone={msg.tone}>{msg.text}</Note>}
    </div>
  );
}

// ---- cloud history in the user's own Google Drive (BLUEPRINT section 24) ----
const CLOUD_STATUS: Record<CloudStatus["status"], { icon: string; text: string; tone: string }> = {
  on: { icon: "✓", text: "On", tone: "executed" },
  off: { icon: "–", text: "Off", tone: "rejected" },
  needs_login: { icon: "!", text: "Sign-in needed", tone: "failed" },
  full: { icon: "!", text: "Paused: Drive full", tone: "failed" },
  error: { icon: "!", text: "Problem", tone: "failed" },
};

function fmtBytes(n: number | null) {
  if (n === null) return "–";
  if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

/** The notice shown before anything goes to Google Drive (BLUEPRINT 24.2). Keep it in step with the BLUEPRINT. */
export function CloudNotice({ onYes, onNo, busy }: { onYes: () => void; onNo: () => void; busy: boolean }) {
  return (
    <div className="space-y-3 rounded-lg border border-[var(--series-1)]/30 bg-[var(--series-1)]/5 p-4 text-sm">
      <p className="font-semibold">Save your history to your Google Drive?</p>
      <ul className="list-disc space-y-1 pl-5">
        <li><span className="font-medium">What:</span> weekly reports, proposals and your decisions, the log of changes, outcomes,
          Ask conversations, and your numbers for the dashboard (account totals, daily numbers, posts).</li>
        <li><span className="font-medium">Where:</span> a hidden folder in your own Google Drive that only Social Analyst can open.
          It counts toward your Drive storage.</li>
        <li><span className="font-medium">Size:</span> about 1–10 MB per year (free Drive storage is 15 GB).</li>
        <li><span className="font-medium">Never stored there:</span> passwords, API keys, account logins.</li>
        <li><span className="font-medium">Why:</span> see your history and approve proposals from any device on the Social Analyst web page.</li>
        <li>If your Drive is full, syncing pauses and everything stays safe on this computer.</li>
        <li>Turn it off or delete everything there any time in Settings.</li>
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button onClick={onYes} disabled={busy}>{busy ? "Opening Google…" : "Yes, use my Google Drive"}</Button>
        <Button variant="secondary" onClick={onNo} disabled={busy}>Not now</Button>
      </div>
    </div>
  );
}

export function CloudConnect({ onChange }: { onChange?: (s: CloudStatus) => void }) {
  const { data, error, setData } = useApi<CloudStatus>("/cloud");
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [msg, setMsg] = useState<{ tone: "good" | "error" | "info"; text: string } | null>(null);
  const poll = usePoll();
  useEffect(() => {
    if (data) onChange?.(data);
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps -- onChange is a new function each render

  if (error) return <Note tone="error">{error}</Note>;
  if (!data) return <p className="text-sm text-[var(--text-secondary)]">Loading…</p>;
  if (!data.available) {
    return <Note>Cloud history is not available in this build of Social Analyst. Builds from the official releases include it.</Note>;
  }
  const show = (s: CloudStatus) => setData(s);

  async function start() {
    setBusy(true);
    setMsg(null);
    const before = data!.account;
    try {
      const r = await api<{ auth_url: string; opened: boolean }>("/cloud/start", { method: "POST", json: { consent: true } });
      setAsking(false);
      setMsg({ tone: "info", text: r.opened
        ? "Your browser opened Google's sign-in page. Finish there, then come back here."
        : `Open this link in your browser to sign in: ${r.auth_url}` });
      poll(async () => {
        const s = await api<CloudStatus>("/cloud");
        const done = s.enabled && s.status !== "needs_login" && (s.account !== before || data!.status !== "on");
        if (done) {
          show(s);
          setMsg({ tone: "good", text: `Cloud history is on${s.account ? ` for ${s.account}` : ""}. The first upload starts now.` });
          setBusy(false);
        }
        return done;
      });
    } catch (e) {
      setMsg({ tone: "error", text: (e as Error).message });
      setBusy(false);
    }
  }

  async function act(path: string, json?: unknown, done?: (s: CloudStatus & { detail?: string; deleted?: number }) => string) {
    setBusy(true);
    setMsg(null);
    try {
      const s = await api<CloudStatus & { detail?: string; deleted?: number }>(path, { method: "POST", json });
      show(s);
      if (done) setMsg({ tone: s.status === "on" || s.status === "off" ? "good" : "error", text: done(s) });
    } catch (e) {
      setMsg({ tone: "error", text: (e as Error).message });
    } finally {
      setBusy(false);
      setConfirmDelete(false);
    }
  }

  const st = CLOUD_STATUS[data.status];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={st.tone}><span aria-hidden="true" className="mr-1">{st.icon}</span>{st.text}</Badge>
        {data.enabled && data.account && <span className="text-sm text-[var(--text-secondary)]">{data.account}</span>}
      </div>
      <p className="text-sm text-[var(--text-secondary)]">
        Keep a copy of your history in your own Google Drive, and see it or approve proposals from your phone on the Social
        Analyst web page. Changes to your accounts are still made only by this app, on this computer.
      </p>

      {data.enabled ? (
        <>
          <ul className="space-y-1 text-sm">
            <li>Last sync: {data.last_sync_at ? fmtDateTime(data.last_sync_at) : "not yet"} (every {data.interval_minutes} minutes while the app runs)</li>
            <li>Size in your Drive: {fmtBytes(data.used_bytes)}</li>
          </ul>
          {data.last_error && data.status !== "on" && <Note tone="error">{data.last_error}</Note>}
          <div className="flex flex-wrap gap-2">
            {data.status === "needs_login"
              ? <Button onClick={start} disabled={busy}>Sign in again</Button>
              : <Button variant="secondary" disabled={busy}
                  onClick={() => void act("/cloud/sync", undefined, (s) => s.status === "on" ? "Synced." : s.last_error ?? "Sync failed.")}>
                  {busy ? "Working…" : "Sync now"}
                </Button>}
            {data.web_url && (
              <a href={data.web_url} target="_blank" rel="noreferrer"
                className="rounded-lg border border-black/10 px-3.5 py-2 text-sm font-medium hover:bg-black/5 dark:border-white/15 dark:hover:bg-white/5">
                Open the web page
              </a>
            )}
            <Button variant="secondary" disabled={busy}
              onClick={() => void act("/cloud/off", undefined, () => "Cloud history is off. Your files stay in Google Drive until you delete them.")}>
              Turn off
            </Button>
            {!confirmDelete && <Button variant="danger" disabled={busy} onClick={() => setConfirmDelete(true)}>Delete cloud history</Button>}
          </div>
          {confirmDelete && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm">Delete every Social Analyst file in your Google Drive and turn cloud history off? Your data on this computer stays.</span>
              <Button variant="danger" disabled={busy}
                onClick={() => void act("/cloud/delete", { confirm: true }, (s) => `Deleted ${s.deleted ?? 0} file(s) from your Google Drive. Cloud history is off.`)}>
                {busy ? "Deleting…" : "Yes, delete"}
              </Button>
              <Button variant="secondary" onClick={() => setConfirmDelete(false)} disabled={busy}>Cancel</Button>
            </div>
          )}
          {data.web_url && (
            <p className="text-xs text-[var(--text-secondary)]">
              On the web page, sign in with the same Google account. Approvals made there are applied here at the next sync.
            </p>
          )}
        </>
      ) : asking ? (
        <CloudNotice busy={busy} onYes={start} onNo={() => setAsking(false)} />
      ) : (
        <Button onClick={() => setAsking(true)} disabled={busy}>Turn on cloud history…</Button>
      )}
      {msg && <Note tone={msg.tone}>{msg.text}</Note>}
    </div>
  );
}
