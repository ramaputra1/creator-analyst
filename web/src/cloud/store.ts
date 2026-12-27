// Cloud mode of api(): GET requests are answered from the snapshot the app uploaded, and approving or
// rejecting a proposal writes a decision file the app applies through proposals.decide() (BLUEPRINT 24.5).
import type { Proposal } from "../api";
import { ApiError } from "../errors";
import { createJson, download, listFiles } from "./drive";

export const APP_ONLY = "Open the Social Analyst app on your computer to do this.";
const SNAPSHOT = "snapshot.json.gz";
const DECISION = /^decision-(\d+)-(approve|reject)-/;
const FORMAT = 1;

export type Snapshot = {
  format: number;
  app_version: string;
  synced_at: string;
  account: string | null;
  device_name?: string | null;  // the computer that runs Social Analyst (BLUEPRINT 25.6)
  views: Record<string, unknown>;
  decision_notes: Record<string, { at: string; message: string }>;
};

let snapshot: Snapshot | null = null;
let sent = new Map<number, "approve" | "reject">(); // decision files still waiting in Drive

async function text(bytes: Uint8Array): Promise<string> {
  if (bytes[0] === 0x1f && bytes[1] === 0x8b) {
    const stream = new Blob([bytes as BlobPart]).stream().pipeThrough(new DecompressionStream("gzip"));
    return new Response(stream).text();
  }
  return new TextDecoder().decode(bytes);
}

/** Read the newest snapshot and the decisions still waiting. Null when this account has no cloud history. */
export async function load(): Promise<Snapshot | null> {
  const files = await listFiles();
  sent = new Map();
  for (const f of files) {
    const m = DECISION.exec(f.name);
    if (m) sent.set(Number(m[1]), m[2] as "approve" | "reject");
  }
  const newest = files.filter((f) => f.name === SNAPSHOT).sort((a, b) => b.modifiedTime.localeCompare(a.modifiedTime))[0];
  if (!newest) {
    snapshot = null;
    return null;
  }
  const data = JSON.parse(await text(await download(newest.id))) as Snapshot;
  if (data.format !== FORMAT) {
    throw new ApiError(400, data.format > FORMAT
      ? "The app on your computer is newer than this page. Reload the page."
      : "The app on your computer is older than this page. Update the app.");
  }
  snapshot = data;
  return data;
}

export function current(): Snapshot | null {
  return snapshot;
}

function proposals(): Proposal[] {
  const list = (snapshot?.views["/proposals"] ?? []) as Proposal[];
  const notes = snapshot?.decision_notes ?? {};
  return list.map((p) => ({
    ...p,
    cloud_sent: p.status === "pending" ? sent.get(p.id) : undefined,
    cloud_note: notes[String(p.id)]?.message,
  }));
}

async function sha256Hex(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function decide(id: number, approve: boolean): Promise<Proposal> {
  const p = proposals().find((x) => x.id === id);
  if (!p) throw new ApiError(404, "Proposal not found. Reload the page.");
  if (p.status !== "pending") throw new ApiError(400, "This proposal is no longer waiting for a decision.");
  if (p.cloud_sent) return p;
  const random = Array.from(crypto.getRandomValues(new Uint8Array(6)), (b) => b.toString(16).padStart(2, "0")).join("");
  await createJson(`decision-${id}-${approve ? "approve" : "reject"}-${random}.json`, {
    format: FORMAT,
    proposal_id: id,
    approve,
    // The app only applies it if the proposal still has exactly this value (an edit in the app wins).
    value_sha256: await sha256Hex(p.proposed_value ?? ""),
    decided_at: new Date().toISOString(),
  });
  sent.set(id, approve ? "approve" : "reject");
  return { ...p, cloud_sent: approve ? "approve" : "reject", cloud_note: undefined };
}

export async function cloudRequest<T>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  if (!snapshot) throw new ApiError(404, "No cloud history loaded yet.");
  const method = (init?.method ?? "GET").toUpperCase();
  if (method === "GET") {
    if (path === "/proposals") return proposals() as T;
    if (path in snapshot.views) return structuredClone(snapshot.views[path]) as T;
    throw new ApiError(404, APP_ONLY);
  }
  const m = /^\/proposals\/(\d+)$/.exec(path);
  const approve = (init?.json as { approve?: unknown } | undefined)?.approve;
  if (method === "POST" && m && typeof approve === "boolean") return (await decide(Number(m[1]), approve)) as T;
  throw new ApiError(403, APP_ONLY);
}
