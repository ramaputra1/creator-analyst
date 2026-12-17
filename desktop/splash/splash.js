// The shell sends errors as ?error=... (see sidecar.rs).
const message = new URLSearchParams(location.search).get("error");
if (message) {
  document.getElementById("root").classList.add("error");
  document.getElementById("title").textContent = "Social Analyst could not start";
  document.getElementById("hint").textContent = "";
  document.getElementById("error").textContent = message;
}
const invoke = (cmd) => window.__TAURI__.core.invoke(cmd).catch((e) => alert(String(e)));
document.getElementById("restart").addEventListener("click", () => invoke("restart_engine"));
document.getElementById("logs").addEventListener("click", () => invoke("open_log_folder"));
  
