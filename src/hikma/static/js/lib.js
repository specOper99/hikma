/* Hikma dashboard · lib.js */
import { locale } from "./i18n.js";
import { html } from "./preact.js";

/* ---------------- helpers ---------------- */
export const GiB = (n) => (n / 2 ** 30).toFixed(1);
export const GB = (n) => n >= 1e12 ? (n / 1e12).toFixed(2) + " TB" : n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : Math.max(1, Math.round(n / 1e6)) + " MB";
export const now = () => Date.now() / 1000;
export const loc = () => locale();  // for toLocaleString: follows the chosen language
export const ago = (ts) => {
  const s = now() - ts;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString(loc(), { month: "short", day: "numeric" });
};
export const clock = (ts) => new Date(ts * 1000).toLocaleTimeString(loc(), { hour: "2-digit", minute: "2-digit", hour12: false });
export const dur = (s) => s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round(s % 3600 / 60)} min` : s >= 60 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${Math.round(s)} s`;
export const upFor = (ts) => {
  if (!ts) return "";
  const s = now() - ts;
  return s < 90 ? "just started" : s < 5400 ? `up ${Math.round(s / 60)} min` : s < 172800 ? `up ${Math.round(s / 3600)} h` : `up ${Math.round(s / 86400)} days`;
};
// resolve a CSS colour variable (even color-mix) to rgb numbers, for canvas drawing
export function rgb(v) {
  const el = document.createElement("i"); el.style.color = `var(${v})`; document.body.append(el);
  const c = getComputedStyle(el).color; el.remove();
  const x = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  x.fillStyle = c; x.fillRect(0, 0, 1, 1);
  return [...x.getImageData(0, 0, 1, 1).data.slice(0, 3)];
}
export const fmtN = (n) => n == null ? "–" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 10000 ? (n / 1000).toFixed(1) + "k" : String(n);
export const cap = (s) => s[0].toUpperCase() + s.slice(1);
/* n: which icon, s: its size, c: a class such as "ok" or "bad", label: words for it when it stands alone */
export const I = ({ n, s, c, label }) => html`<svg class=${"i" + (c ? " " + c : "")} width=${s || 16} height=${s || 16} role=${label ? "img" : null} aria-label=${label} aria-hidden=${label ? null : "true"}><use href=${"/static/icons.svg?v=11#" + n} /></svg>`;

export async function api(path, body) {
  const r = await fetch("/api/" + path, body === undefined ? { cache: "no-store" } :
    { method: "POST", headers: { "Content-Type": "application/json", "X-Hikma": "1" }, body: JSON.stringify(body) });
  return r.json();
}

/* ---------------- preferences (per device) ---------------- */
export const PANELS = {
  console: { title: "Console", icon: "gauge", span: 12 },
  now: { title: "Now running", icon: "columns-2", span: 12 },
  trends: { title: "Trends", icon: "activity", span: 12 },
  jobs: { title: "Gallery", icon: "image", span: 6 },
  models: { title: "Chat models", icon: "message-square", span: 6 },
  services: { title: "Services", icon: "layers", span: 6 },
  activity: { title: "Activity", icon: "history", span: 6 },
  network: { title: "Sharing & devices", icon: "network", span: 6 },
  alerts: { title: "Phone alerts", icon: "bell", span: 6 },
  storage: { title: "Storage", icon: "hard-drive", span: 6 },
  help: { title: "Command line & API", icon: "terminal", span: 6 },
};
export const METRICS = [
  { k: 1, id: "mem", label: "GPU memory", unit: "GiB", dec: 1 },
  { k: 2, id: "busy", label: "GPU busy", unit: "%", dec: 0, max: 100 },
  { k: 4, id: "power", label: "SoC power", unit: "W", dec: 0 },
  { k: 3, id: "gtemp", label: "GPU temp", unit: "°C", dec: 0 },
  { k: 6, id: "ctemp", label: "CPU temp", unit: "°C", dec: 0 },
  { k: 5, id: "ram", label: "System RAM", unit: "GiB", dec: 1 },
];
export const LOOKS = {
  instrument: { name: "Instrument", bg: "#18191c", a: "#f5a524", b: "#36373d" },
  paper: { name: "Paper", bg: "#fffdf8", a: "#2b4acb", b: "#e3dccf" },
  terminal: { name: "Terminal", bg: "#0f1211", a: "#b4f461", b: "#1e2622" },
};
export const ACCENTS = ["#f5a524", "#b4f461", "#38d0e8", "#ff6b5b", "#b197fc", "#5b9cff"];
export const DEFAULTS = {
  look: "instrument", scheme: "auto", accent: null, density: "comfortable", lang: "auto",
  panels: Object.entries(PANELS).map(([id, p]) => ({ id, show: true, span: p.span })),
  range: 3600, metrics: METRICS.map(m => m.id), pins: ["mode:chat", "mode:video"], notify: false,
};
export function loadPrefs() {
  let p = {};
  try { p = JSON.parse(localStorage.getItem("hikma.prefs") || localStorage.getItem("aictl.prefs") || "{}"); } catch (e) {}
  const out = { ...DEFAULTS, ...p };
  const known = new Set((out.panels || []).map(x => x.id));
  out.panels = (out.panels || []).filter(x => PANELS[x.id]);
  DEFAULTS.panels.forEach((d, i) => { if (!known.has(d.id)) out.panels.splice(Math.min(i, out.panels.length), 0, { ...d }); });
  return out;
}
export const savePrefs = (p) => localStorage.setItem("hikma.prefs", JSON.stringify(p));

export function applyLook(p) {
  const r = document.documentElement;
  const dark = p.scheme === "dark" || (p.scheme === "auto" && matchMedia("(prefers-color-scheme: dark)").matches);
  r.dataset.look = p.look;
  r.dataset.scheme = dark ? "dark" : "light";
  r.dataset.density = p.density;
  if (p.accent) { r.dataset.accent = "1"; r.style.setProperty("--accent-pick", p.accent); }
  else { delete r.dataset.accent; r.style.removeProperty("--accent-pick"); }
  document.querySelector('meta[name="theme-color"]').content = getComputedStyle(r).getPropertyValue("--bg").trim() || "#111214";
}

/* ---------------- status words ---------------- */
export function svcState(v) {
  if (v.active === "active") {
    if (v.healthy === false) return ["warn", "starting", true];
    if (v.sub === "waiting") return ["ok", "on", false];
    return ["ok", "running", false];
  }
  if (v.active === "activating" || v.active === "reloading") return ["warn", "starting", true];
  if (v.active === "deactivating") return ["warn", "stopping", true];
  if (v.active === "failed") return ["bad", "failed", false];
  if (v.active === "missing") return ["bad", "missing", false];
  return ["", "stopped", false];
}
export const MODES = [
  ["chat", "Chat", "message-square", "Chat, speech & Open WebUI; video memory freed"],
  ["video", "Video", "film", "ComfyUI ready; chat model unloaded only if needed"],
  ["on", "All on", "power", "Start every AI service"],
  ["off", "All off", "circle-stop", "Stop everything, free all AI memory"],
];
export const mname = (x) => (x && (x.name || x.id)) || "";
export const liveModel = (S) => (S.models || []).find(x => ["loaded", "loading", "sleeping"].includes(x.status));
export function modeConfirm(S, m) {
  const live = liveModel(S);
  if (m === "video" && live) return { title: "Switch to Video mode?", text: `This unloads ${mname(live)} so ComfyUI gets the memory. The next chat message reloads a model (about 30 s).`, yes: "Unload" };
  if (m === "off") return { title: "Stop all AI services?", text: "Chat, speech, ComfyUI and Open WebUI stop and free their memory. Phone alerts and this dashboard stay on.", yes: "Stop all", danger: true };
  if (m === "chat" && S.comfy.running) return { title: "Switch to Chat mode?", text: "A ComfyUI job is running; its memory stays in use until it finishes, and a chat model loads next to it.", yes: "Switch" };
  return null;
}

export const EV = { action: ["acc", "sliders-horizontal"], mode: ["acc", "gauge"], job: ["warn", "loader-circle"], job_done: ["ok", "circle-check"],
             job_failed: ["bad", "circle-x"], alert: ["bad", "triangle-alert"], error: ["bad", "circle-x"], model: ["", "bot"], service: ["", "layers"] };
export const rate = (b) => b == null ? "–" : b >= 1e9 ? (b / 1e9).toFixed(1) + " GB/s" : b >= 1e6 ? (b / 1e6).toFixed(1) + " MB/s" : b >= 1e3 ? (b / 1e3).toFixed(0) + " kB/s" : Math.round(b) + " B/s";
export const MB = (n) => n >= 2 ** 30 ? (n / 2 ** 30).toFixed(1) + " GiB" : Math.round(n / 2 ** 20) + " MiB";
export const uptime = (s) => { const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`; };
export const tstamp = (t) => new Date(t * 1000).toLocaleString(loc(), { weekday: "short", hour: "2-digit", minute: "2-digit" });
export const lsGet = (k, d) => { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } };
export const lsSet = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch (e) { return false; } };  // false: the browser's store is full or off
export const KIND_ICON = { video: "film", image: "image", "3d": "box", audio: "music" };
/* each kind of work has one colour everywhere, always with its icon: pictures, video, sound, 3D, text */
const ICON_KIND = { film: "video", sparkles: "video", image: "image", images: "image", layers: "image", search: "image", mic: "audio", radio: "audio", waves: "audio", eraser: "audio", music: "audio",
  box: "3d", package: "3d", "file-text": "text", "scroll-text": "text", "message-square-text": "text" };
/* the kind of work a tool's icon stands for, and the kinds in the order they are listed */
export const kindOf = (icon) => ICON_KIND[icon] || "other";
export const KINDS = [["video", "Video"], ["image", "Pictures"], ["audio", "Sound and voice"], ["3d", "3D"], ["text", "Text"], ["other", "Other"]];
export const Kind = ({ k, n, s }) => html`<span class="kind" data-k=${k || ICON_KIND[n] || "other"}><${I} n=${n || KIND_ICON[k] || "image"} s=${s} /></span>`;
export const go = (page, extra) => { location.hash = "#" + page; if (extra) sessionStorage.setItem("hikma.goto", JSON.stringify(extra)); };
export const takeGoto = () => { try { const v = JSON.parse(sessionStorage.getItem("hikma.goto") || "null"); sessionStorage.removeItem("hikma.goto"); return v; } catch (e) { return null; } };

export const PAGES = [["overview", "Overview", "layout-dashboard", "Use"], ["chat", "Chat", "message-square-text", "Use"], ["create", "Create", "wand-sparkles", "Use"],
  ["gallery", "Gallery", "images", "Use"], ["tools", "Tools", "workflow", "Use"], ["models", "Models", "package", "Manage"], ["schedule", "Schedule", "calendar-clock", "Manage"], ["system", "System", "server", "Manage"],
  ["now", "Now", "activity", "Watch"], ["health", "Health", "heart-pulse", "Watch"], ["stats", "Stats", "chart-column", "Watch"], ["processes", "Processes", "rows-3", "Watch"], ["hardware", "Hardware", "cpu", "Watch"],
  ["logs", "Logs", "scroll-text", "Watch"], ["activity", "Activity", "history", "Watch"]];

/* services turned off in the config are not in the status; hide what depends on them */
const hh = (h) => String(h).padStart(2, "0") + ":00";
/* a sentence for before long work, when the power often goes at this hour of the day (null otherwise) */
export const riskText = (S) => S.power_risk ? `The power went ${S.power_risk.n} times around this hour of the day (${hh(S.power_risk.from)} to ${hh(S.power_risk.to)}) in the last 30 days.` : null;
export const hasService = (S, name) => (S.services || []).some(v => v.name === name);
/* the page an address names: "#models?files.sort=-size" is the Models page, with a list sorted by size */
export const pageOf = (hash) => (PAGES.find(p => "#" + p[0] === hash.split("?")[0]) || PAGES[0])[0];
/* Create needs ComfyUI; Tools shows once the owner has listed a tool in the settings */
export const pagesFor = (S) => PAGES.filter(p => p[0] === "create" ? hasService(S, "comfyui") : p[0] === "tools" ? S.tools?.n > 0 : true);
export const modesFor = (S) => MODES.filter(m => m[0] !== "video" || hasService(S, "comfyui"));
