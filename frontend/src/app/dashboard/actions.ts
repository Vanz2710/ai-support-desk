"use server";

import { refresh } from "next/cache";
import { redirect } from "next/navigation";

import { updateTicket } from "@/lib/backend";
import { endSession, isSignedIn, passwordMatches, startSession } from "@/lib/session";
import { TICKET_STATUSES, type TicketStatus } from "@/lib/types";

// Every action checks the session itself: Server Actions are public POST endpoints.

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export async function login(formData: FormData) {
  const password = String(formData.get("password") ?? "");
  if (!passwordMatches(password)) {
    await new Promise((r) => setTimeout(r, 800)); // slow down guessing
    redirect("/login?error=1");
  }
  await startSession();
  redirect("/dashboard");
}

export async function logout() {
  await endSession();
  redirect("/login");
}

async function requireSession() {
  if (!(await isSignedIn())) redirect("/login");
}

function ticketId(formData: FormData): string {
  const id = String(formData.get("id") ?? "");
  if (!UUID_RE.test(id)) throw new Error("Invalid ticket id.");
  return id;
}

export async function setTicketStatus(formData: FormData) {
  await requireSession();
  const status = String(formData.get("status") ?? "") as TicketStatus;
  if (!TICKET_STATUSES.includes(status)) throw new Error("Invalid status.");
  await updateTicket(ticketId(formData), { status });
  refresh();
}

export async function saveDraftReply(formData: FormData) {
  await requireSession();
  const draft = String(formData.get("draft_reply") ?? "").trim();
  if (!draft || draft.length > 10_000) throw new Error("The reply must be 1–10,000 characters.");
  await updateTicket(ticketId(formData), { draft_reply: draft });
  refresh();
}
