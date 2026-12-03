import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { logout, saveDraftReply, setTicketStatus } from "@/app/dashboard/actions";
import { BackendError, getStats, getTickets } from "@/lib/backend";
import { isSignedIn } from "@/lib/session";
import {
  CATEGORY_LABELS,
  type Category,
  STATUS_LABELS,
  type Stats,
  TICKET_STATUSES,
  type Ticket,
  type TicketStatus,
} from "@/lib/types";

export const metadata: Metadata = { title: "Dashboard · Support Desk", robots: { index: false } };

// The shell is static; everything that reads the session or request streams in behind <Suspense>.
export default function DashboardPage({ searchParams }: PageProps<"/dashboard">) {
  return (
    <Shell>
      <Suspense fallback={<p className="text-sm text-[var(--text-secondary)]">Loading the dashboard…</p>}>
        <DashboardContent searchParams={searchParams} />
      </Suspense>
    </Shell>
  );
}

async function DashboardContent({ searchParams }: Pick<PageProps<"/dashboard">, "searchParams">) {
  if (!(await isSignedIn())) redirect("/login");

  const { status: rawStatus } = await searchParams;
  const status = TICKET_STATUSES.find((s) => s === rawStatus);

  let stats: Stats, tickets: Ticket[];
  try {
    [stats, tickets] = await Promise.all([getStats(), getTickets(status)]);
  } catch (err) {
    const msg = err instanceof BackendError ? err.message : "Could not load the dashboard.";
    return (
      <p role="alert" className="rounded-xl border border-red-300 bg-red-50 p-4 text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200">
        {msg}
      </p>
    );
  }

  return (
    <>
      <KpiRow stats={stats} />
      <CategoryBars byCategory={stats.by_category} />
      <TicketQueue tickets={tickets} active={status} />
    </>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <main className="viz-root mx-auto w-full max-w-5xl flex-1 space-y-8 px-4 py-8">
      <header className="flex flex-wrap items-center gap-4">
        <div>
          <h1 className="text-2xl font-semibold">Agent dashboard</h1>
          <p className="text-sm text-[var(--text-secondary)]">FastAPI support desk · all time</p>
        </div>
        <nav className="ml-auto flex items-center gap-4 text-sm">
          <Link href="/" className="hover:underline">Open chat</Link>
          <form action={logout}>
            <button type="submit" className="rounded-lg border border-zinc-300 px-3 py-1.5 hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900">
              Sign out
            </button>
          </form>
        </nav>
      </header>
      {children}
    </main>
  );
}

// ---------- KPI row (stat tiles: label · value · optional context) ----------

const compact = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });

function KpiRow({ stats }: { stats: Stats }) {
  const resolvable = stats.answered + stats.escalated;
  const tiles = [
    { label: "Requests", value: compact.format(stats.total_requests), note: `${stats.out_of_scope} out of scope` },
    {
      label: "Auto-resolution rate",
      value: resolvable ? `${Math.round(stats.auto_resolution_rate * 100)}%` : "–",
      note: `${stats.answered} answered of ${resolvable} in scope`,
    },
    { label: "Escalated to a human", value: compact.format(stats.escalated), note: "tickets created" },
    { label: "Open tickets", value: compact.format(stats.open_tickets), note: "waiting for an agent" },
    {
      label: "Average response time",
      value: stats.avg_latency_ms == null ? "–" : `${(stats.avg_latency_ms / 1000).toFixed(1)} s`,
      note: "question to answer",
    },
  ];
  return (
    <section aria-label="Key numbers" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
      {tiles.map((t) => (
        <div key={t.label} className="rounded-xl border border-[var(--border)] bg-[var(--surface-1)] p-4">
          <p className="text-sm text-[var(--text-secondary)]">{t.label}</p>
          <p className="mt-1 text-2xl font-semibold text-[var(--text-primary)]">{t.value}</p>
          <p className="mt-1 text-xs text-[var(--text-secondary)]">{t.note}</p>
        </div>
      ))}
    </section>
  );
}

// ---------- Requests by category (single-series horizontal bars) ----------

function CategoryBars({ byCategory }: { byCategory: Record<string, number> }) {
  const rows = (Object.keys(CATEGORY_LABELS) as Category[])
    .map((c) => ({ key: c, label: CATEGORY_LABELS[c], value: byCategory[c] ?? 0 }))
    .sort((a, b) => b.value - a.value);
  const total = rows.reduce((s, r) => s + r.value, 0);
  const max = Math.max(1, ...rows.map((r) => r.value));

  return (
    <section aria-labelledby="by-category" className="rounded-xl border border-[var(--border)] bg-[var(--surface-1)] p-5">
      <h2 id="by-category" className="font-semibold text-[var(--text-primary)]">Requests by category</h2>
      {total === 0 ? (
        <p className="mt-3 text-sm text-[var(--text-secondary)]">No requests yet.</p>
      ) : (
        <ul className="mt-4 space-y-2">
          {rows.map((r) => {
            const share = Math.round((r.value / total) * 100);
            return (
              <li
                key={r.key}
                tabIndex={0}
                aria-label={`${r.label}: ${r.value} requests, ${share}%`}
                className="group relative grid grid-cols-[9rem_1fr] items-center gap-3 rounded-md py-1 outline-none focus-visible:ring-2 focus-visible:ring-[var(--series-1)]"
              >
                <span className="text-sm text-[var(--text-secondary)]">{r.label}</span>
                <span className="flex items-center gap-2">
                  {r.value > 0 && (
                    <span
                      className="h-5 rounded-r-[4px] bg-[var(--series-1)]"
                      style={{ width: `${(r.value / max) * 85}%` }}
                    />
                  )}
                  <span className="text-sm tabular-nums text-[var(--text-primary)]">{r.value}</span>
                </span>
                <span
                  role="tooltip"
                  className="pointer-events-none absolute -top-8 left-36 z-10 hidden whitespace-nowrap rounded-md bg-zinc-900 px-2 py-1 text-xs text-white shadow group-hover:block group-focus-visible:block dark:bg-zinc-100 dark:text-zinc-900"
                >
                  {r.label}: {r.value} ({share}% of requests)
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

// ---------- Ticket queue ----------

const dateFmt = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "UTC",
});

function TicketQueue({ tickets, active }: { tickets: Ticket[]; active?: TicketStatus }) {
  const filters: { label: string; status?: TicketStatus }[] = [
    { label: "All" },
    ...TICKET_STATUSES.map((s) => ({ label: STATUS_LABELS[s], status: s })),
  ];
  return (
    <section aria-labelledby="tickets" className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="tickets" className="mr-2 font-semibold">Tickets</h2>
        {filters.map((f) => {
          const selected = f.status === active;
          return (
            <Link
              key={f.label}
              href={f.status ? `/dashboard?status=${f.status}` : "/dashboard"}
              aria-current={selected ? "page" : undefined}
              className={`rounded-full px-3 py-1 text-sm ${
                selected
                  ? "bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900"
                  : "border border-zinc-300 hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900"
              }`}
            >
              {f.label}
            </Link>
          );
        })}
      </div>

      {tickets.length === 0 ? (
        <p className="text-sm text-[var(--text-secondary)]">No tickets here.</p>
      ) : (
        <ul className="space-y-3">
          {tickets.map((t) => (
            <TicketCard key={t.id} t={t} />
          ))}
        </ul>
      )}
    </section>
  );
}

const URGENCY = {
  high: { label: "High urgency", icon: "▲", cls: "text-red-700 dark:text-red-400" },
  normal: { label: "Normal urgency", icon: "●", cls: "text-[var(--text-secondary)]" },
  low: { label: "Low urgency", icon: "▽", cls: "text-[var(--text-secondary)]" },
} as const;

function TicketCard({ t }: { t: Ticket }) {
  const urgency = URGENCY[t.urgency];
  return (
    <li className="rounded-xl border border-[var(--border)] bg-[var(--surface-1)] p-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--text-secondary)]">
        <span className="font-mono">#{t.id.slice(0, 8)}</span>
        <span>{dateFmt.format(new Date(t.created_at))} UTC</span>
        <span>{CATEGORY_LABELS[t.category]}</span>
        <span className={`font-medium ${urgency.cls}`}>
          <span aria-hidden="true">{urgency.icon}</span> {urgency.label}
        </span>
        {t.user_email && <span>Follow up: {t.user_email}</span>}
        <span className="ml-auto rounded-full bg-zinc-100 px-2 py-0.5 font-medium text-zinc-800 dark:bg-zinc-800 dark:text-zinc-200">
          {STATUS_LABELS[t.status]}
        </span>
      </div>

      <p className="mt-2 font-medium text-[var(--text-primary)]">{t.summary}</p>
      <blockquote className="mt-1 whitespace-pre-wrap border-l-2 border-zinc-300 pl-3 text-sm text-[var(--text-secondary)] dark:border-zinc-700">
        {t.question}
      </blockquote>

      <details className="mt-3">
        <summary className="cursor-pointer text-sm text-blue-700 dark:text-blue-400">Drafted reply</summary>
        <form action={saveDraftReply} className="mt-2 space-y-2">
          <input type="hidden" name="id" value={t.id} />
          <label htmlFor={`draft-${t.id}`} className="sr-only">Drafted reply</label>
          <textarea
            id={`draft-${t.id}`}
            name="draft_reply"
            defaultValue={t.draft_reply}
            rows={5}
            maxLength={10000}
            className="w-full rounded-lg border border-zinc-300 bg-transparent p-2 text-sm dark:border-zinc-700"
          />
          <button type="submit" className="rounded-lg border border-zinc-300 px-3 py-1 text-sm hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900">
            Save reply
          </button>
        </form>
      </details>

      <div className="mt-3 flex flex-wrap gap-2">
        {TICKET_STATUSES.filter((s) => s !== t.status).map((s) => (
          <form key={s} action={setTicketStatus}>
            <input type="hidden" name="id" value={t.id} />
            <input type="hidden" name="status" value={s} />
            <button type="submit" className="rounded-lg border border-zinc-300 px-3 py-1 text-sm hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900">
              Mark {STATUS_LABELS[s].toLowerCase()}
            </button>
          </form>
        ))}
      </div>
    </li>
  );
}
