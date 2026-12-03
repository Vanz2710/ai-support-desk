import "server-only";

import { createHash, createHmac, timingSafeEqual } from "node:crypto";

import { cookies } from "next/headers";

// The dashboard shows questions and optional emails, so it sits behind a password.
// The cookie holds an HMAC of the password keyed with ADMIN_TOKEN: it reveals neither value, and
// changing either env var signs everyone out.

export const SESSION_COOKIE = "desk_session";
export const SESSION_MAX_AGE_S = 60 * 60 * 8; // one working day

function sessionValue(): string | null {
  const password = process.env.DASHBOARD_PASSWORD;
  const key = process.env.ADMIN_TOKEN;
  if (!password || !key) return null;
  return createHmac("sha256", key).update(`dashboard-session:${password}`).digest("hex");
}

function safeEqual(a: string, b: string): boolean {
  const ab = Buffer.from(a);
  const bb = Buffer.from(b);
  return ab.length === bb.length && timingSafeEqual(ab, bb);
}

export function passwordMatches(candidate: string): boolean {
  const password = process.env.DASHBOARD_PASSWORD;
  if (!password) return false;
  // Compare fixed-length digests so the check doesn't leak the password's length.
  const digest = (s: string) => createHash("sha256").update(s).digest();
  return timingSafeEqual(digest(candidate), digest(password));
}

export async function isSignedIn(): Promise<boolean> {
  const expected = sessionValue();
  const actual = (await cookies()).get(SESSION_COOKIE)?.value;
  return Boolean(expected && actual && safeEqual(actual, expected));
}

export async function startSession(): Promise<void> {
  const value = sessionValue();
  if (!value) throw new Error("DASHBOARD_PASSWORD and ADMIN_TOKEN must be set.");
  (await cookies()).set(SESSION_COOKIE, value, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: SESSION_MAX_AGE_S,
  });
}

export async function endSession(): Promise<void> {
  (await cookies()).delete(SESSION_COOKIE);
}
