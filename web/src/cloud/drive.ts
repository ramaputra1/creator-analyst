// Google Drive v3 from the browser, only inside the hidden app folder (BLUEPRINT 24.4).
import { ApiError } from "../errors";
import { accessToken, signOut } from "./google";

const API = "https://www.googleapis.com/drive/v3";
const UPLOAD = "https://www.googleapis.com/upload/drive/v3";
export const EXPIRED_EVENT = "analyst:cloud-expired";

export type DriveFile = { id: string; name: string; modifiedTime: string; size?: string };

function expired(): never {
  signOut();
  window.dispatchEvent(new Event(EXPIRED_EVENT));
  throw new ApiError(401, "Your Google sign-in ended. Sign in again.");
}

async function call(url: string, init: RequestInit = {}): Promise<Response> {
  const token = accessToken();
  if (!token) expired();
  const res = await fetch(url, { ...init, headers: { ...(init.headers as Record<string, string>), Authorization: `Bearer ${token}` } });
  if (res.status === 401) expired();
  if (!res.ok) {
    let message = res.statusText || `HTTP ${res.status}`;
    let reason = "";
    try {
      const body = await res.json();
      message = body?.error?.message ?? message;
      reason = body?.error?.errors?.[0]?.reason ?? "";
    } catch {
      /* not JSON */
    }
    if (reason === "storageQuotaExceeded") throw new ApiError(507, "Your Google Drive is full, so this could not be saved.");
    throw new ApiError(res.status, `Google Drive: ${message}`);
  }
  return res;
}

export async function listFiles(): Promise<DriveFile[]> {
  const out: DriveFile[] = [];
  let pageToken = "";
  do {
    const q = new URLSearchParams({ spaces: "appDataFolder", pageSize: "1000", fields: "nextPageToken,files(id,name,modifiedTime,size)" });
    if (pageToken) q.set("pageToken", pageToken);
    const body = await (await call(`${API}/files?${q}`)).json();
    out.push(...(body.files ?? []));
    pageToken = body.nextPageToken ?? "";
  } while (pageToken);
  return out;
}

export async function download(id: string): Promise<Uint8Array> {
  const res = await call(`${API}/files/${encodeURIComponent(id)}?alt=media`);
  return new Uint8Array(await res.arrayBuffer());
}

/** Create a small JSON file in the app folder (one multipart upload). */
export async function createJson(name: string, value: unknown): Promise<void> {
  const boundary = `b${crypto.getRandomValues(new Uint32Array(4)).join("")}`;
  const body = [
    `--${boundary}`, "Content-Type: application/json; charset=UTF-8", "",
    JSON.stringify({ name, parents: ["appDataFolder"], mimeType: "application/json" }),
    `--${boundary}`, "Content-Type: application/json", "",
    JSON.stringify(value),
    `--${boundary}--`, "",
  ].join("\r\n");
  await call(`${UPLOAD}/files?uploadType=multipart&fields=id`, {
    method: "POST",
    headers: { "Content-Type": `multipart/related; boundary=${boundary}` },
    body,
  });
}
