import "server-only";

import type { AskResponse, Stats, Ticket, TicketStatus } from "./types";

// Server-only: BACKEND_URL and ADMIN_TOKEN never reach the browser.

export class BackendError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

function backendUrl(path: string): string {
  const base = process.env.BACKEND_URL;
  if (!base) throw new BackendError(500, "BACKEND_URL is not configured.");
  return base.replace(/\/+$/, "") + path;
}

function adminHeaders(): Record<string, string> {
  const token = process.env.ADMIN_TOKEN;
  if (!token) throw new BackendError(500, "ADMIN_TOKEN is not configured.");
  return { "X-Admin-Token": token };
}

async function call<T>(path: string, init: RequestInit = {}, timeoutMs = 90_000): Promise<T> {
  let res: Response;
  try {
    res = await fetch(backendUrl(path), {
      ...init,
      cache: "no-store",
      signal: AbortSignal.timeout(timeoutMs),
      headers: { "Content-Type": "application/json", ...init.headers },
    });
  } catch {
    // Render's free tier sleeps after inactivity; the first request can take ~1 minute.
    throw new BackendError(503, "The support service is not reachable right now. Please try again in a minute.");
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status}).`;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      /* keep the generic message */
    }
    throw new BackendError(res.status, detail);
  }
  return (await res.json()) as T;
}

export function ask(question: string, email: string | null, clientIp: string | null): Promise<AskResponse> {
  // The backend rate-limits per visitor. Every request comes from this server, so pass the visitor's IP on;
  // the backend trusts X-Client-IP only together with the admin token.
  const token = process.env.ADMIN_TOKEN;
  const headers: Record<string, string> = token && clientIp ? { "X-Admin-Token": token, "X-Client-IP": clientIp } : {};
  return call<AskResponse>("/ask", {
    method: "POST",
    headers,
    body: JSON.stringify({ question, collection: "fastapi", email }),
  });
}

export function getStats(): Promise<Stats> {
  return call<Stats>("/stats", { headers: adminHeaders() }, 30_000);
}

export function getTickets(status?: TicketStatus): Promise<Ticket[]> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return call<Ticket[]>(`/tickets${qs}`, { headers: adminHeaders() }, 30_000);
}

export function updateTicket(
  id: string,
  update: { status?: TicketStatus; draft_reply?: string },
): Promise<Ticket> {
  return call<Ticket>(`/tickets/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: adminHeaders(),
    body: JSON.stringify(update),
  }, 30_000);
}
