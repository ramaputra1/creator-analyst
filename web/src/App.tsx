import { useEffect, useState } from "react";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { api, ApiError, type SettingsValues } from "./api";
import { ErrorNote } from "./components/ui";
import Overview from "./pages/Overview";
import Content from "./pages/Content";
import Reports from "./pages/Reports";
import Proposals from "./pages/Proposals";
import Ask from "./pages/Ask";
import WhopPage from "./pages/Whop";
import Settings from "./pages/Settings";
import Welcome from "./pages/Welcome";

const NAV = [
  { to: "/", label: "Overview" },
  { to: "/content", label: "Content" },
  { to: "/reports", label: "Reports" },
  { to: "/proposals", label: "Proposals" },
  { to: "/ask", label: "Ask AI" },
  { to: "/whop", label: "Whop" },
  { to: "/settings", label: "Settings" },
];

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

function Shell() {
  const [pending, setPending] = useState(0);
  useEffect(() => {
    api<{ status: string }[]>("/proposals").then((p) => setPending(p.filter((x) => x.status === "pending").length)).catch(() => {});
  }, []);
  const link = ({ isActive }: { isActive: boolean }) =>
    `flex items-center justify-between whitespace-nowrap rounded-lg px-3 py-2 text-sm transition ${
      isActive ? "bg-black/5 font-medium dark:bg-white/10" : "text-[var(--text-secondary)] hover:bg-black/5 hover:text-[var(--text-primary)] dark:hover:bg-white/5"
    }`;
  return (
    <div className="min-h-screen md:flex">
      <aside className="border-b border-black/5 bg-[var(--surface)] md:sticky md:top-0 md:h-screen md:w-56 md:shrink-0 md:border-b-0 md:border-r dark:border-white/5">
        <div className="px-5 pb-2 pt-4 md:pt-6">
          <p className="text-sm font-semibold">Social Analyst</p>
          <p className="text-xs text-[var(--text-secondary)]">AI social media manager</p>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 pb-3 md:flex-col md:overflow-visible">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"} className={link}>
              {n.label}
              {n.to === "/proposals" && pending > 0 && (
                <span className="ml-2 rounded-full bg-[var(--series-1)] px-1.5 text-xs font-medium text-white">{pending}</span>
              )}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main className="mx-auto w-full max-w-6xl flex-1 p-4 md:p-8">
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/content" element={<Content />} />
          <Route path="/reports" element={<Reports />} />
          <Route path="/proposals" element={<Proposals onChange={setPending} />} />
          <Route path="/ask" element={<Ask />} />
          <Route path="/whop" element={<WhopPage />} />
          <Route path="/settings" element={<Settings />} />
        </Routes>
      </main>
    </div>
  );
}

export default function App() {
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
      <Shell />
    </BrowserRouter>
  );
}
