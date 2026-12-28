/* Hikma dashboard · shell.js */
import { html, useState, useEffect, useRef } from "./preact.js";
import { Modal, Toggle } from "./components.js";
import { EV, I, ago, dur, single, lsGet, lsSet, now, pagesFor } from "./lib.js";

/* ---------------- notification bell and keyboard shortcuts ---------------- */
export const NOTE_KINDS = ["alert", "job_done", "job_failed"];
export function Bell({ S }) {
  const [open, setOpen] = useState(false), [seen, setSeen] = useState(() => lsGet("hikma.seen", 0)), ref = useRef();
  const items = (S.events || []).filter(e => NOTE_KINDS.includes(e.kind)).slice(0, 25);
  const unread = items.filter(e => e.t > seen).length;
  useEffect(() => {
    if (!open) return;
    const f = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const k = (e) => { if (e.key === "Escape") setOpen(false); };
    setTimeout(() => addEventListener("click", f), 0); addEventListener("keydown", k);
    return () => { removeEventListener("click", f); removeEventListener("keydown", k); };
  }, [open]);
  const toggle = () => { if (!open) { const t = now(); lsSet("hikma.seen", t); setTimeout(() => setSeen(t), 4000); } setOpen(!open); };
  return html`<div class="bellwrap" ref=${ref}>
    <button class="btn icon ghost bell" aria-label=${`Notifications${unread ? `, ${unread} new` : ""}`} aria-expanded=${String(open)} title="Notifications"
      onClick=${toggle}>
      <${I} n=${unread ? "bell-ring" : "bell"} />${unread > 0 && html`<span class="count">${unread > 9 ? "9+" : unread}</span>`}</button>
    ${open && html`<div class="notes" role="dialog" aria-label="Notifications">
      <div class="nh"><b>Notifications</b><a href="#activity" onClick=${() => setOpen(false)}>All activity</a></div>
      ${items.length ? items.map(e => { const [cls, icon] = EV[e.kind] || ["", "info"];
        return html`<div class=${"note" + (e.t > seen ? " new" : "")} key=${e.t + e.text}><${I} c=${cls} n=${icon} />
          <div><span>${e.text}</span><small>${ago(e.t)}</small></div></div>`; })
        : html`<div class="quiet">Nothing yet. Finished jobs and problems show up here.</div>`}</div>`}
  </div>`;
}
export const GO_KEYS = { o: "overview", c: "chat", n: "create", y: "gallery", u: "tools", m: "models", s: "schedule", x: "system", r: "now", h: "health",
  t: "stats", p: "processes", w: "hardware", l: "logs", a: "activity" };
/* what can be pressed on the page now, by the key it says: { n: button } */
export function pageKeys() {
  const out = {};
  for (const e of document.querySelectorAll("main [aria-keyshortcuts]")) if (e.checkVisibility() && !e.disabled) out[e.getAttribute("aria-keyshortcuts")] ??= e;
  return out;
}
export function pressKey(e) { e.matches("input, textarea") ? e.focus() : e.click(); }
const labelOf = (e) => e.getAttribute("aria-label") || e.placeholder || e.innerText.trim();
export function Shortcuts({ S, ui, prefs, onClose }) {
  const [here] = useState(() => Object.entries(pageKeys()).map(([k, e]) => [k, labelOf(e)]));
  const list = (rows) => html`<div class="keys">${rows.map(([k, t]) => html`<div key=${k}><span>${k.split(" ").map(x => html`<kbd>${x}</kbd> `)}</span>
    <span>${t}</span></div>`)}</div>`;
  const page = Object.fromEntries(Object.entries(GO_KEYS).map(([k, p]) => [p, k]));
  return html`<${Modal} cls="confirm" onClose=${onClose} label="Keyboard shortcuts"><div class="body"><h3>Keyboard shortcuts</h3>
    ${list([["Ctrl K", "Search actions"]])}
    ${single.on && html`${list([["/", "Search actions"], ["?", "This list"]])}
      ${here.length > 0 && html`<h4>On this page</h4>${list(here)}`}
      <h4>Go to a page</h4>
      ${list(pagesFor(S, prefs.view).filter(p => page[p[0]]).map(p => ["g " + page[p[0]], p[1]]))}`}
    <div class="setting"><span>Single-key shortcuts<small>Turn them off if you dictate text or press keys by accident. Ctrl K stays.</small></span>
      <${Toggle} checked=${prefs.keys} label="Single-key shortcuts" onChange=${v => ui.setPref({ keys: v })} /></div></div>
    <div class="foot"><button class="btn cancel" onClick=${onClose}>Close</button></div><//>`;
}

/* What runs now, on every page: how far it is, what is left, and one press away from all of it */
export function Running({ S, view }) {
  const list = (S.running || []).filter(r => r.page !== view);
  if (!list.length || view === "now") return null;
  return html`<nav class="runbar" aria-label="Running now">${list.slice(0, 3).map(r => html`
    <a href=${"#" + r.page} key=${r.kind + r.id} class=${r.ask ? "asks" : ""}>
      <${I} n=${{ video: "film", image: "image", "3d": "box", audio: "audio-lines" }[r.icon] || r.icon || "workflow"} />
      <b translate="no">${r.label}</b>
      ${r.ask ? html`<span class="tag warn">needs your answer</span>` : r.kind === "other" ? html`<span class="muted">uses the GPU, not started by Hikma</span>`
        : html`<span class=${"rt" + (r.pct == null ? " some" : "")} aria-hidden="true"><i style=${{ width: (r.pct ?? 30) + "%" }}></i></span>
          ${r.pct != null && html`<span class="num">${Math.round(r.pct)}%</span>`}
          ${r.left > 0 && html`<span class="num muted">${`about ${dur(r.left)} left`}</span>`}`}</a>`)}
    ${list.length > 3 && html`<a href="#now" class="muted">${`${list.length - 3} more`}</a>`}</nav>`;
}
