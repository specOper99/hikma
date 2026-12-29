/* Hikma dashboard · pages/health.js */
import { html, useState } from "../preact.js";
import { Box, Panel, Seg, Stat, StatsSoon, useJSON } from "../components.js";
import { DataList, Name, Rows } from "../list.js";
import { key, clock, dur, EV, I, loc, now, tstamp } from "../lib.js";
import { Wait } from "../messages.js";
import { CheckList, WebhooksPanel } from "./setup.js";

/* ---------------- health and activity pages ---------------- */
export const UPC = { 1: "s-up", 0: "s-down", 2: "s-off" };
export const UPW = { 1: "running", 0: "failed or not answering", 2: "turned off" };
export function Strip({ s, start, per }) {
  return html`<div class="strip" role="img" aria-label=${`${s.label}: ${s.availability == null ? "no data" : s.availability + "% available while on"}`}>
    ${s.strip.map((c, i) => html`<i key=${i} class=${c == null ? "s-none" : UPC[c]}
      title=${`${new Date((start + i * per * 60) * 1000).toLocaleString(loc(), { weekday: "short", hour: "2-digit", minute: "2-digit" })}: ${c == null
        ? "no data (computer or dashboard off)" : UPW[c]}`}></i>`)}</div>`;
}

export function MutePanel({ ui }) {
  const [M, reload] = useJSON("mute", [], 30000);
  const set = (hours) => ui.act("mute", "mute", { hours }).then(reload);
  return html`<${Panel} id="hl-mute" span=${6} title="Phone alerts" icon="bell"
      acts=${M?.until ? html`<span class="tag warn">muted until ${clock(M.until)}</span>` : html`<span class="tag ok">on</span>`}>
    <p class="pnote">Pause phone alerts during maintenance or benchmarks. The dashboard still shows every alert.</p>
    <div class="padded"><div class="days">
      ${[[1, "1 hour"], [4, "4 hours"], [12, "12 hours"], [24, "1 day"]].map(([h, t]) => html`<button class="btn sm" key=${h} disabled=${ui.busy.has("mute")}
        onClick=${() => set(h)}>Mute ${t}</button>`)}
      ${M?.until && html`<button class="btn sm primary" onClick=${() => set(0)}>Unmute</button>`}</div>
      ${M && Object.keys(M.keys).length > 0 && html`<${Rows} cls="flush">
        ${Object.entries(M.keys).map(([k, t]) => html`<div key=${k}><div class="nm"><b class="mono">${k}</b><small>muted until ${clock(t)}</small></div>
        <button class="btn sm ghost" onClick=${() => ui.act("mute", "mute", { key: k, hours: 0 }).then(reload)}>Unmute</button></div>`)}<//>`}
    </div><//>`;
}

/* What Hikma promises about itself, and how it stands: one line each, with a bar for the outage that is allowed */
const LEVEL = {
  answers: v => ["Hikma answers", `Goal: ${v.goal}% of the time the computer is on`,
    `${dur(v.down)} without an answer, ${dur(v.allowed)} allowed`],
  quick: v => ["Answers are quick", `Goal: ${v.goal}% within 0.3 seconds`, `${v.slow.toLocaleString(loc())} of ${v.reads.toLocaleString(loc())} took longer`],
  kept: v => ["Work goes on after a restart", "Goal: all downloads, tools and held jobs", `${v.kept} went on, ${v.lost} did not`],
  files: v => ["No data file is lost", "Goal: none", v.value ? v.names.join(", ") : "none was damaged beyond repair"] };
function LevelsPanel() {
  const [L, reload, err] = useJSON("levels", [], 60000);
  return html`<${Panel} id="hl-levels" span=${12} title="Service levels" icon="gauge">
    <p class="pnote">What Hikma promises about itself, measured over the last 30 days. Time when the computer was off does not count.</p>
    ${!L ? html`<${Wait} cls="quiet mx" err=${err} again=${reload} />` : html`<${Rows}>${L.levels.map(v => {
      const [name, goal, said] = LEVEL[v.id](v);
      return html`<div key=${v.id}><div class="nm"><b><span class=${"led " + (v.ok == null ? "off" : v.ok ? "ok" : "bad")}></span>${name}</b>
        <small>${goal}</small></div>
        <div class="end"><b class="mono">${v.value == null ? "–" : v.id === "files" ? v.value : v.value + "%"}</b>
          <small>${v.ok == null ? "not enough measured yet" : said}</small>
          ${v.ok === false && html`<span class="tag bad">goal missed</span>`}</div></div>`; })}<//>`}<//>`;
}

export function HealthPage({ S, ui }) {
  const [rng, setRng] = useState("24h");
  const [U, reloadU, uerr] = useJSON("uptime?range=" + rng, [rng], 60000);
  const [C, rerun, cerr] = useJSON("checks", [], 0);
  const [running, setRunning] = useState(false);
  const again = async () => { setRunning(true); await rerun(); setRunning(false); };
  return html`<div class="grid page">
    <div class="pagehead"><h1>Health</h1><p class="muted">Is everything working, and has it been? Checks run when you open this page.</p></div>
    ${!C ? html`<${StatsSoon} names=${["Checks passed", "Warnings", "Problems", "Overall"]} err=${cerr} />` : html`<div class="stats" data-span="12">
      <${Stat} k="Checks passed" v=${`${C.summary.ok} / ${C.items.length}`} sub=${"ran " + clock(C.t)} />
      <${Stat} k="Warnings" v=${C.summary.warn} sub=${C.summary.warn ? "worth a look" : "none"} />
      <${Stat} k="Problems" v=${C.summary.bad} sub=${C.summary.bad ? "need attention" : "none"} />
      <${Stat} k="Overall" v=${C.summary.bad ? "Attention" : C.summary.warn ? "Mostly fine" : "All good"}
        sub=${"checked " + C.items.length + " things"} /></div>`}
    <${Panel} id="hl-checks" span=${12} title="Checks" icon="circle-check"
      acts=${html`<button class="btn sm" aria-keyshortcuts=${key("r")} disabled=${running}
        onClick=${again}><${I} n="refresh-cw" />${running ? "Checking…" : "Run again"}</button>`}>
      <div class=${C || cerr ? "" : "roomy"}><${CheckList} id="checks" label="Checks" items=${C && C.items} error=${cerr}
        retry=${again} words=${{ ok: "passed", warn: "warning", bad: "problem" }} /></div>
      ${C?.items.some(x => x.group === "Strix Halo tuning")
        && html`<p class="pnote"><a class="doclink" href="guide.html?doc=strix-halo" target="_blank"
        rel="noopener noreferrer">Why the Strix Halo settings, with sources</a></p>`}
    <//>
    <${Panel} id="hl-up" span=${12} title="Uptime" icon="activity"
      acts=${html`<${Seg} label="Range" value=${rng} onChange=${setRng} options=${[["24h", "24 hours"], ["7d", "7 days"]]} />`}>
      <div class="legend pad"><span><i class="s-up"></i>running</span><span><i class="s-down"></i>failed or not answering</span>
        <span><i class="s-off"></i>turned off</span><span><i class="s-none"></i>no data (computer off)</span></div>
      ${!U ? html`<${Wait} cls="quiet mx" err=${uerr} again=${reloadU} />` : html`<div class="uptable">${U.services.map(s => html`<div class="ur" key=${s.name}>
        <div class="nm"><b>${s.label}</b>
          <small>${s.availability == null ? (s.minutes.off ? "turned off the whole time" : "no data yet") : `${s.availability}% while on`}
          ${s.incidents.length ? ` · ${s.incidents.length} outage${s.incidents.length > 1 ? "s" : ""}` : ""}</small></div>
        <${Strip} s=${s} start=${U.start} per=${U.bucket_minutes} /></div>`)}
        <div class="ur axis"><div></div><div class="ax"><span>${rng === "24h" ? "24 h ago" : "7 days ago"}</span><span>now</span></div></div></div>
        ${U.services.some(s => s.incidents.length) && html`<div class="side-sub pad">Outages</div>
          <${DataList} id="outages" label="Outages" items=${U.services.flatMap(s => s.incidents.map(i => ({ ...i, label: s.label })))} sort="-start" size=${25}
            rowKey=${i => i.label + i.start} rowName=${i => i.label} cols=${[
            { id: "name", label: "Service", main: true, get: i => i.label,
              cell: i => html`<${Name} pre=${html`<span class="led bad"></span>`} b=${i.label} />` },
            { id: "start", label: "Began", num: true, get: i => i.start, cell: i => tstamp(i.start) },
            { id: "length", label: "Lasted", num: true, get: i => i.end - i.start, cell: i => dur(i.end - i.start) }]}
          filters=${[{ id: "service", label: "Service", get: i => i.label }]} />`}
        ${U.first > U.start && html`<p class="pnote">Recording began ${new Date(U.first * 1000).toLocaleString(loc(),
          { dateStyle: "medium", timeStyle: "short" })}, so earlier times show no data.</p>`}`}
    <//>
    <${LevelsPanel} />
    <div class="duo"><div class="col"><${MutePanel} ui=${ui} /><${WebhooksPanel} S=${S} ui=${ui} /></div>
      <div class="col"><${BackupPanel} S=${S} ui=${ui} /></div></div>
  </div>`;
}

export function BackupPanel(props) {
  return props.S.me?.role === "admin" ? html`<${BackupBox} ...${props} />` : null;  // backups hold secrets
}

const PART_TEXT = { "settings.json": "Settings", "schedule.json": "Schedule", "notify.json": "Phone alerts", "webhooks.json": "Webhooks",
  "templates.json": "Create templates", "model-notes.json": "Model notes" };
function BackupBox({ ui }) {
  const [saved, reloadSaved] = useJSON("backups", [], 0);
  const [file, setFile] = useState(null), [parts, setParts] = useState(["settings.json", "schedule.json"]);
  const pick = async (e) => {
    const f = e.currentTarget.files[0]; if (!f) return;
    try {
      const b = JSON.parse(await f.text());
      if (!["hikma-backup", "aictl-backup"].includes(b.kind)) throw new Error("not a dashboard backup");
      setFile({ name: f.name, b });
    }
    catch (x) { ui.say("Can't use that file: " + x.message, true); }
    e.currentTarget.value = "";
  };
  const restore = () => ui.act("restore", "restore", { backup: file.b, parts }, { title: "Restore these settings?",
    text: `From ${file.name} (made ${new Date(file.b.created * 1000).toLocaleString(loc())}): ${parts.join(", ")}. The current files are kept as *.before-restore.`, yes: "Restore", danger: true }).then(() => setFile(null));
  const tog = (p) => setParts(x => x.includes(p) ? x.filter(y => y !== p) : [...x, p]);
  return html`<${Panel} id="hl-backup" span=${6} title="Backup" icon="download">
    <p class="pnote">Settings, schedule, alerts, webhooks, templates and model notes, plus copies of the settings file and the chat server's model list. Backups contain private addresses, so keep them safe.</p>
    <div class="padded">
      <div class="days"><button class="btn sm primary" disabled=${ui.busy.has("backup")}
        onClick=${() => ui.act("backup", "backup-now", {}).then(reloadSaved)}>Back up now</button><a class="btn sm" href="/api/backup" download>
        <${I} n="download" />Download backup</a>
        <label class="btn sm"><${I} n="file-text" />Restore from file…<input type="file" accept="application/json,.json" class="hidden-file"
          onChange=${pick} /></label></div>
      ${file && html`<div class="restore"><b>${file.name}</b>
        <div class="days">${Object.keys(PART_TEXT).filter(p => file.b.files?.[p]).map(p => html`<label class="chk" key=${p}>
          <input type="checkbox" checked=${parts.includes(p)} onChange=${() => tog(p)} />${PART_TEXT[p]}</label>`)}</div>
        <div class="jc-acts"><button class="btn sm ghost" onClick=${() => setFile(null)}>Cancel</button>
          <button class="btn sm primary" disabled=${!parts.length} onClick=${restore}>Restore</button></div></div>`}
      ${saved?.length > 0 && html`<div class="side-sub">Saved on the server</div>
        <${DataList} id="backups" label="Backups" cls="flush" items=${saved} sort="-time" size=${25} rowKey=${b => b.name} rowName=${b => b.name} cols=${[
          { id: "time", label: "Saved", main: true, get: b => b.t,
            cell: b => html`<b>${new Date(b.t * 1000).toLocaleString(loc(), { dateStyle: "medium", timeStyle: "short" })}</b>` }]}
          acts=${b => [{ label: "Download", icon: "download", href: "/api/backup?name=" + encodeURIComponent(b.name), download: b.name }]} />`}
      <small class="muted">To do this every week, add "Back up Hikma's settings" on the <a href="#schedule">Schedule</a> page.</small>
    </div><//>`;
}

export const KINDS = { action: "Actions", mode: "Mode changes", job: "Jobs started", job_done: "Jobs finished", job_failed: "Jobs failed", alert: "Alerts",
  error: "Errors", service: "Services", model: "Models", newer: "Newer models", ask: "Questions from tools" };
const SPANS = [["day", "Last day", 1], ["week", "Last week", 7], ["month", "Last month", 30]];
const srcOf = (e) => e.source === "detected" ? "noticed by the dashboard" : e.source.startsWith("schedule") ? "schedule" : e.source.startsWith("dashboard")
  ? e.source.replace(/^dashboard \((.*)\)$/, "$1") : e.source;
function saveCsv(list) {
  const esc = (v) => `"${String(v).replace(/"/g, '""').replace(/^([=+\-@])/, "'$1")}"`;  // a spreadsheet must not read a text as a formula
  const lines = [["time", "kind", "source", "text"], ...list.map(e => [new Date(e.t * 1000).toISOString(), e.kind, e.source, e.text])];
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([lines.map(r => r.map(esc).join(",")).join("\n")], { type: "text/csv" }));
  a.download = `hikma-activity-${new Date().toISOString().slice(0, 10)}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
export function ActivityPage() {
  const [E, reload, err] = useJSON("events?n=3000", [], 15000);
  return html`<div class="grid page">
    <div class="pagehead"><h1>Activity</h1>
      <p class="muted">Who changed what, and what happened on its own.${E
      ? ` ${E.length.toLocaleString(loc())} entries so far; the newest 3,000 are kept.` : ""}</p></div>
    <${Box} at="health-1" cls="padtop">
      <${DataList} id="events" label="Activity" always items=${E && E.map((e, i) => ({ ...e, i }))} error=${err} retry=${reload} sort="-time" size=${100}
        rowKey=${e => e.t + e.text + e.i} rowName=${e => e.text} cols=${[
          { id: "time", label: "Time", get: e => e.t, cell: e => html`<time class="num sm" title=${new Date(e.t * 1000).toLocaleString(loc())}>
            ${new Date(e.t * 1000).toLocaleString(loc(), { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}</time>` },
          { id: "what", label: "What happened", main: true, get: e => e.text, cell: e => {
            const [cls, icon] = EV[e.kind] || ["", "info"];
            return html`<span class="lcell"><${I} n=${icon} c=${cls} /><span>${e.text}</span></span>`;
          } },
          { id: "kind", label: "Kind", get: e => KINDS[e.kind] || e.kind, cell: e => html`<span class="sm">${KINDS[e.kind] || e.kind}</span>` },
          { id: "who", label: "By", get: srcOf, cell: e => html`<span class="sm muted" translate=${/\(/.test(e.source) ? "no" : null}>${srcOf(e)}</span>` }]}
        filters=${[{ id: "kind", label: "Kind", get: e => e.kind, name: k => KINDS[k] || k }, { id: "who", label: "By", get: srcOf },
          { id: "when", label: "When", few: 0, options: SPANS.map(s => s.slice(0, 2)),
            get: e => SPANS.filter(s => now() - e.t < s[2] * 86400).map(s => s[0]) }]}
        tools=${shown => html`<button type="button" class="btn sm" onClick=${() => saveCsv(shown)} disabled=${!shown.length}>
          <${I} n="download" />Export CSV</button>`} />
    <//>
  </div>`;
}
