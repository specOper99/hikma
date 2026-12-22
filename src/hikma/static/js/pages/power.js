/* Hikma dashboard · pages/power.js: battery backup, and what happens after a sudden stop */
import { html } from "../preact.js";
import { Panel, Toggle, bar } from "../components.js";
import { I } from "../lib.js";

const UPS_WORD = { online: ["ok", "on mains power"], battery: ["warn", "on battery"], low: ["bad", "battery almost empty"] };
const SHUT = [[0, "Never"], [2, "2 min left"], [3, "3 min left"], [5, "5 min left"], [10, "10 min left"]];

/* jobs a sudden stop cut off, on every page until they are run again or dismissed */
export function CutOff({ S, ui }) {
  const c = S.interrupted;
  if (!c || !["operator", "admin"].includes(S.me?.role)) return null;
  const n = c.jobs.length;
  return html`<div class="alerts"><div class="alert warn" role="status"><${I} n="repeat" />
    <span>${n === 1 ? "A job was cut off when the computer stopped. It can run again with the same settings."
      : `Jobs cut off when the computer stopped: ${n}. They can run again with the same settings.`}</span>
    <button class="btn sm primary" disabled=${ui.busy.has("jobs-rerun")} onClick=${() => ui.act("jobs-rerun", "jobs-rerun", {})}><${I} n="play" />Run again</button>
    <button class="btn sm ghost" disabled=${ui.busy.has("jobs-dismiss")} onClick=${() => ui.act("jobs-dismiss", "jobs-dismiss", {})}>Dismiss</button></div></div>`;
}

export function PowerPanel({ S, ui }) {
  const u = S.ups, r = S.settings.recovery || {}, locked = S.me?.role !== "admin" || ui.busy.has("settings");
  const set = (body) => ui.act("settings", "settings", body);
  const [cls, word] = UPS_WORD[u?.status] || [];
  const facts = u && [u.name, u.charge != null ? `${Math.round(u.charge)}% charged` : null,
    u.runtime != null ? `about ${Math.max(1, Math.round(u.runtime / 60))} min on battery` : null, u.watts != null ? `${u.watts} W load` : null].filter(Boolean);
  return html`<${Panel} id="h-power" span=${12} title="Power cuts" icon="plug" acts=${u && html`<span class=${"tag " + cls}>${word}</span>`}>
    <div class="rows">
      <div><div class="nm"><b>Battery backup (UPS)</b>${u ? html`<small class="wrap" translate="no">${facts.join(" · ")}</small>`
        : html`<small class="wrap">None found. With a UPS connected through NUT or apcupsd, Hikma shows its battery, tells your phone when the power goes out, and shuts down before the battery is empty.</small>`}</div>
        ${u && u.charge != null && bar(u.charge, u.charge < 25 ? "bad" : u.charge < 50 ? "warn" : "")}</div>
      ${u && html`<div><div class="nm"><b>Shut down on battery</b><small class="wrap">When this little running time is left, or when the UPS reports a low battery.</small></div>
        <select class="sel" aria-label="Shut down when this many minutes are left" disabled=${locked} onChange=${(e) => set({ ups_minutes: +e.currentTarget.value })}>
          ${SHUT.map(([v, t]) => html`<option value=${v} selected=${v === S.settings.ups_minutes}>${t}</option>`)}</select></div>`}
      <div><div class="nm"><b>Load the same chat model again</b><small class="wrap">After a sudden stop, Hikma loads the model that was in use before it.</small></div>
        <${Toggle} checked=${r.restore} disabled=${locked} label="Load the same chat model again after a sudden stop" onChange=${(on) => set({ recovery: { restore: on } })} /></div>
      <div><div class="nm"><b>Start cut-off jobs again without asking</b><small class="wrap">Off: Hikma asks first. On: jobs that a power cut interrupted start again by themselves, once each.</small></div>
        <${Toggle} checked=${r.rerun} disabled=${locked} label="Start cut-off jobs again without asking" onChange=${(on) => set({ recovery: { rerun: on } })} /></div>
    </div><//>`;
}
