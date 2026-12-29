import { cloudRequest } from "./cloud/store";
import { ApiError } from "./errors";

export { ApiError };

/** The cloud web page build (`npm run build:cloud`, BLUEPRINT 24.7): data comes from Google Drive. */
export const CLOUD = import.meta.env.MODE === "cloud";

export async function api<T>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  if (CLOUD) return cloudRequest<T>(path, init);
  const { json, ...rest } = init ?? {};
  const res = await fetch(`/api${path}`, {
    credentials: "same-origin",
    ...rest,
    headers: json !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const data = await res.json();
      msg = typeof data.detail === "string" ? data.detail : msg;
    } catch {
      /* not JSON */
    }
    if (res.status === 401) window.dispatchEvent(new Event("analyst:logout"));
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

/** Open a web page in the default browser. The engine opens it, so it works inside the desktop window too. */
export async function openLink(url: string): Promise<void> {
  if (CLOUD) {
    window.open(url, "_blank", "noopener,noreferrer");
    return;
  }
  try {
    await api<{ opened: boolean }>("/system/open-link", { method: "POST", json: { url } });
  } catch {
    window.open(url, "_blank", "noopener,noreferrer");
  }
}

// ---- data types from the backend ----
export type Week = { views: number; watch_hours: number; subs_net: number; days: number };

export type Post = {
  platform?: string;
  post_id: string;
  title: string;
  format: string;
  /** public, unlisted, private, scheduled; null when the platform does not say */
  status?: "public" | "unlisted" | "private" | "scheduled" | null;
  published_at?: string | null;
  scheduled_for?: string | null;
  age_days: number | null;
  duration_min: number;
  views_total: number | null;
  views_7d: number | null;
  /** live counters from the platform; analytics numbers arrive 2-3 days later */
  views_now?: number | null;
  likes_now?: number | null;
  comments_now?: number | null;
  watch_hours_total: number | null;
  avg_pct_viewed: number | null;
  avg_view_sec: number | null;
  likes: number | null;
  comments: number | null;
  shares: number | null;
  saves: number | null;
  reach: number | null;
  skip_rate: number | null;
  subs_gained: number | null;
  campaign_id: string | null;
  url?: string;
  format_median_views_7d?: number;
  ratio_vs_median: number | null;
};

export type Account = {
  platform: string;
  account: string;
  followers: number | null;
  data_until?: string;
  this_week?: Week;
  last_week?: Week;
  change_pct?: Record<string, number | null>;
  monetization_progress?: {
    watch_hours_365d: number;
    target_hours: number;
    hours_pct: number;
    eta_days_to_target_hours: number | null;
    subscribers: number;
    target_subscribers: number;
    subscribers_pct: number;
    eta_days_to_target_subscribers: number | null;
    note: string;
  };
  top_posts_7d: Post[];
  weakest_posts_7d: Post[];
  post_count: number;
  breakdown_28d: Record<string, { name: string; views_pct: number }[]>;
  latest_long_video_retention?: { post_id: string; title: string; duration_min: number; audience_remaining_pct: Record<string, number> }[];
};

export type Whop = {
  campaign: string;
  platform: string;
  clip: string;
  url: string;
  views: number;
  rate_per_1000_usd: number;
  estimated_payout_usd: number;
  days_left_in_window: number | null;
};

export type Summary = {
  report_date: string;
  accounts: Account[];
  whop: Whop[];
  whop_total_estimate_usd: number;
};

export type Daily = { platform: string; date: string; views: number; watch_minutes: number; subs_gained: number; subs_lost: number };

export type Report = { id: number; created_at: string; period_end: string | null; cost_usd: number | null; markdown: string };

export type Proposal = {
  id: number;
  created_at: string;
  platform: string;
  post_id: string | null;
  kind: string;
  current_value: string | null;
  proposed_value: string;
  reason: string | null;
  status: string;
  decided_at: string | null;
  result: string | null;
  post_title: string | null;
  post_url: string | null;
  post_thumbnail: string | null;
  executable: boolean;
  revertible: boolean;
  target_id: string | null;
  asset_path?: string | null;
  has_asset?: boolean; // cloud snapshot: the local path is never uploaded
  approved_via: string | null;
  executed_at: string | null;
  reverted_at: string | null;
  cloud_sent?: "approve" | "reject"; // cloud page: a decision file waiting for the app
  cloud_note?: string; // cloud page: why the app did not apply a decision
};

export type CloudStatus = {
  available: boolean;
  consent_at: string | null;
  consent_current: boolean;
  enabled: boolean;
  account: string | null;
  status: "off" | "on" | "needs_login" | "needs_consent" | "needs_name" | "away" | "full" | "error";
  last_sync_at: string | null;
  last_error: string | null;
  used_bytes: number | null;
  web_url: string | null;
  interval_minutes: number;
  // Moving between computers (BLUEPRINT 25)
  device: { id: string | null; name: string | null; suggested_name: string };
  role: "solo" | "home" | "away";
  away: { device_name: string; since: string; was_home: boolean } | null;
  home: { device_id: string; device_name: string; since: string; last_active: string | null } | null;
  moved_from: { device_name: string; at: string } | null;
};

export type MoveResult = CloudStatus & { reconnect: string[]; backup: string | null; tables: Record<string, number> };

export type ViewerComment = {
  platform: string;
  comment_id: string;
  post_id: string;
  post_title: string | null;
  author: string | null;
  text: string | null;
  published_at: string | null;
  like_count: number | null;
};

export type Comments = { new: ViewerComment[]; counts: Record<string, number> };

export type Window = { views: number | null; engaged_views: number | null; avg_view_pct: number | null } | null;

export type OutcomeCheck = {
  day: number;
  window: [string, string];
  after: Window;
  control_after: number | null;
  control_count: number;
  effect: number | null;
  verdict: string;
};

export type Outcome = {
  proposal_id: number;
  applied_at: string;
  platform: string;
  post_id: string;
  kind: string;
  current_value: string | null;
  proposed_value: string;
  status: string;
  post_title: string | null;
  post_url: string | null;
  baseline: { date: string; age_days: number | null; before: Window; controls: string[]; control_before: number | null; control_count: number };
  check_7: OutcomeCheck | null;
  check_14: OutcomeCheck | null;
  verdict: string | null;
  verdict_note: string | null;
};

export type Outcomes = { outcomes: Outcome[]; note: string; rules: { min_views: number; threshold_pct: number }; today: string };

export type ChatMessage = { id: number; created_at: string; source: string; role: "user" | "assistant"; content: string; cost_usd?: number | null };

export type Campaign = {
  campaign_id: string;
  name: string;
  platforms: string;
  cpm_usd: number;
  max_payout_usd: number | null;
  window_days: number;
  notes: string | null;
};

export type Status = {
  connections: Record<string, boolean>;
  running_jobs: string[];
  next_runs: Record<string, string>;
  job_history: { id: number; job: string; started_at: string; finished_at: string | null; ok: number | null; detail: string | null }[];
  timezone: string;
  paused: boolean;
  version: string;
  ai_cost_month: number;
};

// Settings keys and value shapes: BLUEPRINT section 5.4 / analyst/settings.py
export type AccountProfile = { platform: string; name: string; goal: string; niche: string; target_country?: string };
export type SettingsValues = {
  "general.timezone": string;
  "general.owner": string;
  "general.language": string;
  "general.welcome_done": boolean;
  "schedule.collect": string;
  "schedule.alerts": string;
  "schedule.weekly": { day: string; time: string };
  "schedule.paused": boolean;
  "schedule.collect_on_open": boolean;
  "ai.provider": string;
  "ai.model_report": string;
  "ai.model_chat": string;
  "ai.effort": string;
  "ai.monthly_budget_usd": number;
  "ai.chat_refresh_minutes": number;
  "ai.ollama_url": string;
  targets: { yt_watch_hours_12m: number; yt_subscribers: number };
  alerts: { spike_x_median: number; drop_x_median: number; min_daily_views: number };
  outcomes: { min_views: number; threshold_pct: number };
  "profile.accounts": AccountProfile[];
  "telegram.chat_id": string | null;
};

export type AiProviderName = "anthropic" | "claude_code" | "openai" | "gemini" | "ollama";
// Claude Code on this computer: the command that lets it read this app (BLUEPRINT section 26.4).
export type ClaudeCodeLink = { found: boolean; name: string; command: string };
export type AiProviders = {
  active: AiProviderName;
  providers: { name: AiProviderName; label: string; configured: boolean; secret: string | null; default_models: [string, string] }[];
  price_known: Record<string, boolean>;
};
export type AiModel = { id: string; price: { input: number; output: number; cached?: number } | null };
export type AiUsage = {
  month: string;
  total_usd: number;
  budget_usd: number;
  items: { provider: string; model: string; purpose: string; calls: number; input_tokens: number; output_tokens: number; cost_usd: number }[];
};

export type CsvPreview = {
  id: number;
  filename: string;
  headers: string[];
  fields: string[];
  mapping: Record<string, string | null>;
  total: number;
  sample: { post_id: string; title: string | null; views: number | null; likes: number | null; date: string; error?: string }[];
};

export type SecretStatus = Record<string, { set: boolean; hint: string | null }>;

export type Connection = {
  platform: string;
  status: "not_connected" | "connected" | "needs_login" | "error";
  display_name: string | null;
  account_id: string | null;
  can_write: number;
  token_expires_at: string | null;
  last_ok_at: string | null;
  last_error: string | null;
  updated_at: string | null;
};
export type Connections = {
  youtube: Connection & { client_json_set: boolean; reporting_jobs: number };
  telegram: Connection & { token_set: boolean; paired: boolean; bot_running: boolean; pairing_active: boolean };
  instagram: Connection & { token_set: boolean };
  facebook: Connection & { app_id: string | null; app_secret_set: boolean; page_id: string | null };
  tiktok: Connection & { client_key: string | null; client_secret_set: boolean };
  ai: { status: string; provider: string };
};

export const saveSettings = (values: Partial<SettingsValues>) =>
  api<SettingsValues>("/settings", { method: "PUT", json: values });
export const putSecret = (name: string, value: string) =>
  api<{ set: boolean; hint: string | null }>(`/secrets/${name}`, { method: "PUT", json: { value } });
export const deleteSecret = (name: string) => api(`/secrets/${name}`, { method: "DELETE" });

// ---- number formatting ----
const nf = new Intl.NumberFormat("en-US");
export const fmt = (n: number | null | undefined, digits = 0) =>
  n === null || n === undefined ? "–" : new Intl.NumberFormat("en-US", { maximumFractionDigits: digits }).format(n);
export const fmtInt = (n: number | null | undefined) => (n === null || n === undefined ? "–" : nf.format(Math.round(n)));
/** Small AI costs: 3 significant digits, e.g. US$0.0142. */
export const fmtCost = (n: number | null | undefined) =>
  n === null || n === undefined ? "–" : n === 0 ? "US$0" : n >= 1 ? fmtUsd(n) : `US$${n.toPrecision(3).replace(/0+$/, "")}`;
export const fmtUsd = (n: number | null | undefined) =>
  n === null || n === undefined ? "–" : `US$${new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n)}`;
export const fmtDate = (iso: string | null | undefined) =>
  iso ? new Date(iso.length === 10 ? iso + "T00:00:00" : iso).toLocaleDateString("en-US", { day: "numeric", month: "short", year: "numeric" }) : "–";
export const fmtDateTime = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString("en-US", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "–";

export const PLATFORM_LABEL: Record<string, string> = {
  youtube: "YouTube",
  instagram: "Instagram",
  facebook: "Facebook",
  tiktok: "TikTok",
};
