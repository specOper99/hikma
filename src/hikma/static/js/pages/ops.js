/* Hikma dashboard · pages/ops.js */
import { html, useState, useEffect, useRef } from "../preact.js";
import { NumberInput, Panel, Seg, Stat, TextModal, Toggle, bar, useJSON } from "../components.js";
import { ago, api, cap, GB, GiB, I, loc, MB, mname, now, rate, tstamp, uptime } from "../lib.js";
import { CrashPanel } from "./crashes.js";
import { PowerPanel } from "./power.js";

/* ---------------- ops pages: processes, hardware, logs, schedule ---------------- */
export function ProcessesPage({ S, ui }) {
  const [tab, setTab] = useState("proc"), [sort, setSort] = useState("cpu"), [q, setQ] = useState(""), [mine, setMine] = useState(false), [modal, setModal] = useState(null);
  const [P, reloadP, perr] = useJSON("processes", [], tab === "proc" ? 3000 : 0);
  const [C, reloadC] = useJSON("containers", [], tab === "ctr" ? 6000 : 0);
  const [N] = useJSON("ports", [], 0);
  const stop = async (p, sig) => {
    await ui.act("pid:" + p.pid, "proc-signal", { pid: p.pid, name: p.name, signal: sig }, {
      title: `${sig === "kill" ? "Force-stop" : "Stop"} ${p.label || p.name}?`,
      text: `${p.cmd.slice(0, 160)}\n\n${sig === "kill" ? "The program is killed at once and can't save anything." : "The program is asked to close cleanly."} If a service manages it, the service may start it again.`,
      yes: sig === "kill" ? "Force stop" : "Stop", danger: true });
    reloadP();
  };
  const ctr = async (c, action) => {
    await ui.act("ctr:" + c.name, "container", { name: c.name, action }, action === "start" ? null :
      { title: `${cap(action)} container ${c.name}?`, text: c.name === "open-webui" ? "People using Open WebUI lose their connection until it's back." : `${c.image}`, yes: cap(action), danger: action === "stop" });
    reloadC();
  };
  const list = P ? (sort === "cpu" ? P.items : P.by_mem).filter(p => (!mine || p.own) && (!q || (p.name + " " + p.cmd + " " + (p.label || "")).toLowerCase().includes(q.toLowerCase()))) : [];
  return html`<div class="grid page">
    <div class="pagehead"><h1>Processes</h1><p class="muted">Programs, containers and network ports on this server.</p></div>
    ${P && html`<div class="stats" data-span="12">
      <${Stat} k="Processes" v=${P.totals.count} sub=${`${P.totals.threads.toLocaleString(loc())} threads`} />
      <${Stat} k="CPU in use" v=${Math.round(P.totals.cpu / P.totals.cpus) + "%"} sub=${`of ${P.totals.cpus} threads`} />
      <${Stat} k="Load average" v=${P.totals.load[0].toFixed(2)} sub=${`5 min ${P.totals.load[1].toFixed(2)} · 15 min ${P.totals.load[2].toFixed(2)}`} />
      <${Stat} k="Containers" v=${C ? C.items.filter(c => c.state === "running").length + " running" : "…"} sub=${C ? `${C.items.length} in all` : ""} />
    </div>`}
    <section class="panel" data-span="12">
      <div class="ph"><${Seg} label="View" value=${tab} onChange=${setTab} options=${[["proc", "Processes"], ["ctr", "Containers"], ["ports", "Network ports"]]} />
        <div class="acts">${tab === "proc" && html`
          <div class="inp-i sm-s"><${I} n="search" /><input class="inp" placeholder="Filter" value=${q} onInput=${e => setQ(e.currentTarget.value)} aria-label="Filter processes" /></div>
          <${Seg} label="Sort" value=${sort} onChange=${setSort} options=${[["cpu", "CPU"], ["mem", "Memory"]]} />
          <label class="chk"><input type="checkbox" checked=${mine} onChange=${() => setMine(!mine)} />Mine only</label>`}</div></div>
      ${tab === "proc" && (!P ? html`<div class="quiet mx">${perr || "Loading…"}</div>` : html`<div class="table proc">
        <div class="tr th"><span>Program</span><span>User</span><span>CPU</span><span>Memory</span><span>PID</span><span></span></div>
        ${list.slice(0, 60).map(p => html`<div class="tr" key=${p.pid}>
          <span class="nm"><b>${p.label ? html`${p.label} <small class="mono">${p.name}</small>` : p.name}</b><small class="mono" translate="no" title=${p.cmd}>${p.cmd}</small></span>
          <span class="mono sm muted">${p.user}</span>
          <span class="num">${bar(Math.min(100, p.cpu / 4))}${p.cpu.toFixed(1)}%</span>
          <span class="num">${MB(p.rss)}</span>
          <span class="num muted">${p.pid}</span>
          <span class="end">${p.own && !p.protected ? html`
            <button class="btn sm icon ghost" title="Stop (ask it to close)" aria-label=${"Stop " + p.name} disabled=${ui.busy.has("pid:" + p.pid)} onClick=${() => stop(p, "term")}><${I} n="square" /></button>
            <button class="btn sm icon ghost danger" title="Force stop" aria-label=${"Force stop " + p.name} disabled=${ui.busy.has("pid:" + p.pid)} onClick=${() => stop(p, "kill")}><${I} n="octagon-x" /></button>`
            : html`<span class="muted sm" title=${p.own ? "Needed by the desktop, Docker or the network" : "Runs as " + p.user + "; manage it through its service"}>${p.own ? "protected" : "system"}</span>`}</span>
        </div>`)}
        ${list.length === 0 && html`<div class="tr"><span class="muted">Nothing matches.</span></div>`}
      </div>`)}
      ${tab === "ctr" && (!C ? html`<div class="quiet mx">Loading…</div>` : C.error ? html`<p class="pnote bad-t">${C.error}</p>` : html`<div class="table ctr">
        <div class="tr th"><span>Container</span><span>Status</span><span>CPU</span><span>Memory</span><span></span></div>
        ${C.items.map(c => html`<div class="tr" key=${c.id}>
          <span class="nm"><b>${c.name}${c.managed && html` <span class="tag">service</span>`}</b><small class="mono">${c.image}${c.ports ? " · " + c.ports : ""}</small></span>
          <span><span class="tag ${c.state === "running" ? (/unhealthy/.test(c.status) ? "warn" : "ok") : ""}">${c.state}</span><small class="muted sm"> ${c.status}</small></span>
          <span class="num">${c.cpu || "–"}</span><span class="num">${c.mem || "–"}</span>
          <span class="end">
            <button class="btn sm icon ghost" title="Logs" aria-label=${"Logs of " + c.name} onClick=${() => setModal({ title: "Logs · " + c.name, load: () => api("container-logs?name=" + encodeURIComponent(c.name) + "&n=300").then(d => d.text) })}><${I} n="file-text" /></button>
            ${c.state === "running" ? html`
              <button class="btn sm icon ghost" title="Restart" aria-label=${"Restart " + c.name} disabled=${ui.busy.has("ctr:" + c.name)} onClick=${() => ctr(c, "restart")}><${I} n="rotate-cw" /></button>
              <button class="btn sm icon ghost danger" title="Stop" aria-label=${"Stop " + c.name} disabled=${ui.busy.has("ctr:" + c.name)} onClick=${() => ctr(c, "stop")}><${I} n="square" /></button>`
            : html`<button class="btn sm icon ghost" title="Start" aria-label=${"Start " + c.name} disabled=${ui.busy.has("ctr:" + c.name)} onClick=${() => ctr(c, "start")}><${I} n="play" /></button>`}
          </span></div>`)}</div>`)}
      ${tab === "ports" && (!N ? html`<div class="quiet mx">Loading…</div>` : html`
        <p class="pnote">Who can reach each port. "Your tailnet" means only your own Tailscale devices; "every network" includes the Wi-Fi or LAN you are on.</p>
        <div class="table ports"><div class="tr th"><span>Port</span><span>What</span><span>Reachable from</span><span>Program</span></div>
        ${N.map(x => html`<div class="tr" key=${x.proto + x.port + x.scope}>
          <span class="num left mono">${x.port}<small class="muted"> ${x.proto}</small></span><span>${x.name || html`<span class="muted">unknown</span>`}</span>
          <span><span class="tag ${x.scope === "every network" ? "warn" : x.scope === "your tailnet" ? "acc" : ""}">${x.scope}</span></span>
          <span class="mono sm muted">${x.process || "system"}</span></div>`)}</div>`)}
    </section>
    ${modal && html`<${TextModal} ...${modal} onClose=${() => setModal(null)} />`}
  </div>`;
}

export function HardwarePage({ S, ui }) {
  const [H] = useJSON("hardware", [], 4000);
  if (!H) return html`<div class="pagemsg">Loading…</div>`;
  const temps = H.sensors.filter(x => x.temp != null), power = H.sensors.find(x => x.watts != null);
  const g = S.machine.gpu || {};
  return html`<div class="grid page">
    <div class="pagehead"><h1>Hardware</h1><p class="muted">${[H.bios.sys_vendor, H.bios.product_name].filter(Boolean).join(" ")} · BIOS ${H.bios.bios_version || "?"} (${H.bios.bios_date || "?"})</p></div>
    <div class="stats" data-span="12">
      <${Stat} k="Up for" v=${uptime(H.uptime)} sub=${"since " + tstamp(now() - H.uptime)} />
      <${Stat} k="CPU" v=${(H.cpu.mhz / 1000).toFixed(2) + " GHz"} sub=${`${H.cpu.cores} threads · peak ${(H.cpu.mhz_max / 1000).toFixed(2)} GHz`} />
      <${Stat} k="Memory free" v=${GiB(H.mem.available) + " GiB"} sub=${`of ${GiB(H.mem.total)} GiB`} />
      <${Stat} k="GPU busy" v=${(g.busy ?? "–") + "%"} sub=${`${GiB(g.mem_used || 0)} GiB used · whole chip ${g.power ?? power?.watts ?? "–"} W`} />
    </div>
    <${CrashPanel} S=${S} />
    <${PowerPanel} S=${S} ui=${ui} />
    <div class="duo"><div class="col">
      <${Panel} id="h-temp" span=${6} title="Temperatures" icon="thermometer">
        <div class="rows">${temps.map(t => { const max = t.crit || 100; const pct = t.temp / max * 100;
          return html`<div key=${t.chip + t.label}><div class="nm"><b>${t.chip}</b><small>${t.label || ""}${t.crit ? ` · limit ${Math.round(t.crit)}°C` : ""}</small></div>
            ${bar(pct, pct > 85 ? "bad" : pct > 70 ? "warn" : "")}<b class="num w60">${t.temp.toFixed(0)}°C</b></div>`; })}</div><//>
      <${Panel} id="h-cpu" span=${6} title="Processor & memory" icon="cpu">
        <div class="kv"><span>Processor</span><code>${H.cpu.model}</code></div>
        <div class="kv"><span>Load average</span><code>${H.cpu.load.map(x => x.toFixed(2)).join("  ")}</code></div>
        <div class="kv"><span>Memory</span><code>${GiB(H.mem.total)} GiB total · ${GiB(H.mem.available)} GiB free · ${GiB(H.mem.cached)} GiB cache</code></div>
        <div class="kv"><span>GPU memory</span><code>${GiB(g.mem_used || 0)} of ${GiB(g.mem_total || 0)} GiB (shared with system memory)</code></div>
        <div class="kv"><span>Swap</span><code>${H.mem.swap_total ? `${GiB(H.mem.swap_total - H.mem.swap_free)} of ${GiB(H.mem.swap_total)} GiB used` : "none"}</code></div><//>
    </div><div class="col">
      <${Panel} id="h-disk" span=${6} title="Disks" icon="hard-drive">
        ${H.disks.map(d => html`<div class="disk" key=${d.name}><div class="disk-h"><b>${d.model || d.name}</b><span class="muted sm">${d.kind} · ${GB(d.size)}${d.firmware ? " · firmware " + d.firmware : ""}</span></div>
          ${d.parts.filter(p => p.usage).map(p => { const used = p.usage.total - p.usage.free, pct = used / p.usage.total * 100;
            return html`<div class="meter" key=${p.name}><div class="ml"><span class="mono">${p.mount}</span><span class="num">${GB(used)} of ${GB(p.usage.total)} · ${GB(p.usage.free)} free</span></div>
              <div class="track"><i style=${{ width: pct + "%" }}></i></div></div>`; })}</div>`)}<//>
      <${Panel} id="h-net" span=${6} title="Network" icon="network">
        <div class="rows">${H.net.map(n => html`<div key=${n.name}><span class="led ${n.state === "up" || n.state === "unknown" && n.addrs.length ? "ok" : ""}"></span>
          <div class="nm"><b>${n.name === "tailscale0" ? "Tailscale" : n.wifi ? "Wi-Fi" : "Ethernet"} <small class="mono">${n.name}</small></b>
            <small class="mono">${n.addrs.join("  ") || (n.state === "down" ? "not connected" : "no address")}${n.speed ? ` · ${n.speed >= 1000 ? n.speed / 1000 + " Gb/s" : n.speed + " Mb/s"}` : ""}</small></div>
          <div class="io2 mono sm"><span title="Download">↓ ${rate(n.rx_rate)}</span><span title="Upload">↑ ${rate(n.tx_rate)}</span></div></div>`)}</div><//>
      <${Panel} id="h-boot" span=${6} title="Recent starts" icon="power">
        <div class="rows">${H.boots.map((b, i) => html`<div key=${b.first}><div class="nm"><b>${tstamp(b.first)}</b><small>${i === 0 ? "running now" : "ran " + uptime(b.last - b.first) + ", until " + tstamp(b.last)}</small></div>
          ${i === 0 ? html`<span class="tag ok">current</span>` : b.clean === false ? html`<span class="tag bad" title="The log ends without a shutdown: a crash, freeze or power loss">stopped suddenly</span>` : b.clean ? html`<span class="tag">shut down</span>` : null}</div>`)}</div><//>
    </div></div>
  </div>`;
}

export const LV = { 0: "bad", 1: "bad", 2: "bad", 3: "bad", 4: "warn", 5: "", 6: "", 7: "" };
export function LogsPage() {
  const [f, setF] = useState({ unit: "all", level: "warnings", since: "1h", q: "" }), [q, setQ] = useState(""), [follow, setFollow] = useState(false);
  const path = "log-search?" + new URLSearchParams({ ...f, n: 400 }).toString();
  const [L, reload, err] = useJSON(path, [path], follow ? 5000 : 0);
  const names = { all: "Everything", chat: "Chat server", speech: "Speech-to-text", comfyui: "ComfyUI", dashboard: "This dashboard", tailscale: "Tailscale",
    docker: "Docker", "memory-guard": "Memory guard", updates: "Automatic updates", kernel: "Kernel", user: "All of your user services" };
  const set = (k, v) => setF(x => ({ ...x, [k]: v }));
  const ref = useRef();
  useEffect(() => { if (follow && ref.current) ref.current.scrollTop = 1e9; }, [L]);
  return html`<div class="grid page">
    <div class="pagehead"><h1>Logs</h1><p class="muted">Search what every service on the server has written.</p></div>
    <section class="panel" data-span="12">
      <form class="filters" onSubmit=${e => { e.preventDefault(); set("q", q); }}>
        <label class="field"><span>Source</span><select class="sel" value=${f.unit} onChange=${e => set("unit", e.currentTarget.value)}>${Object.entries(names).map(([k, v]) => html`<option value=${k}>${v}</option>`)}</select></label>
        <label class="field"><span>Show</span><${Seg} label="Level" value=${f.level} onChange=${v => set("level", v)} options=${[["errors", "Errors"], ["warnings", "Warnings"], ["info", "Info"], ["all", "All"]]} /></label>
        <label class="field"><span>From the last</span><select class="sel" value=${f.since} onChange=${e => set("since", e.currentTarget.value)}>
          ${[["15m", "15 minutes"], ["1h", "hour"], ["6h", "6 hours"], ["24h", "day"], ["7d", "week"], ["boot", "since start-up"], ["prev", "previous run (before the last start)"]].map(([k, v]) => html`<option value=${k}>${v}</option>`)}</select></label>
        <label class="field grow"><span>Containing</span><div class="inp-i"><${I} n="search" /><input class="inp" value=${q} onInput=${e => setQ(e.currentTarget.value)} placeholder="text, then Enter" /></div></label>
        <label class="chk end-f"><input type="checkbox" checked=${follow} onChange=${() => setFollow(!follow)} />Follow</label>
        <button class="btn end-f" type="button" onClick=${reload}><${I} n="refresh-cw" />Refresh</button>
      </form>
      ${err ? html`<p class="pnote bad-t">${err}</p>` : !L ? html`<div class="quiet mx">Loading…</div>` : html`
        <div class="loglist" ref=${ref}>${L.items.length ? L.items.map((e, i) => html`<div class=${"ll " + LV[e.p]} key=${i}>
          <time>${new Date(e.t * 1000).toLocaleString(loc(), { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" })}</time>
          <span class="src" translate="no" title=${e.src}>${e.src}</span><span class="msg" translate="no">${e.msg}</span></div>`)
          : html`<div class="quiet">Nothing found. Try a longer time range or a lower level.</div>`}</div>
        <p class="pnote">${`${L.items.length} ${L.items.length === 1 ? "entry" : "entries"}`}${L.truncated ? " (newest 400; narrow the search to see older ones)" : ""}</p>`}
    </section>
  </div>`;
}

export const PRESETS = [
  { title: "Video mode every night", action: "mode", body: { mode: "video" }, time: "01:00", days: [0, 1, 2, 3, 4, 5, 6] },
  { title: "Chat mode every morning", action: "mode", body: { mode: "chat" }, time: "08:00", days: [0, 1, 2, 3, 4, 5, 6] },
  { title: "Check for updates daily", action: "updates-check", body: {}, time: "06:00", days: [0, 1, 2, 3, 4, 5, 6] },
  { title: "Weekly settings backup", action: "backup-now", body: {}, time: "03:30", days: [6] },
  { title: "Weekly clean-up", action: "cleanup", body: { kind: "comfy-temp" }, time: "04:00", days: [6] },
];
export function ScheduleEditor({ S, spec, item, onSave, onCancel }) {
  const [it, setIt] = useState(() => ({ action: "mode", body: { mode: "video" }, time: "01:00", days: [0, 1, 2, 3, 4, 5, 6], enabled: true, when_idle: true, ...item }));
  const keys = spec.actions[it.action]?.keys || {};
  const opts = (k, v) => v === "model" ? (S.models || []).map(m => [m.id, mname(m)]) : v === "service" ? (S.services || []).map(s => [s.name, s.label]) : v.map(x => [x, cap(x)]);
  const setAction = (a) => { const b = {}; for (const [k, v] of Object.entries(spec.actions[a].keys)) b[k] = opts(k, v)[0]?.[0]; setIt({ ...it, action: a, body: b }); };
  const day = (d) => setIt({ ...it, days: it.days.includes(d) ? it.days.filter(x => x !== d) : [...it.days, d].sort() });
  return html`<div class="editor">
    <div class="erow">
      <label class="field"><span>Do this</span><select class="sel" value=${it.action} onChange=${e => setAction(e.currentTarget.value)}>
        ${Object.entries(spec.actions).map(([k, v]) => html`<option value=${k}>${v.label}</option>`)}</select></label>
      ${Object.entries(keys).map(([k, v]) => html`<label class="field" key=${k}><span>${cap(k)}</span><select class="sel" value=${it.body[k]} onChange=${e => setIt({ ...it, body: { ...it.body, [k]: e.currentTarget.value } })}>
        ${opts(k, v).map(([a, b]) => html`<option value=${a}>${b}</option>`)}</select></label>`)}
      <label class="field"><span>At</span><input class="inp" type="time" value=${it.time} onInput=${e => setIt({ ...it, time: e.currentTarget.value })} /></label>
    </div>
    <div class="erow"><div class="field"><span>On</span><div class="days">${spec.days.map((d, i) => html`<button type="button" class="day" aria-pressed=${String(it.days.includes(i))} onClick=${() => day(i)}>${d}</button>`)}
      <button type="button" class="btn sm ghost" onClick=${() => setIt({ ...it, days: [0, 1, 2, 3, 4, 5, 6] })}>Every day</button>
      <button type="button" class="btn sm ghost" onClick=${() => setIt({ ...it, days: [0, 1, 2, 3, 4] })}>Weekdays</button></div></div></div>
    <div class="erow"><label class="chk"><input type="checkbox" checked=${it.when_idle} onChange=${() => setIt({ ...it, when_idle: !it.when_idle })} />Skip it if a job, a tool or a chat request is running</label>
      <span class="grow"></span><button class="btn ghost" onClick=${onCancel}>Cancel</button><button class="btn primary" onClick=${() => onSave(it)}>Save</button></div>
    ${it.action === "reboot" && html`<p class="pnote nopad warn-t">The computer restarts at this time. It is still refused while a job, download or update runs.</p>`}
  </div>`;
}
export function SchedulePage({ S, ui }) {
  const [D, reload] = useJSON("schedule", [], 20000), [edit, setEdit] = useState(null);
  if (!D) return html`<div class="pagemsg">Loading…</div>`;
  const save = async (it) => { await ui.act("sched", "schedule-save", { item: it }); setEdit(null); reload(); };
  const fmtDays = (ds) => ds.length === 7 ? "every day" : ds.join() === "0,1,2,3,4" ? "weekdays" : ds.join() === "5,6" ? "weekends" : ds.map(d => D.days[d]).join(", ");
  return html`<div class="grid page">
    <div class="pagehead"><h1>Schedule</h1><p class="muted">Let the server switch modes, check for updates or tidy up on its own, at set times. Times are the server's local time.</p></div>
    <${Panel} id="sc-list" span=${12} title="Scheduled actions" icon="calendar-clock" acts=${!edit && html`<button class="btn sm primary" onClick=${() => setEdit({})}><${I} n="plus" />Add</button>`}>
      ${edit && !edit.id && html`<${ScheduleEditor} S=${S} spec=${D} item=${edit} onSave=${save} onCancel=${() => setEdit(null)} />`}
      ${D.items.length ? html`<div class="rows">${D.items.map(it => edit?.id === it.id ? html`<${ScheduleEditor} key=${it.id} S=${S} spec=${D} item=${it} onSave=${save} onCancel=${() => setEdit(null)} />` : html`<div key=${it.id} class=${it.enabled ? "" : "off"}>
          <div class="when"><b class="num">${it.time}</b><small>${fmtDays(it.days)}</small></div>
          <div class="nm"><b>${it.title}</b><small>${it.enabled ? (it.next ? "next " + tstamp(it.next) : "") : "paused"}${it.when_idle ? " · skipped while busy" : ""}
            ${it.last && html` · last ${tstamp(it.last.t)}: <span class=${it.last.ok ? "" : "bad-t"}>${it.last.text}</span>`}</small></div>
          <div class="end">
            <${Toggle} label=${"Enabled: " + it.title} checked=${it.enabled} onChange=${v => save({ ...it, enabled: v })} />
            <button class="btn sm icon ghost" title="Run now" aria-label=${"Run now: " + it.title} disabled=${ui.busy.has("run:" + it.id)} onClick=${() => ui.act("run:" + it.id, "schedule-run", { id: it.id },
              { title: "Run it now?", text: it.title, yes: "Run now", danger: ["reboot", "updates-install"].includes(it.action) }).then(reload)}><${I} n="play" /></button>
            <button class="btn sm icon ghost" title="Edit" aria-label=${"Edit " + it.title} onClick=${() => setEdit(it)}><${I} n="pencil" /></button>
            <button class="btn sm icon ghost danger" title="Delete" aria-label=${"Delete " + it.title} onClick=${() => ui.act("del:" + it.id, "schedule-delete", { id: it.id },
              { title: "Delete this scheduled action?", text: it.title, yes: "Delete", danger: true }).then(reload)}><${I} n="trash-2" /></button></div></div>`)}</div>`
        : !edit && html`<div class="padded"><p class="pnote nopad">Nothing scheduled yet. Start from one of these:</p>
          <div class="presets">${PRESETS.map(p => html`<button class="preset" onClick=${() => setEdit(p)}><${I} n="plus" /><b>${p.title}</b><small>${p.time}</small></button>`)}</div></div>`}
    <//>
  </div>`;
}

export function SessionsPanel() {
  const [D, , derr] = useJSON("sessions", [], 15000);
  return html`<${Panel} id="s-sess" span=${6} title="Who is connected" icon="users">
    ${!D ? html`<div class="quiet mx">${derr || "Loading…"}</div>` : html`
      <div class="side-sub pad">Logged in on the computer</div>
      <div class="rows">${D.logins.length ? D.logins.map(l => html`<div key=${l.id}><span class="led ${l.state === "active" ? "ok" : ""}"></span>
        <div class="nm"><b>${l.user}</b><small>${l.remote ? `remote from ${l.host || "?"}` : l.type === "wayland" || l.type === "x11" ? "at the desktop" : l.service}${l.tty ? " · " + l.tty : ""} · since ${l.since?.split(" ").slice(1, 3).join(" ")}</small></div></div>`)
        : html`<div><span class="muted">Nobody</span></div>`}</div>
      <div class="side-sub pad">Devices using this dashboard</div>
      <div class="rows">${D.dashboard.map(v => html`<div key=${v.device}><span class="led ${now() - v.last < 30 ? "ok" : ""}"></span>
        <div class="nm"><b>${v.device}</b><small>${now() - v.last < 30 ? "now" : "last " + ago(v.last)} · ${v.count} requests since the dashboard started</small></div></div>`)}</div>`}
  <//>`;
}

export function AlertRulesPanel({ ui }) {
  const [R, reload] = useJSON("alert-rules", [], 0), [v, setV] = useState(null);
  useEffect(() => { if (R) setV(R); }, [R]);
  if (!v) return null;
  const rows = [["gpu_mem", "GPU memory above", "%", 50, 99], ["ram_free_gib", "Free memory below", "GiB", 1, 64], ["gpu_temp", "GPU temperature above", "°C", 60, 105],
    ["cpu_temp", "CPU temperature above", "°C", 60, 105], ["disk", "Disk fuller than", "%", 50, 99]];
  const dirty = R && rows.some(([k]) => +v[k] !== R[k]);
  return html`<${Panel} id="s-rules" span=${6} title="Alert rules" icon="bell" acts=${dirty && html`<button class="btn sm primary" onClick=${() => ui.act("rules", "alert-rules", Object.fromEntries(rows.map(([k]) => [k, +v[k]]))).then(reload)}>Save</button>`}>
    <p class="pnote">When to warn on the dashboard and on your phone.</p>
    <div class="rows">${rows.map(([k, t, u, lo, hi]) => html`<div key=${k}><div class="nm"><b>${t}</b></div>
      <div class="end"><${NumberInput} look="slider" label=${t} min=${lo} max=${hi} step=${1} value=${v[k] === "" ? null : +v[k]} onChange=${x => setV({ ...v, [k]: x ?? "" })} /><span class="muted sm w30">${u}</span></div></div>`)}</div>
  <//>`;
}
