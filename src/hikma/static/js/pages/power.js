/* Hikma dashboard · pages/power.js: battery backup, and what happens after a sudden stop */
import { html } from "../preact.js";
import { Panel, Stat, Toggle, bar, useJSON } from "../components.js";
import { Rows } from "../list.js";
import { dur, I, loc } from "../lib.js";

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
    <button class="btn sm primary" disabled=${ui.busy.has("jobs-rerun")} onClick=${() => ui.act("jobs-rerun", "jobs-rerun", {})}>
      <${I} n="play" />Run again</button>
    <button class="btn sm ghost" disabled=${ui.busy.has("jobs-dismiss")}
      onClick=${() => ui.act("jobs-dismiss", "jobs-dismiss", {})}>Dismiss</button></div></div>`;
}

/* when the power went in the last 30 days: per hour of the day and per day */
function CutCalendar() {
  const [C] = useJSON("power-calendar", [], 0);
  if (!C || !C.total) return null;
  const top = Math.max(...C.hours), nowH = new Date().getHours();
  const hour = (h) => String(h).padStart(2, "0") + ":00";
  const cuts = (n) => n === 1 ? "1 cut" : `${n} cuts`;
  const dayName = (d) => new Date(d + "T12:00:00").toLocaleDateString(loc(), { weekday: "short", day: "numeric", month: "short" });
  return html`<div class="pc">
    <div class="pc-stats"><${Stat} k=${`Cuts in ${C.days} days`} v=${C.total} sub=${`${C.last7} in the last 7 days`} />
      ${C.off_median != null && html`<${Stat} k="Usually off for" v=${dur(Math.round(C.off_median))}
        sub=${`longest: ${dur(Math.round(C.off_longest))}`} />`}</div>
    <figure class="pc-fig"><figcaption>By hour of the day</figcaption>
      <div class="pc-bars" role="img" aria-label=${`Power cuts by hour of the day. Most: ${cuts(top)} at ${hour(C.hours.indexOf(top))}.`}>
        ${C.hours.map((n, h) => html`<span key=${h} class=${h === nowH ? "now" : ""}
          title=${`${n ? cuts(n) : "no cuts"} · ${hour(h)} to ${hour((h + 1) % 24)}`}>
          ${n > 0 && html`<b class="num">${n}</b>`}<i style=${{ height: (n / top * 100) + "%" }}></i></span>`)}</div>
      <div class="pc-axis" aria-hidden="true"><span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div></figure>
    <figure class="pc-fig"><figcaption>By day</figcaption>
      <div class="pc-days" role="img" aria-label=${`Power cuts per day in the last ${C.days} days`}>
        ${C.by_day.map(d => html`<span key=${d.day} data-n=${Math.min(d.n, 4)} title=${`${d.n ? cuts(d.n) : "no cuts"} · ${dayName(d.day)}`}></span>`)}</div>
      <div class="pc-axis" aria-hidden="true"><span>${dayName(C.by_day[0].day)}</span><span>${dayName(C.by_day[C.by_day.length - 1].day)}</span></div></figure>
    ${C.risk && html`<p class="pc-risk warn-t"><${I} n="triangle-alert" />
      ${`The power went ${C.risk.n} times around this hour of the day (${hour(C.risk.from)} to ${hour(C.risk.to)}) in the last 30 days.`} Long jobs and big downloads are safer at another time.</p>`}
  </div>`;
}

export function PowerPanel({ S, ui }) {
  const u = S.ups, r = S.settings.recovery || {}, locked = S.me?.role !== "admin" || ui.busy.has("settings");
  const set = (body) => ui.act("settings", "settings", body);
  const [cls, word] = UPS_WORD[u?.status] || [];
  const facts = u && [u.name, u.charge != null ? `${Math.round(u.charge)}% charged` : null,
    u.runtime != null ? `about ${Math.max(1, Math.round(u.runtime / 60))} min on battery` : null, u.watts != null ? `${u.watts} W load` : null].filter(Boolean);
  return html`<${Panel} id="h-power" span=${12} title="Power cuts" icon="plug" acts=${u && html`<span class=${"tag " + cls}>${word}</span>`}>
    ${["operator", "admin"].includes(S.me?.role) && html`<${CutCalendar} />`}
    <${Rows}>
      <div><div class="nm"><b>Battery backup (UPS)</b>${u ? html`<small class="wrap">${facts.join(" · ")}</small>`
        : html`<small class="wrap">None found. With a UPS connected through NUT or apcupsd, Hikma shows its battery, tells your phone when the power goes out, and shuts down before the battery is empty.</small>`}</div>
        ${u && u.charge != null && bar(u.charge, u.charge < 25 ? "bad" : u.charge < 50 ? "warn" : "")}</div>
      ${u && html`<div><div class="nm"><b>Shut down on battery</b>
        <small class="wrap">When this little running time is left, or when the UPS reports a low battery.</small></div>
        <select class="sel" aria-label="Shut down when this many minutes are left" disabled=${locked}
          onChange=${(e) => set({ ups_minutes: +e.currentTarget.value })}>
          ${SHUT.map(([v, t]) => html`<option value=${v} selected=${v === S.settings.ups_minutes}>${t}</option>`)}</select></div>`}
      <div><div class="nm"><b>Load the same chat model again</b>
        <small class="wrap">After a sudden stop, Hikma loads the model that was in use before it.</small></div>
        <${Toggle} checked=${r.restore} disabled=${locked} label="Load the same chat model again after a sudden stop"
          onChange=${(on) => set({ recovery: { restore: on } })} /></div>
      <div><div class="nm"><b>Start cut-off jobs again without asking</b>
        <small class="wrap">Off: Hikma asks first. On: jobs that a power cut interrupted start again by themselves, once each.</small></div>
        <${Toggle} checked=${r.rerun} disabled=${locked} label="Start cut-off jobs again without asking"
          onChange=${(on) => set({ recovery: { rerun: on } })} /></div>
    <//><//>`;
}
