import { useEffect, useState, type FormEvent } from "react";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import { api, ApiError } from "./api";
import { Button, ErrorNote } from "./components/ui";
import Overview from "./pages/Overview";
import Content from "./pages/Content";
import Reports from "./pages/Reports";
import Proposals from "./pages/Proposals";
import Ask from "./pages/Ask";
import WhopPage from "./pages/Whop";
import Settings from "./pages/Settings";

const NAV = [
  { to: "/", label: "Overview" },
  { to: "/content", label: "Content" },
  { to: "/reports", label: "Reports" },
  { to: "/proposals", label: "Proposals" },
  { to: "/ask", label: "Ask AI" },
  { to: "/whop", label: "Whop" },
  { to: "/settings", label: "Settings" },
];

function Login({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await api("/login", { method: "POST", json: { password } });
      onDone();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-xl border border-black/5 bg-[var(--surface)] p-6 shadow-sm dark:border-white/5">
        <h1 className="text-lg font-semibold">Social Analyst</h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">Sign in to see your analytics.</p>
        <label className="mt-5 block text-sm font-medium" htmlFor="pw">Password</label>
        <input id="pw" type="password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)}
          className="mt-1.5 w-full rounded-lg border border-black/10 bg-transparent px-3 py-2 text-sm outline-none focus:border-[var(--series-1)] dark:border-white/15" />
        {error && <div className="mt-3"><ErrorNote message={error} /></div>}
        <div className="mt-5"><Button type="submit" disabled={busy || !password}>{busy ? "Checking…" : "Sign in"}</Button></div>
      </form>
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
  const [state, setState] = useState<"checking" | "in" | "login" | "error">("checking");
  const [error, setError] = useState("");
  const check = () =>
    api("/status")
      .then(() => setState("in"))
      .catch((e: ApiError) => {
        if (e.status === 401) setState("login");
        else {
          setError(e.message);
          setState("error");
        }
      });
  useEffect(() => {
    void check();
    const out = () => setState("login");
    window.addEventListener("analyst:logout", out);
    return () => window.removeEventListener("analyst:logout", out);
  }, []);
  if (state === "checking") return null;
  if (state === "error") return <div className="p-8"><ErrorNote message={error} /></div>;
  if (state === "login") return <Login onDone={() => setState("in")} />;
  return (
    <BrowserRouter>
      <Shell />
    </BrowserRouter>
  );
}
