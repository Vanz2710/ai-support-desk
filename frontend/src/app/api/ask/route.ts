import { ask, BackendError } from "@/lib/backend";

// Same-origin proxy for the chat page: the browser never learns the backend URL, and there is no CORS.
// Long timeout: Render's free tier cold-starts in up to a minute.
export const maxDuration = 120;

const MAX_QUESTION = 4000;
const MAX_EMAIL = 320;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

// Vercel sets x-real-ip / x-forwarded-for to the visitor's IP and overwrites any value the client sent.
function clientIp(request: Request): string | null {
  const ip = request.headers.get("x-real-ip") ?? request.headers.get("x-forwarded-for")?.split(",")[0];
  return ip?.trim() || null;
}

export async function POST(request: Request) {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return Response.json({ detail: "Invalid JSON." }, { status: 400 });
  }
  const { question, email } = (body ?? {}) as { question?: unknown; email?: unknown };

  if (typeof question !== "string" || !question.trim()) {
    return Response.json({ detail: "Please type a question." }, { status: 400 });
  }
  if (question.length > MAX_QUESTION) {
    return Response.json({ detail: `Questions are limited to ${MAX_QUESTION} characters.` }, { status: 400 });
  }
  let cleanEmail: string | null = null;
  if (typeof email === "string" && email.trim()) {
    cleanEmail = email.trim();
    if (cleanEmail.length > MAX_EMAIL || !EMAIL_RE.test(cleanEmail)) {
      return Response.json({ detail: "That email address doesn't look valid." }, { status: 400 });
    }
  }

  try {
    return Response.json(await ask(question.trim(), cleanEmail, clientIp(request)));
  } catch (err) {
    if (err instanceof BackendError) {
      const status = err.status >= 500 ? 503 : err.status;
      return Response.json({ detail: err.message }, { status });
    }
    return Response.json({ detail: "Something went wrong. Please try again." }, { status: 500 });
  }
}
