/** Mirrors backend/app/services/ai/schemas.py. */

export type ProviderKind = "claude_code" | "codex" | "anthropic_api" | "openai_api" | "gemini_api" | "local";
export type BillingMode = "subscription" | "api_key" | "local";

export type ProviderConfig = {
  enabled: boolean;
  priority: number;
  model: string | null;
  has_api_key: boolean;
  api_key_hint: string | null;
  daily_request_limit: number | null;
  monthly_token_limit: number | null;
  last_status: string | null;
  last_checked_at: string | null;
};

export type Provider = {
  kind: ProviderKind;
  label: string;
  billing_mode: BillingMode;
  needs_api_key: boolean;
  local_only: boolean;
  available: boolean;
  default_model: string | null;
  model_hint: string;
  description: string;
  setup: string;
  config: ProviderConfig | null;
};

export type AISettings = {
  allow_fallback: boolean;
  allow_paid_fallback: boolean;
  daily_budget_percent: number;
  daily_request_cap: number;
  requests_today: number;
};

export type CheckResult = { status: string; detail: string | null; models: string[] };

export type Attempt = { provider: ProviderKind; outcome: string };

export type TestRun = {
  provider: ProviderKind;
  model: string | null;
  output: Record<string, unknown>;
  latency_ms: number;
  attempts: Attempt[];
};

export type Usage = {
  providers: {
    provider: ProviderKind;
    requests_today: number;
    errors_today: number;
    requests_month: number;
    input_tokens_month: number | null;
    output_tokens_month: number | null;
  }[];
  recent: {
    id: string;
    provider: ProviderKind;
    model: string | null;
    task: string;
    status: string;
    input_tokens: number | null;
    output_tokens: number | null;
    latency_ms: number | null;
    created_at: string;
  }[];
  switches: { task: string; from_provider: ProviderKind; to_provider: ProviderKind; reason: string; created_at: string }[];
};

export const BILLING_LABELS: Record<BillingMode, string> = {
  subscription: "Your plan",
  api_key: "Pay per use",
  local: "Free · local",
};

export const STATUS_LABELS: Record<string, { label: string; tone: "ok" | "warn" | "bad" | "muted" }> = {
  connected: { label: "Connected", tone: "ok" },
  ready: { label: "Ready", tone: "ok" },
  auth_required: { label: "Sign-in needed", tone: "warn" },
  rate_limited: { label: "Rate limited", tone: "warn" },
  usage_exhausted: { label: "Usage limit reached", tone: "warn" },
  not_installed: { label: "Not installed", tone: "bad" },
  connection_failed: { label: "Connection failed", tone: "bad" },
  unsupported_auth: { label: "Not available here", tone: "muted" },
};

export const OUTCOME_LABELS: Record<string, string> = {
  ok: "succeeded",
  rate_limited: "rate limited",
  usage_exhausted: "usage limit reached",
  auth_required: "needs sign-in",
  timeout: "timed out",
  unavailable: "unavailable",
  invalid_output: "invalid response",
  refused: "declined the request",
  request_rejected: "rejected the request",
  not_installed: "not installed",
  daily_limit: "daily limit reached",
  daily_budget: "today's AI budget is used up",
  monthly_token_limit: "monthly token limit reached",
  paid_fallback_not_allowed: "skipped (paid fallback not allowed)",
  error: "failed",
};
