// The cloud web page (BLUEPRINT 24.7): sign in with Google, read the snapshot from Drive, then the usual pages.
import { useEffect, useState } from "react";
import { HashRouter } from "react-router-dom";
import { fmtDateTime } from "../api";
import { Button, ErrorNote, Note } from "../components/ui";
import Shell from "../Shell";
import { EXPIRED_EVENT } from "./drive";
import { prepare, signIn, signOut } from "./google";
import { load, type Snapshot } from "./store";

type State = "loading" | "signed_out" | "busy" | "empty" | "ready" | "broken";

// Next to index.html on GitHub Pages (web/cloud-public/privacy.html).
const PRIVACY = "./privacy.html";

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <div className="w-full max-w-md space-y-4 rounded-xl border border-black/5 bg-[var(--surface)] p-6 shadow-sm dark:border-white/5">
        <div>
          <h1 className="text-lg font-semibold">Social Analyst</h1>
          <p className="text-sm text-[var(--text-secondary)]">Your history from the app, on any device.</p>
        </div>
        {children}
        <p className="text-xs text-[var(--text-secondary)]">
          <a className="hover:underline" href={PRIVACY}>Privacy policy</a>
        </p>
      </div>
    </div>
  );
}

export default function CloudApp() {
  const [state, setState] = useState<State>("loading");
  const [error, setError] = useState<string | null>(null);
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [version, setVersion] = useState(0); // remounts the pages after Reload

  useEffect(() => {
    prepare().then(() => setState("signed_out")).catch((e: Error) => {
      setError(e.message);
      setState("broken");
    });
    const expired = () => {
      setError("Your Google sign-in ended (it lasts about an hour). Sign in again.");
      setState("signed_out");
    };
    window.addEventListener(EXPIRED_EVENT, expired);
    return () => window.removeEventListener(EXPIRED_EVENT, expired);
  }, []);

  async function read() {
    setState("busy");
    try {
      const s = await load();
      setSnap(s);
      setVersion((v) => v + 1);
      setError(null);
      setState(s ? "ready" : "empty");
    } catch (e) {
      setError((e as Error).message);
      setState((prev) => (prev === "busy" ? "signed_out" : prev));
    }
  }

  // Called straight from a click: signIn() opens Google's popup before the first await.
  async function start(prompt?: "select_account") {
    setError(null);
    try {
      await signIn(prompt);
    } catch (e) {
      setError((e as Error).message);
      return;
    }
    await read();
  }

  function leave() {
    signOut();
    setSnap(null);
    setState("signed_out");
  }

  if (state === "loading") return null;
  if (state === "broken") return <Frame><ErrorNote message={error ?? "Google sign-in is not available."} /></Frame>;
  if (state === "signed_out" || state === "busy") {
    return (
      <Frame>
        <p className="text-sm">
          Sign in with the Google account you turned on in the app (Settings &gt; Cloud history).
        </p>
        <Note>
          This page only reads the hidden Social Analyst folder in your Google Drive, and adds your Approve or Reject
          choices there. The app on your computer makes the changes. Your sign-in stays in this browser tab only and
          ends after about an hour. Nothing is kept on a server.
        </Note>
        {error && <ErrorNote message={error} />}
        <Button onClick={() => void start()} disabled={state === "busy"}>
          {state === "busy" ? "Reading your history…" : "Sign in with Google"}
        </Button>
      </Frame>
    );
  }
  if (state === "empty") {
    return (
      <Frame>
        <Note>
          No cloud history in this Google account yet. Turn it on in the Social Analyst app on your computer:
          Settings &gt; Cloud history. The first upload takes a few minutes.
        </Note>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => void read()}>Check again</Button>
          <Button variant="secondary" onClick={() => void start("select_account")}>Use another Google account</Button>
        </div>
      </Frame>
    );
  }
  const footer = (
    <div className="space-y-2 text-xs text-[var(--text-secondary)]">
      {snap?.account && <p className="truncate" title={snap.account}>{snap.account}</p>}
      {snap?.device_name && <p className="truncate" title={snap.device_name}>Runs on {snap.device_name}</p>}
      <p>Updated by the app {snap ? fmtDateTime(snap.synced_at) : "–"}</p>
      {error && <p className="text-[var(--critical)]">{error}</p>}
      <div className="flex gap-3">
        <button className="hover:underline" onClick={() => void read()}>Reload</button>
        <button className="hover:underline" onClick={leave}>Sign out</button>
        <a className="hover:underline" href={PRIVACY}>Privacy</a>
      </div>
    </div>
  );
  return (
    <HashRouter>
      <Shell key={version} footer={footer} />
    </HashRouter>
  );
}
