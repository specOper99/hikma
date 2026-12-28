/* Hikma dashboard · pages/crashes.js: sudden stops and what led to them */
import { html, useState } from "../preact.js";
import { Panel, useJSON } from "../components.js";
import { DataList, Name } from "../list.js";
import { dur, loc } from "../lib.js";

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
    <svg viewBox="0 0 200 40" preserveAspectRatio="none" role="img"
      aria-label=${`${label} in the ${dur(t1 - t0)} before the stop: between ${f(lo)} and ${f(hi)}, last ${f(last)}`}>
      <polyline points=${xy} fill="none" stroke="var(--accent)" stroke-width="2" vector-effect="non-scaling-stroke" /></svg>
    <small>${f(lo)} to ${f(hi)}</small></figure>`;
}

function Stop({ r }) {
  const x = r.last;
  return html`<div class="stop-b">
      <p><b>What to do:</b> ${r.verdict.advice}</p>
      ${r.samples.length > 1 ? html`<div class="sparks"><${Spark} label="Power" unit=" W" rows=${r.samples} k="watts" />
        <${Spark} label="GPU busy" unit="%" rows=${r.samples} k="gpu" max=${100} />
          <${Spark} label="GPU temperature" unit="°C" rows=${r.samples} k="gpu_c" max=${100} />
            <${Spark} label="Free memory" unit=" GiB" rows=${r.samples} k="free_gib" /></div>`
        : html`<p class="muted">No readings from the minutes before: the recorder was not running yet.</p>`}
      <dl class="facts"><div><dt>Kernel</dt><dd class="mono">${r.kernel || "unknown"}</dd></div>
        <div><dt>Reset reason</dt><dd>${r.reasons.length ? r.reasons.join("; ") : "none logged"}</dd></div>
        ${x && x.model !== undefined && html`<div><dt>Running</dt>
          <dd>${[x.model || "no chat model", x.job ? "a ComfyUI job" : null].filter(Boolean).join(" and ")}</dd></div>`}</dl>
      ${r.log.length > 0 && html`<details><summary>Last log lines</summary><pre class="code stoplog">${r.log.join("\n")}</pre></details>`}</div>`;
}

export function CrashPanel({ S }) {
  const allowed = ["operator", "admin"].includes(S.me?.role);
  return allowed ? html`<${Crashes} />` : null;  // the report quotes the system log
}
function Crashes() {
  const [C] = useJSON("crashes", [], 0);
  const [open, setOpen] = useState(null);
  if (!C?.reports?.length) return null;
  return html`<${Panel} id="h-crash" span=${12} title="Sudden stops" icon="triangle-alert"
    acts=${html`<span class="tag bad">${C.reports.length} in ${C.starts} runs</span>`}>
    <p class="pnote">${C.pattern || "The computer stopped once without shutting down."} Hikma saves a reading every few seconds, so the moments before a stop are kept.</p>
    <${DataList} id="stops" label="Sudden stops" items=${C.reports} sort="-time" size=${25} rowKey=${r => r.id} rowName=${r => when(r.ended)}
      under=${r => open === r.id && html`<${Stop} r=${r} />`} cols=${[
        { id: "time", label: "Stopped", main: true, get: r => r.ended, text: r => when(r.ended), cell: r => html`<${Name} b=${when(r.ended)} />` },
        { id: "cause", label: "Likely cause", get: r => r.verdict.title, cell: r => html`<span class="tag ${r.verdict.cause === "cut" ? "warn" : "bad"}">
          ${r.verdict.title}</span>` },
        { id: "ran", label: "Ran for", num: true, get: r => r.ran, cell: r => dur(r.ran) },
        { id: "off", label: "Off for", num: true, get: r => Math.max(0, r.off), cell: r => dur(Math.max(0, r.off)) }]}
      filters=${[{ id: "cause", label: "Likely cause", get: r => r.verdict.title }]}
      acts=${r => [{ label: "Details", icon: open === r.id ? "chevron-up" : "chevron-down", open: open === r.id, run: () => setOpen(open === r.id ? null : r.id)
        }]} /><//>`;
}
