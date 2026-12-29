/* Hikma dashboard · pages/ops.js */
import { html, useState, useEffect } from "../preact.js";
import { Box, NumberInput, Panel, Seg, Stat, StatsSoon, TextModal, Toggle, bar, useJSON } from "../components.js";
import { key, api, cap, GB, GiB, I, loc, MB, mname, now, rate, tstamp, uptime } from "../lib.js";
import { Wait } from "../messages.js";
import { DataList, Name, Rows, When } from "../list.js";
import { readAddress } from "../listcore.js";
import { CrashPanel } from "./crashes.js";
import { PowerPanel } from "./power.js";

/* ---------------- ops pages: processes, hardware, logs, schedule ---------------- */
/* "612MiB" as Docker writes it, as a number to sort by */
const UNIT = { B: 1, KIB: 1024, MIB: 2 ** 20, GIB: 2 ** 30, KB: 1e3, MB: 1e6, GB: 1e9 };
const bytesOf = (s) => { const m = /^([\d.]+)\s*([A-Za-z]+)/.exec(s || ""); return m ? +m[1] * (UNIT[m[2].toUpperCase()] || 1) : null; };
export function ProcessesPage({ S, ui }) {
  const [tab, setTab] = useState(() => ["ctr", "ports"].find(t => readAddress(location.hash, t)) || "proc"), [modal, setModal] = useState(null);
  const [P, reloadP, perr] = useJSON("processes", [], tab === "proc" ? 3000 : 0);
  const [C, reloadC, cerr] = useJSON("containers", [], tab === "ctr" ? 6000 : 0);
  const [N, reloadN, nerr] = useJSON("ports", [], 0);
  const stop = async (p, sig) => {
    await ui.act("pid:" + p.pid, "proc-signal", { pid: p.pid, name: p.name, signal: sig }, {
      title: `${sig === "kill" ? "Force-stop" : "Stop"} ${p.label || p.name}?`,
      text: `${p.cmd.slice(0, 160)}\n\n${sig === "kill" ? "The program is killed at once and can't save anything."
        : "The program is asked to close cleanly."} If a service manages it, the service may start it again.`,
      yes: sig === "kill" ? "Force stop" : "Stop", danger: true });
    reloadP();
  };
  const ctr = async (c, action) => {
    await ui.act("ctr:" + c.name, "container", { name: c.name, action }, action === "start" ? null :
      { title: `${cap(action)} container ${c.name}?`, text: c.name === "open-webui" ? "People using Open WebUI lose their connection until it's back."
        : `${c.image}`, yes: cap(action), danger: action === "stop" });
    reloadC();
  };
  const busy = (p) => ui.busy.has("pid:" + p.pid), cbusy = (c) => ui.busy.has("ctr:" + c.name);
  const procs = {
    cols: [
      { id: "name", label: "Program", main: true, get: p => p.label || p.name, text: p => `${p.label || ""} ${p.name} ${p.cmd}`,
        cell: p => html`<${Name} b=${p.label || p.name} data=${!p.label} small=${html`<span class="mono" translate="no">${p.cmd}</span>`} title=${p.cmd}>
          ${p.label && html` <small class="mono" translate="no">${p.name}</small>`}<//>` },
      { id: "user", label: "Owner", get: p => p.user, cell: p => html`<span class="mono sm muted" translate="no">${p.user}</span>` },
      { id: "cpu", label: "CPU", num: true, get: p => p.cpu, cell: p => html`${bar(Math.min(100, p.cpu / 4))}${p.cpu.toFixed(1)}%` },
      { id: "mem", label: "Memory", num: true, get: p => p.rss, cell: p => MB(p.rss) },
      { id: "gpu", label: "GPU memory", num: true, get: p => p.gpu, cell: p => p.gpu ? MB(p.gpu) : html`<span class="faint">–</span>` },
      { id: "started", label: "Started", num: true, hide: true, get: p => p.start, cell: p => html`<${When} t=${p.start} />` },
      { id: "pid", label: "PID", num: true, get: p => p.pid, cell: p => html`<span class="muted">${p.pid}</span>` }],
    filters: [{ id: "whose", label: "Whose", get: p => p.own ? "mine" : "system", options: [["mine", "Mine"], ["system", "System"]] }],
    acts: (p) => p.own && !p.protected ? [
      { label: "Stop", title: "Stop (ask it to close)", icon: "square", disabled: busy(p), run: () => stop(p, "term") },
      { label: "Force stop", icon: "octagon-x", danger: true, disabled: busy(p), run: () => stop(p, "kill") }]
      : [{ note: p.own ? "protected" : "system", title: p.own ? "Needed by the desktop, Docker or the network" : "Runs as " + p.user
        + "; manage it through its service" }],
  };
  const ctrs = {
    cols: [
      { id: "name", label: "Container", main: true, get: c => c.name, text: c => `${c.name} ${c.image} ${c.ports}`,
        cell: c => html`<${Name} b=${html`<span translate="no">${c.name}</span>`}
          small=${html`<span class="mono" translate="no">${c.image}${c.ports ? " · " + c.ports : ""}</span>`}>
          ${c.managed && html` <span class="tag">service</span>`}<//>` },
      { id: "state", label: "Status", get: c => c.state, text: c => `${c.state} ${c.status}`,
        cell: c => html`<span><span class="tag ${c.state === "running" ? (/unhealthy/.test(c.status) ? "warn" : "ok") : ""}">
          ${c.state}</span> <small class="muted sm">${c.status}</small></span>` },
      { id: "port", label: "Port", num: true, hide: true, get: c => +(/:(\d+)->/.exec(c.ports || "") || [])[1] || null },
      { id: "cpu", label: "CPU", num: true, get: c => c.cpu ? parseFloat(c.cpu) : null, cell: c => c.cpu || "–" },
      { id: "mem", label: "Memory", num: true, get: c => bytesOf(c.mem), cell: c => c.mem || "–" }],
    filters: [{ id: "state", label: "Status", get: c => c.state }],
    acts: (c) => [
      { label: "Logs", icon: "file-text",
        run: () => setModal({ title: "Logs · " + c.name, load: () => api("container-logs?name=" + encodeURIComponent(c.name) + "&n=300").then(d => d.text) }) },
      ...(c.state === "running" ? [{ label: "Restart", icon: "rotate-cw", disabled: cbusy(c), run: () => ctr(c, "restart") },
        { label: "Stop", icon: "square", danger: true, disabled: cbusy(c), run: () => ctr(c, "stop") }]
        : [{ label: "Start", icon: "play", disabled: cbusy(c), run: () => ctr(c, "start") }])],
  };
  const portsOf = {
    cols: [
      { id: "name", label: "What", main: true, get: x => x.name,
        cell: x => x.name ? html`<b translate="no">${x.name}</b>` : html`<span class="muted">unknown</span>` },
      { id: "port", label: "Port", num: true, get: x => x.port, cell: x => html`${x.port}<small class="muted"> ${x.proto}</small>`,
        text: x => `${x.port} ${x.proto}` },
      { id: "scope", label: "Reachable from", get: x => x.scope,
        cell: x => html`<span class="tag ${x.scope === "every network" ? "warn" : x.scope === "your tailnet" ? "acc" : ""}">${x.scope}</span>` },
      { id: "program", label: "Program", get: x => x.process || "system", cell: x => html`<span class="mono sm muted" translate="no">
        ${x.process || "system"}</span>` }],
    filters: [{ id: "scope", label: "Reachable from", get: x => x.scope }],
  };
  return html`<div class="grid page">
    <div class="pagehead"><h1>Processes</h1><p class="muted">Programs, containers and network ports on this server.</p></div>
    ${!P ? html`<${StatsSoon} names=${["Processes", "CPU in use", "Load average", "Containers"]} err=${perr} />` : html`<div class="stats" data-span="12">
      <${Stat} k="Processes" v=${P.totals.count} sub=${`${P.totals.threads.toLocaleString(loc())} threads`} />
      <${Stat} k="CPU in use" v=${Math.round(P.totals.cpu / P.totals.cpus) + "%"} sub=${`of ${P.totals.cpus} threads`} />
      <${Stat} k="Load average" v=${P.totals.load[0].toFixed(2)} sub=${`5 min ${P.totals.load[1].toFixed(2)} · 15 min ${P.totals.load[2].toFixed(2)}`} />
      <${Stat} k="Containers" v=${C ? C.items.filter(c => c.state === "running").length + " running" : "…"} sub=${C ? `${C.items.length} in all` : ""} />
    </div>`}
    <${Box} at="ops-1">
      <div class="ph"><${Seg} label="View" value=${tab} onChange=${setTab}
        options=${[["proc", "Processes"], ["ctr", "Containers"], ["ports", "Network ports"]]} />
      </div>
      ${tab === "proc" && html`<${DataList} id="proc" label="Processes" items=${P && P.items} error=${perr} retry=${reloadP} ...${procs} sort="-cpu"
        rowKey=${p => p.pid} rowName=${p => p.label || p.name} />`}
      ${tab === "ctr" && html`<${DataList} id="ctr" label="Containers" items=${C && !C.error ? C.items : null} error=${C?.error || cerr} retry=${reloadC}
        ...${ctrs} sort="name" rowKey=${c => c.id} rowName=${c => c.name} empty="No containers on this server." />`}
      ${tab === "ports" && html`<p class="pnote">Who can reach each port. "Your tailnet" means only your own Tailscale devices; "every network" includes the Wi-Fi or LAN you are on.</p>
        <${DataList} id="ports" label="Network ports" items=${N} error=${nerr} retry=${reloadN} ...${portsOf} sort="name"
          rowKey=${x => x.proto + x.port + x.scope} rowName=${x => x.name || x.port} />`}
    <//>
    ${modal && html`<${TextModal} ...${modal} onClose=${() => setModal(null)} />`}
  </div>`;
}

const netName = (n) => n.name === "tailscale0" ? "Tailscale" : n.wifi ? "Wi-Fi" : "Ethernet";
const ENDS = { now: ["ok", "running now"], sudden: ["bad", "stopped suddenly"], clean: ["", "shut down"] };
export function HardwarePage({ S, ui }) {
  const [H, reload, err] = useJSON("hardware", [], 4000);
  if (!H) return html`<${Wait} err=${err} again=${reload} />`;
  const temps = H.sensors.filter(x => x.temp != null), power = H.sensors.find(x => x.watts != null);
  const g = S.machine.gpu || {};
  return html`<div class="grid page">
    <div class="pagehead"><h1>Hardware</h1>
      <p class="muted" translate="no">${[H.bios.sys_vendor, H.bios.product_name].filter(Boolean).join(" ")} · BIOS
        ${" "}${H.bios.bios_version || "?"} (${H.bios.bios_date || "?"})</p></div>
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
        <${DataList} id="temps" label="Temperatures" items=${temps} sort="name" rowKey=${t => t.chip + t.label} rowName=${t => t.chip} cols=${[
          { id: "name", label: "Sensor", main: true, get: t => t.chip, text: t => `${t.chip} ${t.label || ""}`,
            cell: t => html`<${Name} b=${t.chip} data small=${t.label && html`<span translate="no">${t.label}</span>`} />` },
          { id: "temp", label: "Temperature", num: true, get: t => t.temp, cell: t => {
            const pct = t.temp / (t.crit || 100) * 100;
            return html`${bar(pct, pct > 85 ? "bad" : pct > 70 ? "warn" : "")}<b>${t.temp.toFixed(0)}°C</b>`;
          } },
          { id: "limit", label: "Limit", num: true, get: t => t.crit, cell: t => t.crit ? `${Math.round(t.crit)}°C` : "–" }]} /><//>
      <${Panel} id="h-cpu" span=${6} title="Processor & memory" icon="cpu">
        <div class="kv"><span>Processor</span><code>${H.cpu.model}</code></div>
        <div class="kv"><span>Load average</span><code>${H.cpu.load.map(x => x.toFixed(2)).join("  ")}</code></div>
        <div class="kv"><span>Memory</span><code>${GiB(H.mem.total)} GiB total · ${GiB(H.mem.available)} GiB free · ${GiB(H.mem.cached)} GiB cache</code></div>
        <div class="kv"><span>GPU memory</span><code>${GiB(g.mem_used || 0)} of ${GiB(g.mem_total || 0)} GiB (shared with system memory)</code></div>
        <div class="kv"><span>Swap</span>
          <code>${H.mem.swap_total ? `${GiB(H.mem.swap_total - H.mem.swap_free)} of ${GiB(H.mem.swap_total)} GiB used` : "none"}</code></div><//>
    </div><div class="col">
      <${Panel} id="h-disk" span=${6} title="Disks" icon="hard-drive">
        ${H.disks.map(d => html`<div class="disk-h pad" key=${d.name}><b translate="no">${d.model || d.name}</b><span class="muted sm">${d.kind} · ${GB(d.size)}
          ${d.firmware ? " · firmware " + d.firmware : ""}</span></div>`)}
        <${DataList} id="parts" label="Disks" sort="name"
          items=${H.disks.flatMap(d => d.parts.filter(p => p.usage).map(p => ({ ...p, disk: d.name, used: p.usage.total - p.usage.free })))}
          rowKey=${p => p.name} rowName=${p => p.mount} cols=${[
          { id: "name", label: "Folder", main: true, get: p => p.mount,
            cell: p => html`<${Name} b=${p.mount} mono data small=${html`<span translate="no">${p.name} · ${p.fs}</span>`} />`,
            text: p => `${p.mount} ${p.name} ${p.fs}` },
          { id: "used", label: "Used", num: true, get: p => p.used / p.usage.total, cell: p => {
            const pct = p.used / p.usage.total * 100;
            return html`${bar(pct, pct > 90 ? "bad" : pct > 80 ? "warn" : "")}${Math.round(pct)}%`;
          } },
          { id: "free", label: "Free", num: true, get: p => p.usage.free, cell: p => GB(p.usage.free) },
          { id: "size", label: "Size", num: true, get: p => p.usage.total, cell: p => GB(p.usage.total) }]} /><//>
      <${Panel} id="h-net" span=${6} title="Network" icon="network">
        <${DataList} id="net" label="Network" items=${H.net} sort="name" rowKey=${n => n.name} rowName=${netName} cols=${[
          { id: "name", label: "Connection", main: true, get: netName, text: n => `${netName(n)} ${n.name} ${n.addrs.join(" ")}`,
            cell: n => html`<${Name} pre=${html`<span class="led ${n.state === "up" || n.state === "unknown" && n.addrs.length ? "ok" : ""}"></span>`}
              b=${netName(n)} small=${n.addrs.length ? html`<span class="mono" translate="no">${n.addrs.join("  ")}</span>` : n.state === "down"
              ? "not connected" : "no address"}> <small class="mono" translate="no">${n.name}</small><//>` },
          { id: "speed", label: "Speed", num: true, get: n => n.speed, cell: n => n.speed ? n.speed >= 1000 ? n.speed / 1000 + " Gb/s" : n.speed + " Mb/s"
            : "–" },
          { id: "down", label: "Download", num: true, get: n => n.rx_rate, cell: n => rate(n.rx_rate) },
          { id: "up", label: "Upload", num: true, get: n => n.tx_rate, cell: n => rate(n.tx_rate) }]} /><//>
      <${Panel} id="h-boot" span=${6} title="Recent starts" icon="power">
        <${DataList} id="boots" label="Recent starts"
          items=${H.boots.map(b => ({ ...b, end: b.index === 0 ? "now" : b.clean === false ? "sudden" : b.clean ? "clean" : "" }))} sort="-start"
          rowKey=${b => b.first} rowName=${b => tstamp(b.first)} cols=${[
          { id: "start", label: "Started", main: true, get: b => b.first, text: b => tstamp(b.first), cell: b => html`<b>${tstamp(b.first)}</b>` },
          { id: "ran", label: "Ran for", num: true, get: b => b.last - b.first, cell: b => uptime(b.last - b.first) },
          { id: "end", label: "How it ended", get: b => b.end, text: b => ENDS[b.end]?.[1], cell: b => ENDS[b.end]
            ? html`<span class="tag ${ENDS[b.end][0]}" title=${b.end === "sudden" ? "The log ends without a shutdown: a crash, freeze or power loss" : null}>
            ${ENDS[b.end][1]}</span>` : "–" }]}
          filters=${[{ id: "end", label: "How it ended", get: b => b.end, options: [["now", "running now"], ["sudden", "stopped suddenly"],
            ["clean", "shut down"]] }]} /><//>
    </div></div>
  </div>`;
}

export const LV = { 0: "bad", 1: "bad", 2: "bad", 3: "bad", 4: "warn", 5: "", 6: "", 7: "" };
const LEVEL = (p) => p <= 3 ? "error" : p === 4 ? "warning" : "info";
export function LogsPage() {
  const [f, setF] = useState({ unit: "all", level: "warnings", since: "1h", q: "" }), [q, setQ] = useState(""), [follow, setFollow] = useState(false);
  const path = "log-search?" + new URLSearchParams({ ...f, n: 400 }).toString();
  const [L, reload, err] = useJSON(path, [path], follow ? 5000 : 0);
  const names = { all: "Everything", chat: "Chat server", speech: "Speech-to-text", comfyui: "ComfyUI", dashboard: "This dashboard", tailscale: "Tailscale",
    docker: "Docker", "memory-guard": "Memory guard", updates: "Automatic updates", kernel: "Kernel", user: "All of your user services" };
  const set = (k, v) => setF(x => ({ ...x, [k]: v }));
  return html`<div class="grid page">
    <div class="pagehead"><h1>Logs</h1><p class="muted">Search what every service on the server has written.</p></div>
    <${Box} at="ops-2">
      <form class="filters" onSubmit=${e => { e.preventDefault(); set("q", q); }}>
        <label class="field"><span>Source</span><select class="sel" value=${f.unit} onChange=${e => set("unit", e.currentTarget.value)}>
          ${Object.entries(names).map(([k, v]) => html`<option value=${k}>${v}</option>`)}</select></label>
        <label class="field"><span>Show</span>
          <${Seg} label="Level" value=${f.level} onChange=${v => set("level", v)}
          options=${[["errors", "Errors"], ["warnings", "Warnings"], ["info", "Info"], ["all", "All"]]} /></label>
        <label class="field"><span>From the last</span><select class="sel" value=${f.since} onChange=${e => set("since", e.currentTarget.value)}>
          ${[["15m", "15 minutes"], ["1h", "hour"], ["6h", "6 hours"], ["24h", "day"], ["7d", "week"], ["boot", "since start-up"],
            ["prev", "previous run (before the last start)"]].map(([k, v]) => html`<option value=${k}>${v}</option>`)}</select></label>
        <label class="field grow"><span>Containing</span>
          <div class="inp-i"><${I} n="search" /><input class="inp" value=${q} onInput=${e => setQ(e.currentTarget.value)}
          placeholder="text, then Enter" /></div></label>
        <label class="chk end-f"><input type="checkbox" checked=${follow} onChange=${() => setFollow(!follow)} />Follow</label>
        <button class="btn end-f" type="button" onClick=${reload}><${I} n="refresh-cw" />Refresh</button>
      </form>
      <${DataList} id="lines" label="Logs" cls="logs" items=${L && L.items.map((e, i) => ({ ...e, i }))} error=${err} retry=${reload} find=${false} always
        sort="-time" size=${100} rowKey=${e => e.t + " " + e.i} rowName=${e => e.src}
        rowCls=${e => LV[e.p]} empty="Nothing found. Try a longer time range or a lower level." cols=${[
          { id: "time", label: "Time", get: e => e.t,
            cell: e => html`<time class="num sm">
            ${new Date(e.t * 1000).toLocaleString(loc(), { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" })}</time>` },
          { id: "level", label: "Level", get: e => e.p, cell: e => html`<span class="tag ${LV[e.p]}">${LEVEL(e.p)}</span>` },
          { id: "unit", label: "Source", get: e => e.src, cell: e => html`<span class="mono sm muted" translate="no">${e.src}</span>` },
          { id: "msg", label: "Message", main: true, get: e => e.msg, sort: false,
            cell: e => html`<span class="logline mono" translate="no">${e.msg}</span>` }]}
        filters=${[{ id: "level", label: "Level", get: e => LEVEL(e.p) }, { id: "unit", label: "Source", get: e => e.src, data: true }]} />
      ${L?.truncated && html`<p class="pnote">These are the newest 400. Narrow the search to see older ones.</p>`}
    <//>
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
  const [it, setIt] = useState(() => ({ action: "mode", body: { mode: "video" }, time: "01:00", days: [0, 1, 2, 3, 4, 5, 6], enabled: true, when_idle: true,
    ...item }));
  const keys = spec.actions[it.action]?.keys || {};
  const opts = (k, v) => v === "model" ? (S.models || []).map(m => [m.id, mname(m)]) : v === "service" ? (S.services || []).map(s => [s.name, s.label])
    : v.map(x => [x, cap(x)]);
  const setAction = (a) => {
    const b = {}; for (const [k, v] of Object.entries(spec.actions[a].keys)) b[k] = opts(k, v)[0]?.[0];
    setIt({ ...it, action: a, body: b });
  };
  const day = (d) => setIt({ ...it, days: it.days.includes(d) ? it.days.filter(x => x !== d) : [...it.days, d].sort() });
  return html`<div class="editor">
    <div class="erow">
      <label class="field"><span>Do this</span><select class="sel" value=${it.action} onChange=${e => setAction(e.currentTarget.value)}>
        ${Object.entries(spec.actions).map(([k, v]) => html`<option value=${k}>${v.label}</option>`)}</select></label>
      ${Object.entries(keys).map(([k, v]) => html`<label class="field" key=${k}><span>${cap(k)}</span>
        <select class="sel" value=${it.body[k]} onChange=${e => setIt({ ...it, body: { ...it.body, [k]: e.currentTarget.value } })}>
        ${opts(k, v).map(([a, b]) => html`<option value=${a}>${b}</option>`)}</select></label>`)}
      <label class="field"><span>At</span>
        <input class="inp" type="time" value=${it.time} onInput=${e => setIt({ ...it, time: e.currentTarget.value })} /></label>
    </div>
    <div class="erow"><div class="field"><span>On</span>
      <div class="days">${spec.days.map((d, i) => html`<button type="button" class="day" aria-pressed=${String(it.days.includes(i))} onClick=${() => day(i)}>
      ${d}</button>`)}
      <button type="button" class="btn sm ghost" onClick=${() => setIt({ ...it, days: [0, 1, 2, 3, 4, 5, 6] })}>Every day</button>
      <button type="button" class="btn sm ghost" onClick=${() => setIt({ ...it, days: [0, 1, 2, 3, 4] })}>Weekdays</button></div></div></div>
    <div class="erow"><label class="chk">
      <input type="checkbox" checked=${it.when_idle}
      onChange=${() => setIt({ ...it, when_idle: !it.when_idle })} />Skip it if a job, a tool or a chat request is running</label>
      <span class="grow"></span><button class="btn ghost" onClick=${onCancel}>Cancel</button>
        <button class="btn primary" onClick=${() => onSave(it)}>Save</button></div>
    ${it.action === "reboot" && html`<p
      class="pnote nopad warn-t">The computer restarts at this time. It is still refused while a job, download or update runs.</p>`}
  </div>`;
}
export function SchedulePage({ S, ui }) {
  const [D, reload, err] = useJSON("schedule", [], 20000), [edit, setEdit] = useState(null);
  if (!D) return html`<${Wait} err=${err} again=${reload} />`;
  const save = async (it) => { await ui.act("sched", "schedule-save", { item: it }); setEdit(null); reload(); };
  const fmtDays = (ds) => ds.length === 7 ? "every day" : ds.join() === "0,1,2,3,4" ? "weekdays" : ds.join() === "5,6" ? "weekends"
    : ds.map(d => D.days[d]).join(", ");
  return html`<div class="grid page">
    <div class="pagehead"><h1>Schedule</h1>
      <p class="muted">Let the server switch modes, check for updates or tidy up on its own, at set times. Times are the server's local time.</p></div>
    <${Panel} id="sc-list" span=${12} title="Scheduled actions" icon="calendar-clock"
      acts=${!edit && html`<button class="btn sm primary" aria-keyshortcuts=${key("n")} onClick=${() => setEdit({})}><${I} n="plus" />Add</button>`}>
      ${edit && !edit.id && html`<${ScheduleEditor} S=${S} spec=${D} item=${edit} onSave=${save} onCancel=${() => setEdit(null)} />`}
      ${D.items.length ? html`<${DataList} id="plan" label="Scheduled actions" items=${D.items} sort="next" rowKey=${it => it.id} rowName=${it => it.title}
        rowCls=${it => it.enabled ? "" : "off"} cols=${[
          { id: "name", label: "Action", main: true, get: it => it.title,
            cell: it => html`<${Name} b=${it.title} small=${it.when_idle ? "skipped while busy" : null} />` },
          { id: "when", label: "When", get: it => it.time, text: it => `${it.time} ${fmtDays(it.days)}`,
            cell: it => html`<span><b class="num">${it.time}</b> <small class="muted">${fmtDays(it.days)}</small></span>` },
          { id: "next", label: "Next run", get: it => it.enabled ? it.next : null, text: () => "", cell: it => it.enabled ? it.next
            ? html`<span class="sm">${tstamp(it.next)}</span>` : "–" : html`<span class="muted sm">paused</span>` },
          { id: "last", label: "Last run", get: it => it.last?.t, text: it => it.last?.text, cell: it => it.last
            ? html`<span class="sm"><${When} t=${it.last.t} />: <span class=${it.last.ok ? "muted" : "bad-t"}>${it.last.text}</span></span>` : html`<span
            class="faint">–</span>` },
          { id: "on", label: "On", get: it => it.enabled ? 1 : 0, text: () => "",
            cell: it => html`<${Toggle} label=${"Enabled: " + it.title} checked=${it.enabled} onChange=${v => save({ ...it, enabled: v })} />` }]}
        filters=${[{ id: "on", label: "On", get: it => it.enabled ? "on" : "off", options: [["on", "On"], ["off", "Paused"]] }]}
        under=${it => edit?.id === it.id && html`<${ScheduleEditor} S=${S} spec=${D} item=${it} onSave=${save} onCancel=${() => setEdit(null)} />`}
        acts=${it => [
          { label: "Run now", icon: "play", disabled: ui.busy.has("run:" + it.id), run: () => ui.act("run:" + it.id, "schedule-run", { id: it.id },
            { title: "Run it now?", text: it.title, yes: "Run now", danger: ["reboot", "updates-install"].includes(it.action) }).then(reload) },
          { label: "Edit", icon: "pencil", open: edit?.id === it.id, run: () => setEdit(edit?.id === it.id ? null : it) },
          { label: "Delete", icon: "trash-2", danger: true, run: () => ui.act("del:" + it.id, "schedule-delete", { id: it.id }).then(reload) }]} />`
        : !edit && html`<div class="padded"><p class="pnote nopad">Nothing scheduled yet. Start from one of these:</p>
          <div class="presets">${PRESETS.map(p => html`<button class="preset" onClick=${() => setEdit(p)}><${I} n="plus" /><b>${p.title}</b>
            <small>${p.time}</small></button>`)}</div></div>`}
    <//>
  </div>`;
}

const whereOf = (l) => l.remote ? `remote from ${l.host || "?"}` : l.type === "wayland" || l.type === "x11" ? "at the desktop" : l.service;
export function SessionsPanel() {
  const [D, reloadD, derr] = useJSON("sessions", [], 15000);
  return html`<${Panel} id="s-sess" span=${6} title="Who is connected" icon="users">
    ${!D ? html`<${Wait} cls="quiet mx" err=${derr} again=${reloadD} />` : html`
      <div class="side-sub pad">Logged in on the computer</div>
      <${DataList} id="logins" label="Logged in on the computer" items=${D.logins} sort="name" rowKey=${l => l.id} rowName=${l => l.user} empty="Nobody"
        cols=${[
        { id: "name", label: "Person", main: true, get: l => l.user,
          cell: l => html`<${Name} pre=${html`<span class="led ${l.state === "active" ? "ok" : ""}"></span>`} b=${l.user} data />` },
        { id: "where", label: "Where", get: whereOf, cell: l => html`<span class="sm">${whereOf(l)}
          ${l.tty && html` <span class="mono muted" translate="no">${l.tty}</span>`}</span>` },
        { id: "since", label: "Since", get: l => l.since, sort: false,
          cell: l => html`<span class="num sm">${l.since?.split(" ").slice(1, 3).join(" ")}</span>` }]} />
      <div class="side-sub pad">Devices using this dashboard</div>
      <${DataList} id="devices" label="Devices using this dashboard" items=${D.dashboard} sort="-seen" rowKey=${v => v.device} rowName=${v => v.device} cols=${[
        { id: "name", label: "Device", main: true, get: v => v.device,
          cell: v => html`<${Name} pre=${html`<span class="led ${now() - v.last < 30 ? "ok" : ""}"></span>`} b=${v.device} data />` },
        { id: "seen", label: "Last seen", num: true, get: v => v.last, cell: v => now() - v.last < 30 ? "now" : html`<${When} t=${v.last} />` },
        { id: "requests", label: "Requests", num: true, get: v => v.count, cell: v => v.count.toLocaleString(loc()) }]} />
      <p class="pnote">Requests are counted since the dashboard started.</p>`}
  <//>`;
}

export function AlertRulesPanel({ ui }) {
  const [R, reload] = useJSON("alert-rules", [], 0), [v, setV] = useState(null);
  useEffect(() => { if (R) setV(R); }, [R]);
  if (!v) return null;
  const rows = [["gpu_mem", "GPU memory above", "%", 50, 99], ["ram_free_gib", "Free memory below", "GiB", 1, 64],
    ["gpu_temp", "GPU temperature above", "°C", 60, 105],
    ["cpu_temp", "CPU temperature above", "°C", 60, 105], ["disk", "Disk fuller than", "%", 50, 99]];
  const dirty = R && rows.some(([k]) => +v[k] !== R[k]);
  return html`<${Panel} id="s-rules" span=${6} title="Alert rules" icon="bell"
    acts=${dirty && html`<button class="btn sm primary"
    onClick=${() => ui.act("rules", "alert-rules", Object.fromEntries(rows.map(([k]) => [k, +v[k]]))).then(reload)}>Save</button>`}>
    <p class="pnote">When to warn on the dashboard and on your phone.</p>
    <${Rows}>${rows.map(([k, t, u, lo, hi]) => html`<div key=${k}><div class="nm"><b>${t}</b></div>
      <div class="end"><${NumberInput} look="slider" label=${t} min=${lo} max=${hi} step=${1} value=${v[k] === "" ? null : +v[k]}
        onChange=${x => setV({ ...v, [k]: x ?? "" })} /><span class="muted sm w30">${u}</span></div></div>`)}<//>
  <//>`;
}
