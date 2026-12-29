import { useEffect, useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import Markdown from "react-markdown";
import { api, CLOUD, fmtCost, fmtDateTime, type ChatMessage } from "../api";
import { Icon } from "../components/icons";
import { Button, ErrorNote, ExternalLink, Loading, Note, PageHeader, useApi } from "../components/ui";

// Starter questions, grouped by what Rama wants to know. A click puts the text in the box to edit or send.
const IDEAS: { topic: string; prompts: string[] }[] = [
  { topic: "Before you publish", prompts: [
    "Check my newest upload before it goes public: title, description, tags, length, and publish time.",
    "Review this draft before I upload it. Title: … Description: … Tags: …",
  ] },
  { topic: "This week", prompts: [
    "Summarize this week in 3 points: what went up, what went down, and why. Mark guesses.",
    "Which video grew fastest this week, and what made it different?",
  ] },
  { topic: "Fix a video", prompts: [
    "Which recent video most needs fixing? Suggest a better title and say why.",
    "Which videos are below 0.5× my median, and what do they have in common?",
  ] },
  { topic: "Next videos", prompts: [
    "Give me 3 ideas for my next videos, based on my best performers.",
    "Should I make more Shorts or long videos? Compare them with my numbers.",
  ] },
  { topic: "Growth", prompts: [
    "How far am I from monetization, and what would get me there faster?",
    "Where do my views come from, and what should I change because of it?",
  ] },
  { topic: "Audience", prompts: [
    "Which comments should I reply to first, and what should I say?",
    "Which countries watch me most, and what does that mean for my titles?",
  ] },
];

const TIPS = [
  "Name the video or the time range you mean.",
  "Paste a draft title, description, or tags to get them checked before you upload.",
  "Ask for facts and guesses separately.",
  "Ask for 3 options, then pick one and ask for more.",
  "You can ask in any language.",
];

function Ideas({ onPick }: { onPick: (text: string) => void }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {IDEAS.map((g) => (
        <div key={g.topic}>
          <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-[var(--text-secondary)]">{g.topic}</p>
          <div className="flex flex-col gap-1.5">
            {g.prompts.map((p) => (
              <button key={p} type="button" onClick={() => onPick(p)}
                className="rounded-lg border border-black/10 px-3 py-2 text-left text-sm hover:bg-black/5 dark:border-white/15 dark:hover:bg-white/5">
                {p}
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

/** AI answers are Markdown: bold, italics, lists, and headings show as such. Raw HTML is not rendered. */
function Answer({ text }: { text: string }) {
  return (
    <div className="prose-chat">
      <Markdown components={{ a: ({ href, children }) => <ExternalLink href={href ?? ""} className="underline">{children}</ExternalLink> }}>
        {text}
      </Markdown>
    </div>
  );
}

export default function Ask() {
  const { data, error, loading, setData } = useApi<ChatMessage[]>("/chat");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [showIdeas, setShowIdeas] = useState(false);
  const [params, setParams] = useSearchParams();
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLInputElement>(null);

  // "Check with Ask AI" on Overview opens this page with the question in ?q=, ready to edit or send.
  useEffect(() => {
    const q = params.get("q");
    if (!q) return;
    setText(q.slice(0, 4000));
    setParams({}, { replace: true });
    box.current?.focus();
  }, [params, setParams]);

  useEffect(() => {
    void end.current?.scrollIntoView({ block: "end" }); // newer browsers return a Promise here; an effect must not
  }, [data, busy]);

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

  function pick(prompt: string) {
    setText(prompt);
    setShowIdeas(false);
    box.current?.focus();
  }

  if (loading) return <Loading />;
  if (error) return <ErrorNote message={error} />;
  const msgs = data ?? [];

  return (
    <div className="flex h-[calc(100vh-9rem)] flex-col md:h-[calc(100vh-4rem)]">
      <PageHeader title="Ask the AI analyst" subtitle="The AI reads your account data and the app: new and scheduled videos, every post, proposals, reports, and comments. Conversations from Telegram show up here too." />
      <div className="flex-1 space-y-3 overflow-y-auto rounded-xl border border-black/5 bg-[var(--surface)] p-4 dark:border-white/5">
        {!msgs.length && !CLOUD && (
          <div className="space-y-4">
            <div>
              <p className="font-medium">Start with one of these, or type your own question.</p>
              <p className="mt-1 text-sm text-[var(--text-secondary)]">Tips: {TIPS.join(" ")}</p>
            </div>
            <Ideas onPick={pick} />
          </div>
        )}
        {msgs.map((m) => (
          <div key={m.id} className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}>
            <div className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm ${m.role === "user" ? "bg-neutral-900 text-white dark:bg-white dark:text-neutral-900" : "bg-black/[0.04] dark:bg-white/[0.06]"}`}>
              {m.role === "assistant" ? <Answer text={m.content} /> : <p className="whitespace-pre-wrap leading-relaxed">{m.content}</p>}
              <p className={`mt-1 text-[10px] ${m.role === "user" ? "opacity-60" : "text-[var(--text-secondary)]"}`}>
                {fmtDateTime(m.created_at)}{m.source === "telegram" ? " · Telegram" : ""}
                {m.role === "assistant" && m.cost_usd != null ? ` · ${fmtCost(m.cost_usd)}` : ""}
              </p>
            </div>
          </div>
        ))}
        {busy && <p className="text-sm text-[var(--text-secondary)]">Checking for new data, then the AI reads it…</p>}
        <div ref={end} />
      </div>
      {err && <div className="mt-2"><ErrorNote message={err} /></div>}
      {CLOUD ? (
        <div className="mt-3"><Note>This page shows the conversation history. Ask new questions in the app or in Telegram.</Note></div>
      ) : (
      <>
      {showIdeas && msgs.length > 0 && (
        <div className="mt-3 max-h-[45vh] overflow-y-auto rounded-xl border border-black/5 bg-[var(--surface)] p-4 dark:border-white/5">
          <p className="mb-3 text-sm text-[var(--text-secondary)]">Tips: {TIPS.join(" ")}</p>
          <Ideas onPick={pick} />
        </div>
      )}
      <form onSubmit={submit} className="mt-3 flex gap-2">
        {msgs.length > 0 && (
          <Button variant="secondary" onClick={() => setShowIdeas(!showIdeas)}>
            <Icon name="bulb" />{showIdeas ? "Hide ideas" : "Question ideas"}
          </Button>
        )}
        <input ref={box} value={text} onChange={(e) => setText(e.target.value)} placeholder="Type a question…" maxLength={4000}
          className="flex-1 rounded-lg border border-black/10 bg-[var(--surface)] px-3 py-2 text-sm outline-none focus:border-[var(--series-1)] dark:border-white/15" />
        <Button type="submit" disabled={busy || !text.trim()}>Send</Button>
      </form>
      </>
      )}
    </div>
  );
}
