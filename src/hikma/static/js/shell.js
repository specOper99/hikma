/* Hikma dashboard · shell.js */
import { html, useState, useEffect, useRef } from "./preact.js";
import { Modal } from "./components.js";
import { EV, I, ago, lsGet, lsSet, now } from "./lib.js";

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
    <button class="btn icon ghost bell" aria-label=${`Notifications${unread ? `, ${unread} new` : ""}`} aria-expanded=${String(open)} title="Notifications" onClick=${toggle}>
      <${I} n=${unread ? "bell-ring" : "bell"} />${unread > 0 && html`<span class="count">${unread > 9 ? "9+" : unread}</span>`}</button>
    ${open && html`<div class="notes" role="dialog" aria-label="Notifications"><div class="nh"><b>Notifications</b><a href="#activity" onClick=${() => setOpen(false)}>All activity</a></div>
      ${items.length ? items.map(e => { const [cls, icon] = EV[e.kind] || ["", "info"];
        return html`<div class=${"note" + (e.t > seen ? " new" : "")} key=${e.t + e.text}><svg class=${"i " + cls} width="16" height="16" aria-hidden="true"><use href=${"/static/icons.svg?v=10#" + icon} /></svg>
          <div><span>${e.text}</span><small>${ago(e.t)}</small></div></div>`; })
        : html`<div class="quiet">Nothing yet. Finished jobs and problems show up here.</div>`}</div>`}
  </div>`;
}
export const SHORTCUTS = [["/ or Ctrl K", "Search actions"], ["?", "This list"], ["g o", "Overview"], ["g c", "Chat"], ["g n", "Create"], ["g y", "Gallery"], ["g m", "Models"],
  ["g p", "Processes"], ["g w", "Hardware"], ["g h", "Health"], ["g t", "Stats"], ["g l", "Logs"], ["g a", "Activity"], ["g s", "Schedule"], ["g x", "System"], ["g u", "Tools"], ["g r", "Now"]];
export const GO_KEYS = { o: "overview", c: "chat", n: "create", y: "gallery", m: "models", p: "processes", w: "hardware", h: "health", t: "stats", l: "logs", a: "activity", s: "schedule", x: "system", u: "tools", r: "now" };
export function Shortcuts({ onClose }) {
  return html`<${Modal} cls="confirm" onClose=${onClose} label="Keyboard shortcuts"><div class="body"><h3>Keyboard shortcuts</h3>
    <div class="keys">${SHORTCUTS.map(([k, t]) => html`<div key=${k}><span>${k.split(" ").map(x => html`<kbd>${x}</kbd> `)}</span><span>${t}</span></div>`)}</div></div>
    <div class="foot"><button class="btn cancel" onClick=${onClose}>Close</button></div><//>`;
}
