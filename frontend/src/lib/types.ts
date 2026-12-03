// Mirrors backend/app/schemas.py. Keep the two in sync.

export type Category = "how_to" | "bug_report" | "feature_request" | "account_or_billing" | "other";
export type Urgency = "low" | "normal" | "high";
export type Outcome = "answered" | "escalated" | "out_of_scope";
export type TicketStatus = "open" | "in_progress" | "resolved";

export const TICKET_STATUSES: TicketStatus[] = ["open", "in_progress", "resolved"];

export interface Citation {
  title: string;
  url: string;
  heading: string | null;
}

export interface AskResponse {
  outcome: Outcome;
  answer: string | null;
  citations: Citation[];
  triage: { category: Category; urgency: Urgency };
  ticket_id: string | null;
  latency_ms: number;
}

export interface Ticket {
  id: string;
  created_at: string;
  status: TicketStatus;
  category: Category;
  urgency: Urgency;
  question: string;
  summary: string;
  draft_reply: string;
  user_email: string | null;
  retrieved_chunk_ids: number[];
}

export interface Stats {
  total_requests: number;
  answered: number;
  escalated: number;
  out_of_scope: number;
  auto_resolution_rate: number;
  open_tickets: number;
  by_category: Record<string, number>;
  avg_latency_ms: number | null;
}

export const CATEGORY_LABELS: Record<Category, string> = {
  how_to: "How-to",
  bug_report: "Bug report",
  feature_request: "Feature request",
  account_or_billing: "Account or billing",
  other: "Other",
};

export const STATUS_LABELS: Record<TicketStatus, string> = {
  open: "Open",
  in_progress: "In progress",
  resolved: "Resolved",
};
