// First-run wizard: BLUEPRINT section 12 (Welcome). Shown while general.welcome_done is false.
import { useEffect, useState } from "react";
import { api, saveSettings, type SecretStatus, type Status } from "../api";
import { SecretField, TelegramConnect, useConnections, YouTubeConnect } from "../components/connect";
import { Button, Card, ErrorNote, Loading, Note, useApi } from "../components/ui";

const STEPS = ["AI", "YouTube", "Telegram", "First collection"];

function Step({ n, title, intro, children }: { n: number; title: string; intro: string; children: React.ReactNode }) {
  return (
    <Card>
      <p className="text-xs font-medium text-[var(--text-secondary)]">Step {n + 1} of {STEPS.length}</p>
      <h2 className="mt-1 text-lg font-semibold">{title}</h2>
      <p className="mb-5 mt-1 text-sm text-[var(--text-secondary)]">{intro}</p>
      {children}
    </Card>
  );
}

function FirstCollect() {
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
    }, 2000);
    return () => window.clearInterval(t);
  }, [state]);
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
      {state === "running" && <Note>This takes a minute or two for a channel with many videos.</Note>}
      {state === "done" && <Note tone="good">✓ Done. {detail}</Note>}
      {state === "failed" && <Note tone="error">✕ Collection failed. {detail} You can fix it in Settings later.</Note>}
    </div>
  );
}

export default function Welcome({ onDone }: { onDone: () => void }) {
  const [step, setStep] = useState(0);
  const secrets = useApi<SecretStatus>("/secrets");
  const conns = useConnections();
  const [error, setError] = useState<string | null>(null);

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

  return (
    <div className="mx-auto max-w-2xl p-4 md:p-10">
      <div className="mb-6 flex items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Welcome to Social Analyst</h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">Four short steps. Every key stays in this computer's keychain.</p>
        </div>
        <button className="text-sm text-[var(--text-secondary)] hover:underline" onClick={finish}>Skip setup</button>
      </div>

      <ol className="mb-5 flex gap-2" aria-label="Setup steps">
        {STEPS.map((s, i) => (
          <li key={s} aria-current={i === step ? "step" : undefined}
            className={`flex-1 rounded-full py-1 text-center text-xs ${i === step ? "bg-[var(--series-1)] font-medium text-white" : i < step ? "bg-black/10 dark:bg-white/15" : "bg-black/5 text-[var(--text-secondary)] dark:bg-white/5"}`}>
            {i < step ? "✓ " : ""}{s}
          </li>
        ))}
      </ol>

      {error && <div className="mb-4"><ErrorNote message={error} /></div>}
      {conns.error && <div className="mb-4"><ErrorNote message={conns.error} /></div>}
      {!c ? <Loading /> : (
        <>
          {step === 0 && (
            <Step n={0} title="Connect the AI" intro="Claude writes the weekly report, suggests changes, and answers questions. Numbers are always computed by the app itself.">
              <SecretField name="anthropic_api_key" label="Claude API key" status={secrets.data} onSaved={() => void reloadAll()}
                hint="From platform.claude.com > API keys. Set a small monthly spend limit there too." />
            </Step>
          )}
          {step === 1 && (
            <Step n={1} title="Connect YouTube" intro="Start with read-only access. You can allow changes later; nothing is changed without your approval.">
              <YouTubeConnect conn={c.youtube} onChange={reloadAll} />
            </Step>
          )}
          {step === 2 && (
            <Step n={2} title="Telegram (optional)" intro="Get the weekly report, alerts, and proposals on your phone, and approve them there.">
              <TelegramConnect conn={c.telegram} secrets={secrets.data} onChange={reloadAll} />
            </Step>
          )}
          {step === 3 && (
            <Step n={3} title="First data collection" intro={c.youtube.status === "connected"
              ? "Collect your channel's numbers now. After this it runs every day on its own."
              : "YouTube is not connected yet, so there is nothing to collect. You can connect it later in Settings > Accounts."}>
              {c.youtube.status === "connected" && <FirstCollect />}
            </Step>
          )}
          <div className="mt-5 flex justify-between">
            <Button variant="secondary" onClick={() => setStep(step - 1)} disabled={step === 0}>Back</Button>
            {step < STEPS.length - 1
              ? <Button onClick={() => setStep(step + 1)}>{step === 2 && !c.telegram.paired ? "Skip" : "Next"}</Button>
              : <Button onClick={finish}>Finish</Button>}
          </div>
        </>
      )}
    </div>
  );
}
