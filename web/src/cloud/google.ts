// Google sign-in for the cloud web page: Google Identity Services, token model (BLUEPRINT 24.7).
// The access token lives in this module's memory only (never localStorage) and lasts about an hour.
// Sign out only forgets it: revoking would revoke the whole project's grant and sign the app out too.

export const SCOPE = "https://www.googleapis.com/auth/drive.appdata";
export const CLIENT_ID: string = import.meta.env.VITE_CLOUD_CLIENT_ID ?? "";
const SCRIPT = "https://accounts.google.com/gsi/client";

type TokenResponse = {
  access_token?: string;
  expires_in?: number | string;
  scope?: string;
  error?: string;
  error_description?: string;
};
type TokenClient = { requestAccessToken: (override?: { prompt?: string }) => void };
type Gis = {
  accounts: {
    oauth2: {
      initTokenClient: (config: {
        client_id: string;
        scope: string;
        callback: (r: TokenResponse) => void;
        error_callback?: (e: { type: string }) => void;
      }) => TokenClient;
      hasGrantedAllScopes: (r: TokenResponse, ...scopes: string[]) => boolean;
    };
  };
};

let token: { value: string; expires: number } | null = null;
let client: TokenClient | null = null;
let waiting: { resolve: () => void; reject: (e: Error) => void } | null = null;
let loading: Promise<void> | null = null;

function gis(): Gis {
  return (window as unknown as { google: Gis }).google;
}

function loadScript(): Promise<void> {
  loading ??= new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = SCRIPT;
    s.async = true;
    s.onload = () => resolve();
    s.onerror = () => {
      loading = null;
      reject(new Error("Could not load Google sign-in. Check the connection, or allow accounts.google.com in your blocker."));
    };
    document.head.appendChild(s);
  });
  return loading;
}

/** Load Google's script and make the token client. Call on page load, so a click can open the popup at once. */
export async function prepare(): Promise<void> {
  if (client) return;
  if (!CLIENT_ID) throw new Error("This page was built without a Google client ID (VITE_CLOUD_CLIENT_ID).");
  await loadScript();
  client = gis().accounts.oauth2.initTokenClient({
    client_id: CLIENT_ID,
    scope: SCOPE,
    callback: (r) => {
      const w = waiting;
      waiting = null;
      if (!w) return;
      if (r.error || !r.access_token) {
        w.reject(new Error(`Google sign-in did not finish (${r.error_description ?? r.error ?? "no token"}).`));
      } else if (!gis().accounts.oauth2.hasGrantedAllScopes(r, SCOPE)) {
        w.reject(new Error("Google did not give access to Social Analyst's folder. Sign in again and tick the box for its data in Google Drive."));
      } else {
        token = { value: r.access_token, expires: Date.now() + Number(r.expires_in ?? 3600) * 1000 };
        w.resolve();
      }
    },
    error_callback: (e) => {
      const w = waiting;
      waiting = null;
      w?.reject(new Error(e.type === "popup_closed" ? "The Google window was closed before sign-in finished."
        : "The Google window could not open. Allow pop-ups for this page and try again."));
    },
  });
}

/** Open Google's sign-in popup. Call it straight from a click handler (browsers block popups otherwise). */
export function signIn(prompt?: "select_account" | "consent"): Promise<void> {
  if (!client) return Promise.reject(new Error("Google sign-in is still loading. Try again in a moment."));
  return new Promise((resolve, reject) => {
    waiting?.reject(new Error("A newer sign-in was started."));
    waiting = { resolve, reject };
    client!.requestAccessToken(prompt ? { prompt } : undefined);
  });
}

/** The access token while it has more than a minute left, otherwise null. */
export function accessToken(): string | null {
  return token && token.expires - Date.now() > 60_000 ? token.value : null;
}

export function signOut(): void {
  token = null;
}
