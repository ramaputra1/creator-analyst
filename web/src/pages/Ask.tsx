import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, CLOUD, fmtCost, fmtDateTime, type ChatMessage } from "../api";
import { Button, ErrorNote, Loading, Note, PageHeader, useApi } from "../components/ui";

const SUGGESTIONS = [
  "Which video most needs fixing this week?",
  "When is the channel likely to be monetized?",
  "Why did views go up or down this week?",
  "Ideas for the next 3 videos based on the data?",
];

export default function Ask() {
  const { data, error, loading, setData } = useApi<ChatMessage[]>("/chat");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => end.current?.scrollIntoView({ block: "end" }), [data, busy]);

  async function send(question: string) {
    if (!question.trim() || busy) return;
    const now = new Date().toISOString();
    const mine: ChatMessage = { id: -Date.now(), created_at: now, source: "web", role: "user", content: question };
    setData([...(data ?? []), mine]);
    setText("");
    setBusy(true);
    setErr(null);
    try {
      const res = await api<{ answer: string; message: ChatMessage }>("/chat", { method: "POST", json: { message: question } });
      setData((prev) => [...(prev ?? []), res.message]);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    void send(text);
  }

  if (loading) return <Loading />;
  if (error) return <ErrorNote message={error} />;
  const msgs = data ?? [];

  return (
    <div className="flex h-[calc(100vh-9rem)] flex-col md:h-[calc(100vh-4rem)]">
      <PageHeader title="Ask the AI analyst" subtitle="Answers are based on your account data. Conversations from Telegram show up here too." />
      <div className="flex-1 space-y-3 overflow-y-auto rounded-xl border border-black/5 bg-[var(--surface)] p-4 dark:border-white/5">
        {!msgs.length && !CLOUD && (
          <div className="flex flex-wrap gap-2">
            {SUGGESTIONS.map((s) => (
              <button key={s} onClick={() => send(s)} className="rounded-full border border-black/10 px-3 py-1.5 text-sm hover:bg-black/5 dark:border-white/15 dark:hover:bg-white/5">{s}</button>
            ))}
          </div>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
            <div className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm ${m.role === "user" ? "bg-neutral-900 text-white dark:bg-white dark:text-neutral-900" : "bg-black/[0.04] dark:bg-white/[0.06]"}`}>
              <p className="whitespace-pre-wrap leading-relaxed">{m.content}</p>
              <p className={`mt-1 text-[10px] ${m.role === "user" ? "opacity-60" : "text-[var(--text-secondary)]"}`}>
                {fmtDateTime(m.created_at)}{m.source === "telegram" ? " · Telegram" : ""}
                {m.role === "assistant" && m.cost_usd != null ? ` · ${fmtCost(m.cost_usd)}` : ""}
              </p>
            </div>
          </div>
        ))}
        {busy && <p className="text-sm text-[var(--text-secondary)]">The AI is reading your data…</p>}
        <div ref={end} />
      </div>
      {err && <div className="mt-2"><ErrorNote message={err} /></div>}
      {CLOUD ? (
        <div className="mt-3"><Note>This page shows the conversation history. Ask new questions in the app or in Telegram.</Note></div>
      ) : (
      <form onSubmit={submit} className="mt-3 flex gap-2">
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Type a question…" maxLength={4000}
          className="flex-1 rounded-lg border border-black/10 bg-[var(--surface)] px-3 py-2 text-sm outline-none focus:border-[var(--series-1)] dark:border-white/15" />
        <Button type="submit" disabled={busy || !text.trim()}>Send</Button>
      </form>
      )}
    </div>
  );
}
