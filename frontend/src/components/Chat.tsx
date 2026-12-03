"use client";

import { useEffect, useRef, useState } from "react";

import { Markdown } from "@/components/Markdown";
import { type AskResponse, CATEGORY_LABELS } from "@/lib/types";

type Turn =
  | { id: number; role: "user"; text: string }
  | { id: number; role: "assistant"; response: AskResponse }
  | { id: number; role: "error"; text: string };

const EXAMPLES = [
  "How do I return a 404 error when an item is not found?",
  "How do I enable CORS so my React frontend can call my API?",
  "How do I protect an endpoint so only logged-in users can call it?",
];

export function Chat() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [email, setEmail] = useState("");
  const [pending, setPending] = useState(false);
  const [slow, setSlow] = useState(false);
  const nextId = useRef(0);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns, pending]);

  async function submit(text: string) {
    const q = text.trim();
    if (!q || pending) return;
    setTurns((t) => [...t, { id: nextId.current++, role: "user", text: q }]);
    setQuestion("");
    setPending(true);
    setSlow(false);
    const slowTimer = setTimeout(() => setSlow(true), 8000);
    try {
      const res = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: q, email: email.trim() || null }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(body?.detail ?? "Something went wrong. Please try again.");
      setTurns((t) => [...t, { id: nextId.current++, role: "assistant", response: body as AskResponse }]);
    } catch (err) {
      const text = err instanceof Error ? err.message : "Something went wrong. Please try again.";
      setTurns((t) => [...t, { id: nextId.current++, role: "error", text }]);
    } finally {
      clearTimeout(slowTimer);
      setPending(false);
    }
  }

  return (
    <div className="flex flex-1 flex-col">
      <div className="flex-1 space-y-6 pb-6">
        {turns.length === 0 && (
          <div className="rounded-xl border border-zinc-200 p-6 dark:border-zinc-800">
            <p className="text-zinc-600 dark:text-zinc-400">
              Ask a question about using FastAPI. Answers come only from the official documentation, with links to
              the sections they&apos;re based on. If the docs don&apos;t cover it, a ticket goes to a human instead
              of a guess.
            </p>
            <div className="mt-4 flex flex-wrap gap-2">
              {EXAMPLES.map((ex) => (
                <button
                  key={ex}
                  type="button"
                  onClick={() => submit(ex)}
                  className="rounded-full border border-zinc-300 px-3 py-1.5 text-left text-sm text-zinc-700 hover:bg-zinc-100 dark:border-zinc-700 dark:text-zinc-300 dark:hover:bg-zinc-900"
                >
                  {ex}
                </button>
              ))}
            </div>
          </div>
        )}

        {turns.map((turn) =>
          turn.role === "user" ? (
            <div key={turn.id} className="flex justify-end">
              <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl bg-zinc-900 px-4 py-2.5 text-white dark:bg-zinc-100 dark:text-zinc-900">
                {turn.text}
              </p>
            </div>
          ) : turn.role === "error" ? (
            <p key={turn.id} role="alert" className="rounded-xl border border-red-300 bg-red-50 px-4 py-3 text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200">
              {turn.text}
            </p>
          ) : (
            <AssistantTurn key={turn.id} r={turn.response} />
          ),
        )}

        {pending && (
          <p className="animate-pulse text-sm text-zinc-500" aria-live="polite">
            {slow
              ? "Still working. The server sleeps when idle on the free tier, so the first question can take up to a minute."
              : "Checking the docs…"}
          </p>
        )}
        <div ref={bottom} />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit(question);
        }}
        className="sticky bottom-0 space-y-2 border-t border-zinc-200 bg-[var(--background)] pt-4 pb-4 dark:border-zinc-800"
      >
        <label htmlFor="question" className="sr-only">Your question</label>
        <div className="flex gap-2">
          <textarea
            id="question"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                submit(question);
              }
            }}
            rows={2}
            maxLength={4000}
            placeholder="Ask about FastAPI…  (Enter to send, Shift+Enter for a new line)"
            className="flex-1 resize-none rounded-xl border border-zinc-300 bg-transparent px-4 py-2.5 focus:outline-2 focus:outline-blue-600 dark:border-zinc-700"
          />
          <button
            type="submit"
            disabled={pending || !question.trim()}
            className="rounded-xl bg-blue-600 px-5 font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-40"
          >
            Send
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-sm text-zinc-600 dark:text-zinc-400">
          <label htmlFor="email">Email for a follow-up if a human needs to answer (optional):</label>
          <input
            id="email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            maxLength={320}
            placeholder="you@example.com"
            className="min-w-56 flex-1 rounded-lg border border-zinc-300 bg-transparent px-3 py-1 dark:border-zinc-700"
          />
        </div>
      </form>
    </div>
  );
}

const OUTCOME_STYLE = {
  answered: { label: "Answered from the docs", cls: "bg-green-100 text-green-900 dark:bg-green-950 dark:text-green-200" },
  escalated: { label: "Sent to a human", cls: "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200" },
  // No badge: the reply itself explains (a refusal, or a friendly hello for small talk).
  out_of_scope: null,
} as const;

function AssistantTurn({ r }: { r: AskResponse }) {
  const style = OUTCOME_STYLE[r.outcome];
  return (
    <article className="rounded-xl border border-zinc-200 p-5 dark:border-zinc-800">
      <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
        {style && <span className={`rounded-full px-2.5 py-1 font-medium ${style.cls}`}>{style.label}</span>}
        {r.outcome !== "out_of_scope" && (
          <span className="text-zinc-500">
            {CATEGORY_LABELS[r.triage.category]} · {r.triage.urgency} urgency
          </span>
        )}
        <span className="ml-auto text-zinc-500">{(r.latency_ms / 1000).toFixed(1)} s</span>
      </div>

      {r.answer && <Markdown>{r.answer}</Markdown>}

      {r.ticket_id && (
        <p className="mt-3 text-sm text-zinc-600 dark:text-zinc-400">
          Ticket reference: <code className="font-mono">{r.ticket_id.slice(0, 8)}</code>
        </p>
      )}

      {r.citations.length > 0 && (
        <div className="mt-4 border-t border-zinc-200 pt-3 dark:border-zinc-800">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-zinc-500">Sources</h3>
          <ul className="mt-1.5 space-y-1 text-sm">
            {r.citations.map((c) => (
              <li key={c.url}>
                <a href={c.url} target="_blank" rel="noopener noreferrer" className="text-blue-700 hover:underline dark:text-blue-400">
                  {c.title}
                  {c.heading && c.heading !== c.title ? ` › ${c.heading}` : ""}
                </a>
              </li>
            ))}
          </ul>
        </div>
      )}
    </article>
  );
}
