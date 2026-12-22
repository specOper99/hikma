/* Hikma dashboard · pages/crashes.js: sudden stops and what led to them */
import { html, useState } from "../preact.js";
import { Panel, useJSON } from "../components.js";
import { dur, I, loc } from "../lib.js";

const when = (t) => new Date(t * 1000).toLocaleString(loc(), { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

/* one measure over the minutes before the stop; the right edge is the last reading */
function Spark({ label, unit, rows, k, max }) {
  const pts = rows.filter(r => r[k] != null);
  if (pts.length < 2) return null;
  const t0 = pts[0].t, t1 = pts[pts.length - 1].t, top = max || Math.max(...pts.map(r => r[k])) * 1.15 || 1;
  const xy = pts.map(r => `${((r.t - t0) / (t1 - t0) * 200).toFixed(1)},${(38 - r[k] / top * 36).toFixed(1)}`).join(" ");
  const last = pts[pts.length - 1][k], lo = Math.min(...pts.map(r => r[k])), hi = Math.max(...pts.map(r => r[k]));
  const f = (v) => (v >= 100 ? Math.round(v) : Math.round(v * 10) / 10) + unit;
  return html`<figure class="spark"><figcaption><span>${label}</span><b class="num">${f(last)}</b></figcaption>
    <svg viewBox="0 0 200 40" preserveAspectRatio="none" role="img" aria-label=${`${label} in the ${dur(t1 - t0)} before the stop: between ${f(lo)} and ${f(hi)}, last ${f(last)}`}>
      <polyline points=${xy} fill="none" stroke="var(--accent)" stroke-width="2" vector-effect="non-scaling-stroke" /></svg>
    <small>${f(lo)} to ${f(hi)}</small></figure>`;
}

function Stop({ r, open, onToggle }) {
  const x = r.last;
  return html`<div class="stop"><button class="stop-h" aria-expanded=${String(open)} onClick=${onToggle}><${I} n=${open ? "chevron-down" : "chevron-right"} />
      <span class="nm"><b>${r.verdict.title}</b><small>${when(r.ended)} · after ${dur(r.ran)} · off for ${dur(Math.max(0, r.off))}</small></span></button>
    ${open && html`<div class="stop-b">
      <p><b>What to do:</b> ${r.verdict.advice}</p>
      ${r.samples.length > 1 ? html`<div class="sparks"><${Spark} label="Power" unit=" W" rows=${r.samples} k="watts" /><${Spark} label="GPU busy" unit="%" rows=${r.samples} k="gpu" max=${100} />
          <${Spark} label="GPU temperature" unit="°C" rows=${r.samples} k="gpu_c" max=${100} /><${Spark} label="Free memory" unit=" GiB" rows=${r.samples} k="free_gib" /></div>`
        : html`<p class="muted">No readings from the minutes before: the recorder was not running yet.</p>`}
      <dl class="facts"><div><dt>Kernel</dt><dd class="mono">${r.kernel || "unknown"}</dd></div>
        <div><dt>Reset reason</dt><dd>${r.reasons.length ? r.reasons.join("; ") : "none logged"}</dd></div>
        ${x && x.model !== undefined && html`<div><dt>Running</dt><dd>${[x.model || "no chat model", x.job ? "a ComfyUI job" : null].filter(Boolean).join(" and ")}</dd></div>`}</dl>
      ${r.log.length > 0 && html`<details><summary>Last log lines</summary><pre class="code stoplog">${r.log.join("\n")}</pre></details>`}</div>`}</div>`;
}

export function CrashPanel({ S }) {
  const allowed = ["operator", "admin"].includes(S.me?.role);
  return allowed ? html`<${Crashes} />` : null;  // the report quotes the system log
}
function Crashes() {
  const [C] = useJSON("crashes", [], 0);
  const [open, setOpen] = useState(0), [all, setAll] = useState(false);
  if (!C?.reports?.length) return null;
  const shown = all ? C.reports : C.reports.slice(0, 4);
  return html`<${Panel} id="h-crash" span=${12} title="Sudden stops" icon="triangle-alert" acts=${html`<span class="tag bad">${C.reports.length} in ${C.starts} runs</span>`}>
    <p class="pnote">${C.pattern || "The computer stopped once without shutting down."} Hikma saves a reading every few seconds, so the moments before a stop are kept.</p>
    <div class="stops">${shown.map((r, i) => html`<${Stop} key=${r.id} r=${r} open=${open === i} onToggle=${() => setOpen(open === i ? -1 : i)} />`)}</div>
    ${C.reports.length > 4 && html`<div class="padded"><button class="btn sm ghost" onClick=${() => setAll(!all)}>${all ? "Show fewer" : `Show all ${C.reports.length}`}</button></div>`}<//>`;
}
