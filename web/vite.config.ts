import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// The cloud web page (`npm run build:cloud`, BLUEPRINT 24.7) gets a strict Content Security Policy:
// only this page's own files, Google's sign-in script, and the Drive API.
const CLOUD_CSP = [
  "default-src 'self'",
  "script-src 'self' https://accounts.google.com/gsi/client",
  "frame-src https://accounts.google.com/gsi/",
  "connect-src 'self' https://accounts.google.com/gsi/ https://www.googleapis.com",
  "style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style",
  "img-src 'self' data: https:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'none'",
].join("; ");

function cloudCsp(): Plugin {
  return {
    name: "cloud-csp",
    transformIndexHtml: (html) =>
      html.replace("<head>", `<head>\n    <meta http-equiv="Content-Security-Policy" content="${CLOUD_CSP}" />`),
  };
}

export default defineConfig(({ mode }) => {
  const cloud = mode === "cloud";
  return {
    // GitHub Pages serves the page from a sub-folder, so asset paths are relative there.
    base: cloud ? "./" : "/",
    plugins: [react(), tailwindcss(), ...(cloud ? [cloudCsp()] : [])],
    // cloud-public/privacy.html is the privacy policy that Google's Branding page links to; only the web page has it.
    publicDir: cloud ? "cloud-public" : false,
    build: cloud ? { outDir: "dist-cloud" } : undefined,
    server: { proxy: { "/api": "http://localhost:8000" } },
  };
});
