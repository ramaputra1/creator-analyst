// The sidebar and pages, shared by the app and the cloud web page (BLUEPRINT 24.7).
import { useEffect, useState, type ReactNode } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import { api, CLOUD } from "./api";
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
  { to: "/whop", label: "Whop", app: true },
  { to: "/settings", label: "Settings", app: true },
];

/** `footer` sits under the navigation (the cloud page shows the account and sync time there); `banner` sits
 * above every page (the app shows "This computer is paused" there, BLUEPRINT 25.6). */
export default function Shell({ footer, banner }: { footer?: ReactNode; banner?: ReactNode }) {
  const [pending, setPending] = useState(0);
  useEffect(() => {
    api<{ status: string }[]>("/proposals").then((p) => setPending(p.filter((x) => x.status === "pending").length)).catch(() => {});
  }, []);
  const nav = NAV.filter((n) => !(CLOUD && n.app));
  const link = ({ isActive }: { isActive: boolean }) =>
    `flex items-center justify-between whitespace-nowrap rounded-lg px-3 py-2 text-sm transition ${
      isActive ? "bg-black/5 font-medium dark:bg-white/10" : "text-[var(--text-secondary)] hover:bg-black/5 hover:text-[var(--text-primary)] dark:hover:bg-white/5"
    }`;
  return (
    <div className="min-h-screen md:flex">
      <aside className="border-b border-black/5 bg-[var(--surface)] md:sticky md:top-0 md:flex md:h-screen md:w-56 md:shrink-0 md:flex-col md:border-b-0 md:border-r dark:border-white/5">
        <div className="px-5 pb-2 pt-4 md:pt-6">
          <p className="text-sm font-semibold">Social Analyst</p>
          <p className="text-xs text-[var(--text-secondary)]">{CLOUD ? "Cloud history" : "AI social media manager"}</p>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 pb-3 md:flex-col md:overflow-visible">
          {nav.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"} className={link}>
              {n.label}
              {n.to === "/proposals" && pending > 0 && (
                <span className="ml-2 rounded-full bg-[var(--series-1)] px-1.5 text-xs font-medium text-white">{pending}</span>
              )}
            </NavLink>
          ))}
        </nav>
        {footer && <div className="px-5 pb-4 md:mt-auto">{footer}</div>}
      </aside>
      <main className="mx-auto w-full max-w-6xl flex-1 p-4 md:p-8">
        {banner}
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/content" element={<Content />} />
          <Route path="/reports" element={<Reports />} />
          <Route path="/proposals" element={<Proposals onChange={setPending} />} />
          <Route path="/ask" element={<Ask />} />
          {!CLOUD && <Route path="/whop" element={<WhopPage />} />}
          {!CLOUD && <Route path="/settings" element={<Settings />} />}
        </Routes>
      </main>
    </div>
  );
}
