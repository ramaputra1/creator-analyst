// First-run wizard: BLUEPRINT section 12 (Welcome). Shown while general.welcome_done is false.
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { api, saveSettings, type CloudStatus, type Connections, type SecretStatus, type Status } from "../api";
import {
  AiQuickSetup, CloudConnect, FacebookConnect, InstagramConnect, StatusBadge, TelegramConnect, TikTokConnect, TikTokCsvImport,
  useConnections, YouTubeConnect,
} from "../components/connect";
import { Button, Card, ErrorNote, Loading, Note, useApi } from "../components/ui";
import { PlatformIcon } from "../components/icons";

const STEPS = ["AI", "Accounts", "Telegram", "Cloud history", "First collection"];
const PLATFORMS = ["youtube", "instagram", "facebook", "tiktok"] as const;
type Platform = (typeof PLATFORMS)[number];

function Step({ n, title, intro, children }: { n: number; title: string; intro: ReactNode; children: ReactNode }) {
  return (
    <Card>
      <p className="text-xs font-medium text-[var(--text-secondary)]">Step {n + 1} of {STEPS.length}</p>
      <h2 className="mt-1 text-lg font-semibold">{title}</h2>
      <div className="mb-5 mt-1 space-y-2 text-sm text-[var(--text-secondary)]">{intro}</div>
      {children}
    </Card>
  );
}

function FirstCollect({ onDone }: { onDone: () => void }) {
  const [state, setState] = useState<"idle" | "running" | "done" | "failed">("idle");
  const [detail, setDetail] = useState("");
  useEffect(() => {
    if (state !== "running") return;
    const t = window.setInterval(async () => {
      const s = await api<Status>("/status");
      if (s.running_jobs.includes("collect")) return;
      const last = s.job_history.find((r) => r.job === "collect");
      setDetail(last?.detail ?? "");
      setState(last?.ok ? "done" : "failed");
      if (last?.ok) onDone();
    }, 2000);
    return () => window.clearInterval(t);
  }, [state, onDone]);
  async function start() {
    try {
      await api("/jobs/collect", { method: "POST" });
      setState("running");
    } catch (e) {
      setDetail((e as Error).message);
      setState("failed");
    }
  }
  return (
    <div className="space-y-3">
      <Button onClick={start} disabled={state === "running"}>{state === "running" ? "Collecting…" : state === "idle" ? "Collect data now" : "Collect again"}</Button>
      {state === "running" && <Note>This takes a minute or two for an account with many posts.</Note>}
      {state === "done" && <Note tone="good">✓ Done. {detail}</Note>}
      {state === "failed" && <Note tone="error">✕ Collection failed. {detail} You can fix it in Settings later.</Note>}
    </div>
  );
}

const PLATFORM_INFO: Record<Platform, { name: string; what: string }> = {
  youtube: { name: "YouTube", what: "Views, watch time, retention, traffic sources. Can also apply title, description, tag, and thumbnail changes you approve." },
  instagram: { name: "Instagram", what: "Reels and posts of a Professional (Creator or Business) account." },
  facebook: { name: "Facebook Page", what: "Videos, Reels, and Page numbers." },
  tiktok: { name: "TikTok", what: "Videos through a TikTok developer app, or a CSV file downloaded from TikTok Studio." },
};

function AccountsStep({ c, secrets, onChange }: { c: Connections; secrets: SecretStatus | null; onChange: () => Promise<Connections | null> }) {
  const [open, setOpen] = useState<Platform | null>(null);
  return (
    <div className="space-y-3">
      {PLATFORMS.map((p) => {
        const conn = c[p];
        const isOpen = open === p;
        return (
          <div key={p} className="rounded-lg border border-black/10 dark:border-white/15">
            <div className="flex flex-wrap items-center justify-between gap-3 p-3">
              <div className="min-w-0 flex-1">
                <p className="flex items-center gap-2 font-medium">
                  <PlatformIcon platform={p} />
                  {PLATFORM_INFO[p].name}
                  {conn.display_name && <span className="font-normal text-[var(--text-secondary)]"> · {conn.display_name}</span>}
                </p>
                <p className="text-xs text-[var(--text-secondary)]">{PLATFORM_INFO[p].what}</p>
              </div>
              <div className="flex items-center gap-2">
                <StatusBadge status={conn.status} />
                <Button variant="secondary" onClick={() => setOpen(isOpen ? null : p)}>
                  {isOpen ? "Close" : conn.status === "not_connected" ? "Set up" : "Manage"}
                </Button>
              </div>
            </div>
            {isOpen && (
              <div className="border-t border-black/10 p-3 dark:border-white/15">
                {p === "youtube" && <YouTubeConnect conn={c.youtube} onChange={onChange} />}
                {p === "instagram" && <InstagramConnect conn={c.instagram} secrets={secrets} onChange={onChange} />}
                {p === "facebook" && <FacebookConnect conn={c.facebook} secrets={secrets} onChange={onChange} />}
                {p === "tiktok" && (
                  <div className="space-y-5">
                    <TikTokConnect conn={c.tiktok} secrets={secrets} onChange={onChange} />
                    <div className="border-t border-black/10 pt-4 dark:border-white/15">
                      <p className="mb-2 text-sm font-medium">Or import a TikTok Studio CSV file</p>
                      <TikTokCsvImport />
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

export default function Welcome({ onDone }: { onDone: () => void }) {
  const [step, setStep] = useState(0);
  const [collected, setCollected] = useState(false);
  const [cloudOn, setCloudOn] = useState(false);
  const secrets = useApi<SecretStatus>("/secrets");
  const cloud = useApi<CloudStatus>("/cloud");
  const movedFrom = cloud.data?.role === "home" ? cloud.data.moved_from : null;
  const conns = useConnections();
  const [error, setError] = useState<string | null>(null);
  const markCollected = useCallback(() => setCollected(true), []);

  async function finish() {
    try {
      await saveSettings({ "general.welcome_done": true });
      onDone();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const reloadAll = async () => {
    void secrets.reload();
    return conns.reload();
  };
  const c = conns.data;
  const anyAccount = !!c && PLATFORMS.some((p) => c[p].status !== "not_connected");
  // A step only gets a check mark when something was really set up; otherwise it says "skipped".
  const done = c ? [c.ai.status === "connected", anyAccount, c.telegram.paired, cloudOn, collected] : STEPS.map(() => false);

  return (
    <div className="mx-auto max-w-2xl p-4 md:p-10">
      <div className="mb-6 flex items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Welcome to Social Analyst</h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Five short steps. Each one can be skipped and done later in Settings. Keys stay in this computer's keychain.
          </p>
          {!movedFrom && (
            <button className="mt-1 text-sm text-[var(--series-1)] hover:underline" onClick={() => setStep(3)}>
              Moving Social Analyst from another computer? Start with Cloud history.
            </button>
          )}
        </div>
        <button className="text-sm text-[var(--text-secondary)] hover:underline" onClick={finish}>Skip setup</button>
      </div>

      {movedFrom && (
        <div className="mb-4">
          <Note tone="good">
            Moved from {movedFrom.device_name}. Your data is here. Connect your accounts and keys on this computer: logins
            never go to Google Drive, so each computer needs them once.
          </Note>
        </div>
      )}

      <ol className="mb-5 flex gap-2" aria-label="Setup steps">
        {STEPS.map((s, i) => (
          <li key={s} aria-current={i === step ? "step" : undefined}
            className={`flex-1 rounded-full py-1 text-center text-xs ${i === step ? "bg-[var(--series-1)] font-medium text-white" : i < step && done[i] ? "bg-black/10 dark:bg-white/15" : "bg-black/5 text-[var(--text-secondary)] dark:bg-white/5"}`}>
            {i < step ? (done[i] ? `✓ ${s}` : `${s} · skipped`) : s}
          </li>
        ))}
      </ol>

      {error && <div className="mb-4"><ErrorNote message={error} /></div>}
      {conns.error && <div className="mb-4"><ErrorNote message={conns.error} /></div>}
      {!c ? <Loading /> : (
        <>
          {step === 0 && (
            <Step n={0} title="Choose the AI (optional)" intro={<>
              <p>The AI writes the weekly report, suggests changes, drafts comment replies, and answers questions. Numbers are always computed by the app itself.</p>
              <p>You can skip this. Without an AI the app still collects your data and shows every number, chart, and alert. Reports, proposals, Ask, and reply drafts stay off until you add a key in Settings &gt; AI.</p>
            </>}>
              <AiQuickSetup secrets={secrets.data} onSaved={() => void reloadAll()} />
            </Step>
          )}
          {step === 1 && (
            <Step n={1} title="Connect your accounts" intro={<>
              <p>Set up the platforms you use and skip the rest. Each one needs a one-time setup on the platform's developer site; the steps are shown when you open it.</p>
              <p>The app only reads your numbers. A YouTube change happens only after you approve that proposal.</p>
            </>}>
              <AccountsStep c={c} secrets={secrets.data} onChange={reloadAll} />
            </Step>
          )}
          {step === 2 && (
            <Step n={2} title="Telegram (optional)" intro={<p>Get the weekly report, alerts, and proposals on your phone, approve proposals there, and ask questions by chat.</p>}>
              <TelegramConnect conn={c.telegram} secrets={secrets.data} onChange={reloadAll} />
            </Step>
          )}
          {step === 3 && (
            <Step n={3} title="Cloud history (optional)" intro={<>
              <p>Keep a copy of your history in your own Google Drive, and see it or approve proposals from your phone.</p>
              <p>Nothing is sent until you agree to the notice below. You can skip this and turn it on later in Settings &gt; Cloud history.</p>
            </>}>
              <CloudConnect onChange={(s) => setCloudOn(s.enabled)} />
            </Step>
          )}
          {step === 4 && (
            <Step n={4} title="First data collection" intro={anyAccount
              ? <p>Collect your numbers now. After this it runs every day on its own.</p>
              : <p>No account is connected yet, so there is nothing to collect. You can connect one later in Settings &gt; Accounts.</p>}>
              {anyAccount && <FirstCollect onDone={markCollected} />}
            </Step>
          )}
          <div className="mt-5 flex justify-between">
            <Button variant="secondary" onClick={() => setStep(step - 1)} disabled={step === 0}>Back</Button>
            {step < STEPS.length - 1
              ? <Button onClick={() => setStep(step + 1)}>{done[step] ? "Next" : "Skip"}</Button>
              : <Button onClick={finish}>Finish</Button>}
          </div>
        </>
      )}
    </div>
  );
}
