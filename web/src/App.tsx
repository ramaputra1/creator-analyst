import { useEffect, useState } from "react";
import { BrowserRouter } from "react-router-dom";
import { api, ApiError, CLOUD, type SettingsValues } from "./api";
import CloudApp from "./cloud/CloudApp";
import { HomeBanner, HomeFooter } from "./components/connect";
import { ErrorNote } from "./components/ui";
import Shell from "./Shell";
import Welcome from "./pages/Welcome";

function SignedOut() {
  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <div className="w-full max-w-sm rounded-xl border border-black/5 bg-[var(--surface)] p-6 shadow-sm dark:border-white/5">
        <h1 className="text-lg font-semibold">Social Analyst</h1>
        <p className="mt-2 text-sm text-[var(--text-secondary)]">
          This page is not signed in. Open Social Analyst from its window or tray icon. When the engine runs from a
          terminal, use the link it printed.
        </p>
      </div>
    </div>
  );
}

function LocalApp() {
  const [state, setState] = useState<"checking" | "welcome" | "in" | "signed_out" | "error">("checking");
  const [error, setError] = useState("");
  const check = () =>
    api<SettingsValues>("/settings")
      .then((s) => setState(s["general.welcome_done"] ? "in" : "welcome"))
      .catch((e: ApiError) => {
        if (e.status === 401) setState("signed_out");
        else {
          setError(e.message);
          setState("error");
        }
      });
  useEffect(() => {
    void check();
    const out = () => setState("signed_out");
    window.addEventListener("analyst:logout", out);
    return () => window.removeEventListener("analyst:logout", out);
  }, []);
  if (state === "checking") return null;
  if (state === "error") return <div className="p-8"><ErrorNote message={error} /></div>;
  if (state === "signed_out") return <SignedOut />;
  if (state === "welcome") return <Welcome onDone={() => setState("in")} />;
  return (
    <BrowserRouter>
      <Shell banner={<HomeBanner />} footer={<HomeFooter />} />
    </BrowserRouter>
  );
}

export default function App() {
  return CLOUD ? <CloudApp /> : <LocalApp />;
}
