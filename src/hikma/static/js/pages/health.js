/* Hikma dashboard · pages/health.js */
import { html, useState } from "../preact.js";
import { Panel, Seg, Stat, useJSON } from "../components.js";
import { clock, dur, EV, I, loc } from "../lib.js";
import { WebhooksPanel } from "./setup.js";

/* ---------------- health and activity pages ---------------- */
export const UPC = { 1: "s-up", 0: "s-down", 2: "s-off" };
export const UPW = { 1: "running", 0: "failed or not answering", 2: "turned off" };
export function Strip({ s, start, per }) {
  return html`<div class="strip" role="img" aria-label=${`${s.label}: ${s.availability == null ? "no data" : s.availability + "% available while on"}`}>
    ${s.strip.map((c, i) => html`<i key=${i} class=${c == null ? "s-none" : UPC[c]}
      title=${`${new Date((start + i * per * 60) * 1000).toLocaleString(loc(), { weekday: "short", hour: "2-digit", minute: "2-digit" })}: ${c == null ? "no data (computer or dashboard off)" : UPW[c]}`}></i>`)}</div>`;
}

export function MutePanel({ ui }) {
  const [M, reload] = useJSON("mute", [], 30000);
  const set = (hours) => ui.act("mute", "mute", { hours }).then(reload);
  return html`<${Panel} id="hl-mute" span=${6} title="Phone alerts" icon="bell"
      acts=${M?.until ? html`<span class="tag warn">muted until ${clock(M.until)}</span>` : html`<span class="tag ok">on</span>`}>
    <p class="pnote">Pause phone alerts during maintenance or benchmarks. The dashboard still shows every alert.</p>
    <div class="padded"><div class="days">
      ${[[1, "1 hour"], [4, "4 hours"], [12, "12 hours"], [24, "1 day"]].map(([h, t]) => html`<button class="btn sm" key=${h} disabled=${ui.busy.has("mute")} onClick=${() => set(h)}>Mute ${t}</button>`)}
      ${M?.until && html`<button class="btn sm primary" onClick=${() => set(0)}>Unmute</button>`}</div>
      ${M && Object.keys(M.keys).length > 0 && html`<div class="rows flush">${Object.entries(M.keys).map(([k, t]) => html`<div key=${k}><div class="nm"><b class="mono">${k}</b><small>muted until ${clock(t)}</small></div>
        <button class="btn sm ghost" onClick=${() => ui.act("mute", "mute", { key: k, hours: 0 }).then(reload)}>Unmute</button></div>`)}</div>`}
    </div><//>`;
}

export function HealthPage({ S, ui }) {
  const [rng, setRng] = useState("24h");
  const [U] = useJSON("uptime?range=" + rng, [rng], 60000);
  const [C, rerun] = useJSON("checks", [], 0);
  const [running, setRunning] = useState(false);
  const again = async () => { setRunning(true); await rerun(); setRunning(false); };
  const groups = C ? [...new Set(C.items.map(x => x.group))] : [];
  return html`<div class="grid page">
    <div class="pagehead"><h1>Health</h1><p class="muted">Is everything working, and has it been? Checks run when you open this page.</p></div>
    ${C && html`<div class="stats" data-span="12">
      <${Stat} k="Checks passed" v=${`${C.summary.ok} / ${C.items.length}`} sub=${"ran " + clock(C.t)} />
      <${Stat} k="Warnings" v=${C.summary.warn} sub=${C.summary.warn ? "worth a look" : "none"} />
      <${Stat} k="Problems" v=${C.summary.bad} sub=${C.summary.bad ? "need attention" : "none"} />
      <${Stat} k="Overall" v=${C.summary.bad ? "Attention" : C.summary.warn ? "Mostly fine" : "All good"} sub=${"checked " + C.items.length + " things"} />
    </div>`}
    <${Panel} id="hl-checks" span=${12} title="Checks" icon="circle-check" acts=${html`<button class="btn sm" disabled=${running} onClick=${again}><${I} n="refresh-cw" />${running ? "Checking…" : "Run again"}</button>`}>
      ${!C ? html`<div class="quiet mx">Running checks…</div>` : html`<div class="checkgrid">${groups.map(g => html`<div class="cg" key=${g}><div class="side-sub">${g}</div>
        ${C.items.filter(x => x.group === g).map(x => html`<div class=${"chk-row " + (x.ok === true ? "ok" : x.ok === false ? "bad" : "warn")} key=${x.name}>
          <svg class="i" width="16" height="16" aria-label=${x.ok === true ? "passed" : x.ok === false ? "problem" : "warning"}><use href=${"/static/icons.svg?v=10#" + (x.ok === true ? "circle-check" : x.ok === false ? "circle-x" : "triangle-alert")} /></svg>
          <div><b>${x.name}</b><small>${x.detail}</small>${x.ok !== true && x.fix && html`<small class="fix">${x.fix}</small>`}</div></div>`)}
          ${g === "Strix Halo tuning" && html`<a class="doclink" href="/docs/strix-halo.md" target="_blank" rel="noopener noreferrer">Why these settings, with sources</a>`}</div>`)}</div>`}
    <//>
    <${Panel} id="hl-up" span=${12} title="Uptime" icon="activity" acts=${html`<${Seg} label="Range" value=${rng} onChange=${setRng} options=${[["24h", "24 hours"], ["7d", "7 days"]]} />`}>
      <div class="legend pad"><span><i class="s-up"></i>running</span><span><i class="s-down"></i>failed or not answering</span><span><i class="s-off"></i>turned off</span><span><i class="s-none"></i>no data (computer off)</span></div>
      ${!U ? html`<div class="quiet mx">Loading…</div>` : html`<div class="uptable">${U.services.map(s => html`<div class="ur" key=${s.name}>
        <div class="nm"><b>${s.label}</b><small>${s.availability == null ? (s.minutes.off ? "turned off the whole time" : "no data yet") : `${s.availability}% while on`}${s.incidents.length ? ` · ${s.incidents.length} outage${s.incidents.length > 1 ? "s" : ""}` : ""}</small></div>
        <${Strip} s=${s} start=${U.start} per=${U.bucket_minutes} /></div>`)}
        <div class="ur axis"><div></div><div class="ax"><span>${rng === "24h" ? "24 h ago" : "7 days ago"}</span><span>now</span></div></div></div>
        ${U.services.some(s => s.incidents.length) && html`<div class="side-sub pad">Outages</div><div class="rows">${U.services.flatMap(s => s.incidents.map(i => ({ ...i, label: s.label })))
          .sort((a, b) => b.start - a.start).slice(0, 12).map(i => html`<div key=${i.label + i.start}><span class="led bad"></span>
          <div class="nm"><b>${i.label}</b><small>${new Date(i.start * 1000).toLocaleString(loc(), { weekday: "short", hour: "2-digit", minute: "2-digit" })} · ${dur(i.end - i.start)}</small></div></div>`)}</div>`}
        ${U.first > U.start && html`<p class="pnote">Recording began ${new Date(U.first * 1000).toLocaleString(loc(), { dateStyle: "medium", timeStyle: "short" })}, so earlier times show no data.</p>`}`}
    <//>
    <div class="duo"><div class="col"><${MutePanel} ui=${ui} /><${WebhooksPanel} S=${S} ui=${ui} /></div><div class="col"><${BackupPanel} S=${S} ui=${ui} /></div></div>
  </div>`;
}

export function BackupPanel(props) {
  return props.S.me?.role === "admin" ? html`<${BackupBox} ...${props} />` : null;  // backups hold secrets
}

const PART_TEXT = { "settings.json": "Settings", "schedule.json": "Schedule", "notify.json": "Phone alerts", "webhooks.json": "Webhooks", "templates.json": "Create templates" };
function BackupBox({ ui }) {
  const [saved, reloadSaved] = useJSON("backups", [], 0);
  const [file, setFile] = useState(null), [parts, setParts] = useState(["settings.json", "schedule.json"]);
  const pick = async (e) => {
    const f = e.currentTarget.files[0]; if (!f) return;
    try { const b = JSON.parse(await f.text()); if (!["hikma-backup", "aictl-backup"].includes(b.kind)) throw new Error("not a dashboard backup"); setFile({ name: f.name, b }); }
    catch (x) { ui.toast("Can't use that file: " + x.message, true); }
    e.currentTarget.value = "";
  };
  const restore = () => ui.act("restore", "restore", { backup: file.b, parts }, { title: "Restore these settings?",
    text: `From ${file.name} (made ${new Date(file.b.created * 1000).toLocaleString(loc())}): ${parts.join(", ")}. The current files are kept as *.before-restore.`, yes: "Restore", danger: true }).then(() => setFile(null));
  const tog = (p) => setParts(x => x.includes(p) ? x.filter(y => y !== p) : [...x, p]);
  return html`<${Panel} id="hl-backup" span=${6} title="Backup" icon="download">
    <p class="pnote">Settings, schedule, alerts, webhooks and templates, plus a copy of the chat server's model list. Backups contain private addresses, so keep them safe.</p>
    <div class="padded">
      <div class="days"><button class="btn sm primary" disabled=${ui.busy.has("backup")} onClick=${() => ui.act("backup", "backup-now", {}).then(reloadSaved)}>Back up now</button><a class="btn sm" href="/api/backup" download><${I} n="download" />Download backup</a>
        <label class="btn sm"><${I} n="file-text" />Restore from file…<input type="file" accept="application/json,.json" class="hidden-file" onChange=${pick} /></label></div>
      ${file && html`<div class="restore"><b>${file.name}</b>
        <div class="days">${Object.keys(PART_TEXT).filter(p => file.b.files?.[p]).map(p => html`<label class="chk" key=${p}><input type="checkbox" checked=${parts.includes(p)} onChange=${() => tog(p)} />${PART_TEXT[p]}</label>`)}</div>
        <div class="jc-acts"><button class="btn sm ghost" onClick=${() => setFile(null)}>Cancel</button><button class="btn sm primary" disabled=${!parts.length} onClick=${restore}>Restore</button></div></div>`}
      ${saved?.length > 0 && html`<div class="side-sub">Saved on the server</div><div class="rows flush">${saved.slice(0, 5).map(b => html`<div key=${b.name}><div class="nm"><b>${new Date(b.t * 1000).toLocaleString(loc(), { dateStyle: "medium", timeStyle: "short" })}</b></div>
        <a class="btn sm ghost" href=${"/api/backup?name=" + encodeURIComponent(b.name)} download><${I} n="download" />Download</a></div>`)}</div>`}
      <small class="muted">To do this every week, add "Back up Hikma's settings" on the <a href="#schedule">Schedule</a> page.</small>
    </div><//>`;
}

export const KINDS = { action: "Actions", mode: "Mode changes", job: "Jobs started", job_done: "Jobs finished", job_failed: "Jobs failed", alert: "Alerts", error: "Errors", service: "Services", model: "Models", newer: "Newer models", ask: "Questions from tools" };
export function ActivityPage() {
  const [E] = useJSON("events?n=3000", [], 15000);
  const [kind, setKind] = useState("all"), [src, setSrc] = useState("all"), [q, setQ] = useState(""), [lim, setLim] = useState(200);
  if (!E) return html`<div class="pagemsg">Loading…</div>`;
  const srcOf = (e) => e.source === "detected" ? "noticed by the dashboard" : e.source.startsWith("schedule") ? "schedule" : e.source.startsWith("dashboard") ? e.source.replace(/^dashboard \((.*)\)$/, "$1") : e.source;
  const sources = [...new Set(E.map(srcOf))].sort();
  const kinds = [...new Set(E.map(e => e.kind))];
  const list = E.filter(e => (kind === "all" || e.kind === kind) && (src === "all" || srcOf(e) === src) && (!q || e.text.toLowerCase().includes(q.toLowerCase())));
  const csv = () => {
    const esc = (v) => `"${String(v).replace(/"/g, '""')}"`;
    const rows = [["time", "kind", "source", "text"], ...list.map(e => [new Date(e.t * 1000).toISOString(), e.kind, e.source, e.text])];
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([rows.map(r => r.map(esc).join(",")).join("\n")], { type: "text/csv" }));
    a.download = `ai-server-activity-${new Date().toISOString().slice(0, 10)}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  let day = null;
  return html`<div class="grid page">
    <div class="pagehead"><h1>Activity</h1><p class="muted">Who changed what, and what happened on its own. ${E.length.toLocaleString(loc())} entries so far; the newest 3,000 are kept.</p></div>
    <section class="panel" data-span="12">
      <div class="filters">
        <label class="field"><span>Kind</span><select class="sel" value=${kind} onChange=${e => setKind(e.currentTarget.value)}><option value="all">Everything</option>
          ${kinds.map(k => html`<option value=${k}>${KINDS[k] || k} (${E.filter(e => e.kind === k).length})</option>`)}</select></label>
        <label class="field"><span>By</span><select class="sel" value=${src} onChange=${e => setSrc(e.currentTarget.value)}><option value="all">Anyone</option>
          ${sources.map(s => html`<option value=${s}>${s}</option>`)}</select></label>
        <label class="field grow"><span>Containing</span><div class="inp-i"><${I} n="search" /><input class="inp" value=${q} onInput=${e => setQ(e.currentTarget.value)} placeholder="model name, service, error…" /></div></label>
        <button class="btn end-f" onClick=${csv} disabled=${!list.length}><${I} n="download" />Export CSV</button>
      </div>
      <div class="feed big">${list.slice(0, lim).map(e => {
        const d = new Date(e.t * 1000).toLocaleDateString(loc(), { weekday: "long", month: "short", day: "numeric" });
        const head = d !== day ? (day = d, html`<div class="dayhead">${d}</div>`) : null;
        const [cls, icon] = EV[e.kind] || ["", "info"];
        return html`${head}<div class="ev" key=${e.t + e.text}><time title=${new Date(e.t * 1000).toLocaleString(loc())}>${clock(e.t)}</time>
          <svg class=${"i " + cls} width="16" height="16" aria-hidden="true"><use href=${"/static/icons.svg?v=10#" + icon} /></svg>
          <div>${e.text}<small>${srcOf(e)} · ${KINDS[e.kind] || e.kind}</small></div></div>`;
      })}
      ${!list.length && html`<div class="quiet mx">Nothing matches.</div>`}</div>
      ${list.length > lim && html`<div class="padded"><button class="btn" onClick=${() => setLim(lim + 300)}>Show more (${list.length - lim} left)</button></div>`}
    </section>
  </div>`;
}
