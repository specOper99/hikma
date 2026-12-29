/* Hikma dashboard · overview.js */
import { html, useState, useEffect, useRef, useMemo } from "./preact.js";
import { Box, Panel, Toggle, chip, useJSON } from "./components.js";
import { DataList, Name, Rows, When } from "./list.js";
import { Wait } from "./messages.js";
import { ago, api, cap, clock, dur, EV, fmtN, GB, GiB, hasService, I, liveModel, loc, METRICS, mname, modeConfirm, modesFor, now, rgb, svcState, upFor,
  uptime } from "./lib.js";

/* ---------------- what needs a look: the checks as a bar whose parts open their list, and a tile for what went wrong ---------------- */
const TILES = { asks: ["message-circle", "Tools that need your answer"], failed: ["circle-x", "Jobs that failed today"],
  downloads: ["download", "Downloads that failed"], updates: ["refresh-cw", "System updates to install"] };
const checksOf = (group, state) => {
  const p = new URLSearchParams();
  if (group) p.set("checks.f.group", encodeURIComponent(group));
  if (state) p.set("checks.f.state", state);
  return "#health?" + p;
};
export function Attention({ span }) {
  const [G, reload, err] = useJSON("glance", [], 60000);
  useEffect(() => { if (G && !G.t) { const t = setTimeout(reload, 4000); return () => clearTimeout(t); } }, [G]);  // the first round of checks is on its way
  const sum = (k) => G.parts.reduce((n, p) => n + p[k], 0);
  return html`<${Panel} id="attention" span=${span} title="Needs a look" icon="heart-pulse"
    acts=${G?.t && html`<a class="muted sm" href="#health"><${When} t=${G.t} /></a>`}>
    ${!G ? html`<${Wait} cls="quiet mx" err=${err} again=${reload} />` : html`
    ${G.t && html`<nav class="hbar" aria-label="Checks by group">${G.parts.map(p => {
      const bad = p.bad + p.warn;
      return html`<a key=${p.id} class=${p.bad ? "bad" : p.warn ? "warn" : "ok"} style=${{ "--n": p.n }} href=${checksOf(p.id, bad ? "bad,warn" : "")}>
        <span class="hb" aria-hidden="true">${[["bad", p.bad], ["warn", p.warn], ["ok", p.n - bad]].map(([c, n]) => n > 0
          && html`<i class=${c} style=${{ flex: n }}></i>`)}</span>
        <b>${p.id}</b><small>${bad ? `${bad} of ${p.n} to look at` : "all fine"}</small></a>`;
    })}</nav>`}
    <div class="tiles">
      ${G.t && sum("bad") > 0 && html`<a class="tile bad" href=${checksOf("", "bad")}><${I} n="triangle-alert" /><b class="num">${sum("bad")}</b>
        <span>Checks with a problem</span></a>`}
      ${G.tiles.map(t => html`<a class=${"tile " + t.level} href=${t.href} key=${t.id}><${I} n=${TILES[t.id][0]} /><b class="num">${t.n}</b>
        <span>${TILES[t.id][1]}</span></a>`)}
      ${!G.t ? html`<span class="muted sm">Checking…</span>` : !sum("bad") && !G.tiles.length
        && html`<span class="allok"><${I} n="circle-check" c="ok" />${sum("warn") ? "No problems." : "Everything is fine."}</span>`}
    </div>`}
  <//>`;
}

/* ---------------- console (hero) ---------------- */
export function Console({ S, ui, span }) {
  const m = S.machine, g = m.gpu || {};
  const total = g.mem_total || 1, used = g.mem_used || 0;
  const cells = 48;
  const owners = (S.gpu_breakdown || []).filter(b => !b.custom || b.bytes > 0).map((b, i) =>
    ({ ...b, cls: "c" + (b.slot || i + 1), color: `var(--s${b.slot || i + 1})` }));
  // whole cells per owner, by largest remainder, so the ladder adds up to the used share
  const exact = owners.map(o => o.bytes / total * cells);
  const n = exact.map(Math.floor);
  let left = Math.round(used / total * cells) - n.reduce((a, b) => a + b, 0);
  exact.map((v, i) => [v - n[i], i]).sort((a, b) => b[0] - a[0]).forEach(([, i]) => { if (left-- > 0) n[i]++; });
  const ladder = [];
  owners.forEach((o, i) => { for (let k = 0; k < n[i]; k++) ladder.push(o); });
  while (ladder.length < cells) ladder.push(null);
  const summary = owners.map(o => `${o.name} ${GiB(o.bytes)} GiB`).join(", ") + `, free ${GiB(total - used)} GiB`;
  const lvl = (v, warn, bad) => v >= bad ? "bad" : v >= warn ? "warn" : "";
  const reads = [
    ["GPU busy", g.busy, "%", 0, g.busy, 999, 999],
    ["SoC power", g.power, "W", 0, (g.power || 0) / 1.4, 999, 999],
    ["GPU temp", g.temp, "°C", 0, g.temp, 80, 90],
    ["CPU temp", m.cpu.temp, "°C", 0, m.cpu.temp, 85, 95],
    ["System RAM", m.ram.used / 2 ** 30, "GiB", 1, m.ram.used / m.ram.total * 100, 90, 97],
    ["CPU load", m.cpu.load, "", 1, Math.min(100, m.cpu.load / 32 * 100), 999, 999],
  ];
  return html`<${Box} at="p-console" id="p-console" cls="console" span=${span} label="Console">
    <div>
      <div class="lbl"><span>Mode</span></div>
      <div class="modes" role="group" aria-label="Mode">
        ${modesFor(S).map(([id, label, icon, desc]) => html`<button class="mode" aria-pressed=${String(S.mode === id)} disabled=${ui.busy.has("mode")}
            onClick=${() => id === "video" ? ui.videoMode() : ui.act("mode", "mode", { mode: id }, modeConfirm(S, id))}>
          <span class="led"></span><b><${I} n=${icon} />${label}</b><small>${desc}</small></button>`)}
      </div>
      <div class="power"><span>Power</span>
        <div class="seg" role="group" aria-label="Power profile">
          ${["performance", "balanced", "power-saver"].map(p => html`<button aria-pressed=${String(m.power_profile === p)} disabled=${ui.busy.has("power")}
            onClick=${() => m.power_profile !== p && ui.act("power", "power", { profile: p })}>${p === "power-saver" ? "Saver" : cap(p)}</button>`)}
        </div>
      </div>
    </div>
    <div>
      <div class="lbl"><span>GPU memory</span></div>
      <div class="hero"><span class="big num">${GiB(used)}</span><span class="of">/ ${GiB(total)} GiB used</span>
        <span class="pct">${GiB(total - used)} GiB free</span></div>
      <div class="ladder" style=${{ "--cells": cells }} role="img" aria-label=${"GPU memory by owner: " + summary}>
        ${ladder.map(o => html`<i class=${o ? o.cls : ""} title=${o ? `${o.name}: ${GiB(o.bytes)} GiB` : "free"}></i>`)}
      </div>
      <div class="owners">
        ${owners.map(o => html`<span title=${o.detail || (o.estimated ? "Estimated: what's left after the apps that can be measured" : "")}>
          <i style=${{ background: o.color }}></i>${o.name}${o.estimated ? "*" : ""} <b>${GiB(o.bytes)}</b></span>`)}
        <span><i style=${{ background: "var(--led-off)" }}></i>Free <b>${GiB(total - used)}</b></span>
      </div>
    </div>
    <div class="reads-wrap">
      <div class="lbl"><span>Readouts</span><span class="mono faint">${`up ${uptime(m.uptime)}`}</span></div>
      <div class="reads">
        ${reads.map(([label, v, unit, dec, pct, w, b]) => html`<div class="read"><small>${label}</small>
          <b class="num">${v == null ? "–" : Number(v).toFixed(dec)}<span>${unit}</span></b>
          <div class="gauge"><i class=${lvl(pct || 0, w, b)} style=${{ width: Math.max(2, Math.min(100, pct || 0)) + "%" }}></i></div></div>`)}
      </div>
    </div>
  <//>`;
}

/* ---------------- trends (uPlot small multiples, synced crosshair) ---------------- */
let plots = null;  // the library that draws the charts, fetched with the first of them
const library = () => plots ??= new Promise((good, bad) => document.head.append(
  Object.assign(document.createElement("link"), { rel: "stylesheet", href: "/static/vendor/uplot.css" }),
  Object.assign(document.createElement("script"), { src: "/static/vendor/uplot.js", onload: good, onerror: bad })));
export function Chart({ metric, data, stamp }) {
  const box = useRef(), plot = useRef(), latest = useRef(), [hover, setHover] = useState(null);
  const series = useMemo(() => [data.map(r => r[0]), data.map(r => r[metric.k])], [data, metric.k]);
  latest.current = series;
  useEffect(() => {
    const [ar, ag, ab] = rgb("--accent"), accent = `rgb(${ar},${ag},${ab})`;
    const faint = `rgb(${rgb("--faint")})`, line = `rgb(${rgb("--line2")})`;
    const fill = (u) => {
      const g = u.ctx.createLinearGradient(0, u.bbox.top, 0, u.bbox.top + u.bbox.height);
      g.addColorStop(0, `rgba(${ar},${ag},${ab},.32)`); g.addColorStop(1, `rgba(${ar},${ag},${ab},0)`); return g;
    };
    const opts = {
      width: box.current.clientWidth, height: 96, padding: [6, 0, 0, 0], legend: { show: false },
      cursor: { sync: { key: "hikma" }, drag: { x: false, y: false }, points: { size: 7, fill: accent } },
      scales: { x: { time: true }, y: { range: (u, lo, hi) => metric.max ? [0, metric.max] : [Math.max(0, lo - (hi - lo) * .3 - 1), hi + (hi - lo)
        * .2 + 1] } },
      axes: [{ stroke: faint, size: 20, space: 64, gap: 2, ticks: { show: false }, grid: { show: false }, font: "10.5px JetBrains Mono",
               values: (u, v) => v.map(t => clock(t)) },
             { side: 1, stroke: faint, size: 34, space: 28, gap: 4, ticks: { show: false }, font: "10.5px JetBrains Mono",
               grid: { stroke: line, width: 1, dash: [2, 4] }, values: (u, v) => v.map(x => x.toFixed(metric.dec && x < 10 ? 1 : 0)) }],
      series: [{}, { stroke: accent, width: 2, fill, points: { show: false } }],
      hooks: { setCursor: [(u) => setHover(u.cursor.idx == null ? null : u.cursor.idx)] },
    };
    let gone = false, ro = null;
    library().then(() => {
      if (gone) return;
      opts.width = box.current.clientWidth;
      plot.current = new uPlot(opts, latest.current, box.current);
      ro = new ResizeObserver(() => plot.current.setSize({ width: box.current.clientWidth, height: 96 }));
      ro.observe(box.current);
    }, () => { plots = null; });
    return () => { gone = true; ro?.disconnect(); plot.current?.destroy(); plot.current = null; };
  }, [stamp]);
  useEffect(() => { plot.current && plot.current.setData(series); }, [series]);
  const i = hover ?? series[1].length - 1;
  const v = series[1][i];
  return html`<div class="chart">
    <header><small>${metric.label}</small>
      <div><b class="num">${v == null ? "–" : v.toFixed(metric.dec)}<span>${metric.unit}</span></b>
      <em>${hover != null && series[0][i] ? clock(series[0][i]) : "now"}</em></div></header>
    <div class="plot" ref=${box} role="img"
      aria-label=${`${metric.label} over time, now ${v == null ? "unknown" : v.toFixed(metric.dec) + " " + metric.unit}`}></div>
  </div>`;
}
export function Trends({ H, prefs, ui, span, stamp }) {
  const shown = METRICS.filter(m => prefs.metrics.includes(m.id));
  const data = H || [];
  return html`<${Panel} id="trends" span=${span} title="Trends" icon="activity" acts=${html`
      <div class="seg" role="group" aria-label="Chart range">
        ${[[900, "15m"], [3600, "1h"], [21600, "6h"]].map(([v, t]) => html`<button aria-pressed=${String(prefs.range === v)}
          onClick=${() => ui.setPref({ range: v })}>${t}</button>`)}
      </div>`}>
    ${data.length < 2 ? html`<div class="empty"><${I} n="loader-circle" />Collecting samples… the charts fill in over the next minute.</div>`
      : shown.length ? html`<div class="charts" style=${{ "--cols": shown.length <= 4 ? shown.length : shown.length === 5 ? 5 : 3 }}>
        ${shown.map(m => html`<${Chart} key=${m.id + stamp} metric=${m} data=${data} stamp=${stamp} />`)}</div>`
      : html`<div class="empty">No metrics selected. Pick some in Customize.</div>`}
  <//>`;
}

/* ---------------- jobs & gallery ---------------- */
export function Jobs({ S, ui, span }) {
  const c = S.comfy, cs = S.services.find(v => v.name === "comfyui");
  const acts = html`
    ${c.up && html`<button class="btn sm" disabled=${ui.busy.has("comfyfree") || c.running > 0 || c.pending > 0}
        title=${c.running ? "Wait for the job to finish" : "Unload ComfyUI's models now to free memory for chat"}
          onClick=${() => ui.act("comfyfree", "comfy-free", {})}><${I} n="zap" />Free memory</button>`}
    ${c.up && cs && cs.url && html`<a class="btn sm primary" href=${cs.url} target="_blank" rel="noopener"><${I} n="external-link" />Open ComfyUI</a>`}`;
  return html`<${Panel} id="jobs" span=${span} title="Gallery" icon="image" acts=${acts}>
    ${!c.up ? html`<div class="empty"><span class="led"></span>ComfyUI is stopped. Start it in Services or switch to Video mode.</div>`
      : (S.outputs || []).length === 0 ? html`<div class="empty">Nothing made yet. Finished images and videos appear here.</div>` : null}
    ${(S.outputs || []).length > 0 && html`<div class="gallery">
      ${S.outputs.map(o => {
        const src = "/api/output?f=" + encodeURIComponent(o.path);
        return html`<button class="thumb" key=${o.path + o.mtime} title=${`${o.name} · ${GB(o.size)} · ${ago(o.mtime)}`}
          aria-label=${`Open ${o.name}, ${{ video: "video, ", "3d": "3D, " }[o.type] || ""}${ago(o.mtime)}`} onClick=${() => ui.setMedia(o)}>
          ${o.type === "image" ? html`<img src=${src} alt="" loading="lazy" />`
            : o.type === "video" ? html`<video src=${src + "#t=0.5"} muted preload="metadata" playsinline></video>`
            : html`<span class="glb"><${I} n=${o.type === "3d" ? "box" : o.type === "audio" ? "music" : "file-text"} /></span>`}
          <span class="k">${o.type === "video" ? html`<${I} n="play" />video` : o.type === "3d" ? "3D" : ago(o.mtime)}</span></button>`;
      })}</div>`}
  <//>`;
}

/* ---------------- now running: chat and video side by side ---------------- */
export function activityLine(S) {
  const parts = [];
  const cjobs = S.chat_jobs || [];
  if (cjobs.length) parts.push(`Chat: ${cjobs.length > 1 ? cjobs.length + " requests" : cjobs[0].phase}`);
  const r = S.comfy_jobs?.jobs?.find(j => j.state === "running"), p = S.comfy.progress;
  if (r) parts.push(`${cap(r.kind)}: ${p ? Math.round(p.step / p.total * 100) + "%" : "starting"}`);
  return parts.join(" · ");
}
export function ChatSide({ S, ui }) {
  const live = S.models && liveModel(S), jobs = S.chat_jobs || [], recent = S.chat_recent || [];
  const maxSpeed = Math.max(1, ...recent.map(r => r.speed || 0));
  return html`<div class="side">
    <div class="side-h"><${I} n="message-square" /><b>Chat</b>
      <span class="tag ${jobs.length ? "warn" : live ? "ok" : ""}">
        ${!S.models ? "server stopped" : jobs.length ? `${jobs.length} running` : live ? (live.status === "sleeping" ? "asleep" : "idle") : "no model"}</span>
      <span class="grow"></span><span class="muted sm">${live ? mname(live) : ""}</span></div>
    ${jobs.length ? jobs.map(j => {
      const ctxPct = j.ctx ? (j.prompt_tokens + j.decoded) / j.ctx * 100 : 0;
      const readPct = j.prompt_tokens ? j.prompt_done / j.prompt_tokens * 100 : 0;
      return html`<div class="jobcard" key=${j.model + j.slot + j.task}>
        <div class="jc-top"><span class="led warn blink"></span><b>${j.name}</b><span class="tag">${j.phase === "reading" ? "reading prompt" : "writing"}</span>
          <span class="grow"></span><span class="num big2">${j.phase === "reading" ? Math.round(readPct) + "%" : fmtN(j.decoded)}
            <small>${j.phase === "reading" ? "" : " tokens"}</small></span></div>
        <div class="track"><i style=${{ width: (j.phase === "reading" ? readPct : Math.min(100, j.remain != null ? j.decoded / (j.decoded + j.remain) * 100
          : 50)) + "%" }}></i></div>
        <div class="chips">
          ${chip("gauge", j.speed ? `${j.speed} tok/s` : null, "Writing speed right now")}
          ${chip("file-text", `${fmtN(j.prompt_tokens)} prompt tokens`, j.cached ? `${fmtN(j.cached)} reused from cache` : "")}
          ${chip("layers", j.ctx ? `${ctxPct.toFixed(ctxPct < 1 ? 1 : 0)}% of ${Math.round(j.ctx / 1024)}K context` : null)}
          ${chip("clock", j.elapsed ? dur(j.elapsed) : null)}
        </div></div>`;
    }) : html`<div class="quiet">${S.models ? "No chat requests right now." : "The chat server is stopped."}</div>`}
    <div class="side-sub">Recent requests</div>
    ${recent.length ? html`<div class="hist">${recent.slice(0, 6).map(r => html`<div class="hrow" key=${r.t}>
        <time>${clock(r.t)}</time><span class="hn" title=${r.model}>${r.name}</span>
        <span class="mono muted io">${fmtN(r.prompt_tokens)} → ${fmtN(r.gen_tokens)}</span>
        <span class="spd"><i style=${{ width: (r.speed || 0) / maxSpeed * 100 + "%" }}></i><b class="mono">${r.speed ?? "–"}</b></span></div>`)}</div>`
      : html`<div class="quiet">None since the chat server started.</div>`}
  </div>`;
}

export function VideoSide({ S, ui }) {
  const c = S.comfy, cj = S.comfy_jobs, p = c.progress;
  const jobs = cj?.jobs || [], done = cj?.done || [];
  const run = jobs.find(j => j.state === "running"), queued = jobs.filter(j => j.state === "queued");
  const open = (f) => {
    const o = (S.outputs || []).find(x => x.path === f) || { path: f, name: f.split("/").pop(), type: /\.(mp4|webm|mov)$/i.test(f) ? "video"
      : /\.(glb|stl|spz)$/i.test(f) ? "3d" : /\.(wav|mp3|flac)$/i.test(f) ? "audio" : "image", size: 0, mtime: now() };
    ui.setMedia(o);
  };
  const stop = (j) => ui.act("comfy-cancel", "comfy-cancel", { id: j.id }, j.state === "running"
    ? { title: "Stop the running job?", text: "ComfyUI stops after the current step. The partial result is not saved.", yes: "Stop job", danger: true } : null);
  const kindIcon = { video: "film", image: "image", "3d": "box" };
  return html`<div class="side">
    <div class="side-h"><${I} n="film" /><b>Images & video</b><a class="btn sm ghost" href="#create" title="Make a new image or video"><${I} n="plus" />New</a>
      <span class="tag ${run ? "warn" : c.up ? "ok" : ""}">${!c.up ? "ComfyUI stopped" : run ? "generating" : "idle"}</span>
      ${queued.length > 0 && html`<span class="tag">${queued.length} queued</span>`}
      <span class="grow"></span>
      ${queued.length > 0 && html`<button class="btn sm ghost danger" disabled=${ui.busy.has("comfy-clear")}
        onClick=${() => ui.act("comfy-clear", "comfy-clear", {})}><${I} n="eraser" />Clear queue</button>`}
    </div>
    ${run ? html`<div class="jobcard">
        <div class="jc-top"><span class="led warn blink"></span><${I} n=${kindIcon[run.kind] || "image"} />
          <b title=${run.models.join(", ")}>${run.models[0] || c.model || "Workflow"}</b>
          <span class="grow"></span><span class="num big2">${p ? Math.round(p.step / p.total * 100) : 0}<small>%</small></span></div>
        <div class="track"><i style=${{ width: (p ? p.step / p.total * 100 : 2) + "%" }}></i></div>
        <div class="steps-line"><span>${p ? `step ${p.step}/${p.total}` : "loading models…"}${c.elapsed ? ` · ${dur(c.elapsed)} so far` : ""}</span>
          <span>${p && p.eta != null ? `~${dur(p.eta)} left` : ""}</span></div>
        ${run.prompt && html`<p class="prompt" translate="no" dir="auto" title=${run.prompt}>${run.prompt}</p>`}
        <div class="chips">
          ${chip("dices", run.seed, "Seed")}${chip("layers", run.steps && `${run.steps} steps`)}${chip("maximize-2", run.size)}
            ${chip("film", run.frames && `${run.frames} frames`)}
          ${run.loras.map(l => chip("wand-sparkles", l.length > 28 ? l.slice(0, 26) + "…" : l, "LoRA: " + l))}
          ${chip("download", run.output, "Saved as")}
        </div>
        <div class="jc-acts"><button class="btn sm danger" disabled=${ui.busy.has("comfy-cancel")} onClick=${() => stop(run)}>
          <${I} n="octagon-x" />Stop job</button></div>
      </div>` : html`<div class="quiet">${c.up ? "Nothing generating right now." : "Start ComfyUI in Services or switch to Video mode."}</div>`}
    ${queued.length > 0 && html`<div class="side-sub">Up next</div><div class="hist">${queued.map((j, i) => html`<div class="hrow q" key=${j.id}>
        <span class="qn mono">${i + 1}</span><${I} n=${kindIcon[j.kind] || "image"} /><span class="hn" title=${j.prompt || ""}>${j.models[0] || "Workflow"}
          ${j.prompt ? html`<small> · ${j.prompt}</small>` : ""}</span>
        <button class="btn sm icon ghost" title="Remove from the queue" aria-label="Remove from the queue" onClick=${() => stop(j)}>
          <${I} n="trash-2" /></button></div>`)}</div>`}
    <div class="side-sub">Recent jobs</div>
    ${done.length ? html`<div class="hist">${done.slice(0, 6).map(j => html`<div class="hrow" key=${j.id}>
        <${I} c=${j.status === "success" ? "ok" : j.status === "interrupted" ? "warn" : "bad"}
          n=${j.status === "success" ? "circle-check" : j.status === "interrupted" ? "octagon-x" : "circle-x"} label=${j.status} />
        <time>${j.t ? clock(j.t) : ""}</time>
        <span class="hn" title=${(j.prompt || "") + "\n" + j.models.join(", ")}>${j.models[0] || j.kind}</span>
        <span class="mono muted io">${j.took ? dur(j.took) : ""}</span>
        ${j.files[0] ? html`<button class="btn sm icon ghost" title=${"Open " + j.files[0]} aria-label=${"Open " + j.files[0]}
          onClick=${() => open(j.files[0])}><${I} n=${kindIcon[j.kind] === "film" ? "play" : "image"} /></button>` : html`<span class="spacer34"></span>`}
        <button class="btn sm icon ghost" title="Run again with a new seed" aria-label="Run again with a new seed"
          disabled=${ui.busy.has("comfy-rerun") || !c.up}
          onClick=${() => ui.act("comfy-rerun", "comfy-rerun", { id: j.id, new_seed: true })}><${I} n="repeat" /></button></div>`)}</div>`
      : html`<div class="quiet">No finished jobs since ComfyUI started.</div>`}
  </div>`;
}

export function Now({ S, ui, span }) {
  return html`<${Box} at="p-now" id="p-now" cls=${"now" + (hasService(S, "comfyui") ? "" : " single")} span=${span} label="Now running">
    <${ChatSide} S=${S} ui=${ui} />${hasService(S, "comfyui") && html`<${VideoSide} S=${S} ui=${ui} />`}
  <//>`;
}

/* ---------------- chat models ---------------- */
export function Models({ S, ui, span }) {
  const live = S.models && liveModel(S);
  return html`<${Panel} id="models" span=${span} title="Chat models" icon="message-square"
    acts=${html`<span class="tag ${live ? "ok" : ""}">${!S.models ? "server stopped" : live ? mname(live) : "none loaded"}</span>`}>
    <p class="pnote">One at a time. Idle models sleep after 30 min and wake on the next message.</p>
    ${!S.models ? html`<div class="empty">Start the chat server to manage models.</div>` : html`<${Rows}>
      ${S.models.map(x => {
        const st = x.status, b = ui.busy.has("model:" + x.id);
        const cls = { loaded: "ok", loading: "warn", sleeping: "acc" }[st] || "";
        const word = { loaded: "loaded", loading: "loading", sleeping: "asleep", unloaded: "" }[st] ?? st;
        return html`<div key=${x.id}>
          <span class="led ${cls} ${st === "loading" || b ? "blink" : ""}"></span>
          <div class="nm"><b title=${x.id}>${mname(x)}${word && html`<span class="tag ${cls}">${b ? "working" : word}</span>`}</b>
            <small class="mono">${[x.id, x.quant, x.size ? GB(x.size) : null, x.ctx ? `${Math.round(x.ctx / 1024)}K ctx` : null,
              x.speed ? `${Math.round(x.speed)} tok/s` : null].filter(Boolean).join("  ·  ")}</small></div>
          <div class="end">
            <button class=${"btn sm icon ghost star" + (S.settings?.default_model === x.id ? " on" : "")}
              aria-pressed=${String(S.settings?.default_model === x.id)}
              title=${S.settings?.default_model === x.id ? "Chat mode loads this model" : "Make this the model Chat mode loads"}
                aria-label=${"Default model for Chat mode: " + mname(x)}
              disabled=${ui.busy.has("settings")}
                onClick=${() => S.settings?.default_model !== x.id && ui.act("settings", "settings", { default_model: x.id })}><${I} n="star" /></button>
            ${st === "unloaded"
            ? html`<button class="btn sm" disabled=${b} onClick=${() => ui.act("model:" + x.id, "model", { model: x.id, action: "load" },
                live ? { title: `Load ${mname(x)}?`, text: `This unloads ${mname(live)}. Loading takes up to a minute.`, yes: "Load" } : null)}
                aria-label=${"Load " + mname(x)}>Load</button>`
            : html`<button class="btn sm danger" disabled=${b} onClick=${() => ui.act("model:" + x.id, "model", { model: x.id, action: "unload" })}
              aria-label=${"Unload " + mname(x)}>Unload</button>`}
          </div>
        </div>`;
      })}<//>`}
  <//>`;
}

/* ---------------- services ---------------- */
export function Services({ S, ui, span }) {
  const allBusy = ui.busy.has("svc:all");
  const acts = html`<button class="btn sm" disabled=${allBusy} onClick=${() => ui.act("svc:all", "service", { name: "all", action: "start" })}>
    <${I} n="play" />Start all</button>
    <button class="btn sm danger" disabled=${allBusy} onClick=${() => ui.act("svc:all", "service", { name: "all", action: "stop" }, modeConfirm(S, "off"))}>
      <${I} n="circle-stop" />Stop all</button>`;
  return html`<${Panel} id="services" span=${span} title="Services" icon="layers" acts=${acts}>
    <${Rows}>${S.services.map(v => {
      const [cls, word, pulsing] = svcState(v);
      const running = v.active === "active" || v.active === "activating";
      const b = ui.busy.has("svc:" + v.name) || allBusy;
      const timer = v.name === "comfy-idle";
      return html`<div key=${v.name}>
        <span class="led ${cls} ${pulsing || b ? "blink" : ""}" title=${word}></span>
        <div class="nm"><b>${v.label}<span class="tag ${cls}">${b ? "working" : word}</span></b>
          <small>${[v.detail, running && !timer ? upFor(v.since) : ""].filter(Boolean).join(" · ")}</small></div>
        <div class="end">
          ${v.boot_editable && html`<span title="Start automatically when the computer boots"
            style="display:inline-flex;gap:6px;align-items:center;font-size:12px" class="muted">boot
            <${Toggle} checked=${v.boot} disabled=${ui.busy.has("boot:" + v.name)} label=${`${v.label} starts at boot`}
              onChange=${(on) => ui.act("boot:" + v.name, "boot", { name: v.name, on })} /></span>`}
          ${v.url && running && !timer && html`<a class="btn sm icon ghost" href=${v.url} target="_blank" rel="noopener" title=${"Open " + v.label}
            aria-label=${"Open " + v.label}><${I} n="external-link" /></a>`}
          ${running && !timer && html`<button class="btn sm icon ghost" disabled=${b} title="Restart" aria-label=${"Restart " + v.label}
            onClick=${() => ui.act("svc:" + v.name, "service", { name: v.name, action: "restart" })}><${I} n="rotate-cw" /></button>`}
          ${running ? html`<button class="btn sm icon ghost danger" disabled=${b} title=${timer ? "Turn off" : "Stop"}
            aria-label=${(timer ? "Turn off " : "Stop ") + v.label}
                onClick=${() => ui.act("svc:" + v.name, "service", { name: v.name, action: "stop" },
                  timer ? null : { title: `Stop ${v.label}?`, text: `It stays off until you press Start${v.boot ? " or the computer restarts" : ""}.`,
                  yes: "Stop", danger: true })}><${I} n="square" /></button>`
            : html`<button class="btn sm primary" disabled=${b} onClick=${() => ui.act("svc:" + v.name, "service", { name: v.name, action: "start" })}>
              <${I} n="play" />${timer ? "Turn on" : "Start"}</button>`}
          <button class="btn sm icon ghost" title="Logs" aria-label=${v.label + " logs"} onClick=${() => ui.openLogs(v.name)}><${I} n="file-text" /></button>
        </div></div>`;
    })}<//>
  <//>`;
}

/* ---------------- activity ---------------- */
export function Activity({ S, span }) {
  const evs = S.events || [];
  return html`<${Panel} id="activity" span=${span} title="Activity" icon="history"
    acts=${evs.length ? html`<span class="tag">${evs.length} recent</span>` : null}>
    ${evs.length ? html`<div class="feed" role="group" aria-label="Activity" tabindex="0">${evs.map(e => {
      const [cls, icon] = EV[e.kind] || ["", "info"];
      return html`<div class="ev" key=${e.t + e.text}><time datetime=${new Date(e.t * 1000).toISOString()} title=${new Date(e.t * 1000).toLocaleString(loc())}>
        ${now() - e.t > 86400 ? ago(e.t) : clock(e.t)}</time>
        <${I} c=${cls} n=${icon} />
        <div>${e.text}<small>${e.source === "detected" ? "noticed by the dashboard" : e.source}</small></div></div>`;
    })}</div>` : html`<div class="empty">Nothing yet. Actions and jobs will show up here.</div>`}
  <//>`;
}

/* ---------------- sharing & devices ---------------- */
export const OS_ICON = { windows: "laptop", macOS: "laptop", android: "smartphone", iOS: "smartphone", linux: "monitor" };
export function Network({ S, ui, span }) {
  return html`<${Panel} id="network" span=${span} title="Sharing & devices" icon="network">
    <p class="pnote">Only your own Tailscale devices can open these.</p>
    <${Rows}>
      ${S.shares.map(sh => html`<div key=${sh.name}>
        <div class="nm"><b>${sh.label}</b>
          <small class="mono">${sh.on && sh.url ? html`<a href=${sh.url} target="_blank" rel="noopener">
          ${sh.url.replace("https://", "")}</a>` : "not shared"}</small></div>
        <div class="end">${sh.locked ? html`<span class="tag" title="Change with: hikma share dashboard on|off">always on</span>`
          : html`<${Toggle} checked=${sh.on} disabled=${ui.busy.has("share:" + sh.name)} label=${"Share " + sh.label}
              onChange=${(on) => ui.act("share:" + sh.name, "share", { name: sh.name, on }, on ? null : { title: `Stop sharing ${sh.label}?`,
                text: "Your other devices can't open it until you turn sharing back on.", yes: "Stop sharing", danger: true })} />`}</div></div>`)}
      <div><div class="nm"><b translate="no">Tailscale SSH</b><small class="mono" translate="no">ssh ${S.host ? S.host.split(".")[0] : ""}</small></div>
        <div class="end"><${Toggle} checked=${S.ssh} disabled=${ui.busy.has("ssh")} label="Tailscale SSH"
          onChange=${(on) => ui.act("ssh", "ssh", { on }, on ? null : { title: "Turn off Tailscale SSH?",
            text: "You won't be able to log in to this machine from your other devices.", yes: "Turn off", danger: true })} /></div></div>
    <//>
    <div class="sub">Your devices</div>
    <${DataList} id="tailnet" label="Your devices" items=${S.devices || []} sort="-seen" rowKey=${d => d.name} rowName=${d => d.name} cols=${[
      { id: "name", label: "Device", main: true, get: d => d.name, text: d => `${d.name} ${d.os}`,
        cell: d => html`<${Name} pre=${html`<${I} n=${OS_ICON[d.os] || "monitor"} />`} b=${d.name} data
          small=${d.os && html`<span translate="no">${d.os}</span>`} />` },
      { id: "seen", label: "Last seen", num: true, get: d => d.online ? 9e12 : Date.parse(d.last_seen) > 0 ? Date.parse(d.last_seen) / 1000 : null,
        text: d => d.online ? "online" : "",
        cell: d => d.online ? html`<span class="tag ok">online</span>` : Date.parse(d.last_seen)
          > 0 ? html`<${When} t=${Date.parse(d.last_seen) / 1000} />` : html`<span class="muted">offline</span>` }]} />
  <//>`;
}

/* ---------------- phone alerts ---------------- */
export function Alerts({ S, ui, span }) {
  const n = S.notify;
  if (!n) return null;
  const onPhone = /Android/i.test(navigator.userAgent);
  const copy = (t, what) => (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(() => ui.say(`${what} copied`),
    () => ui.say(t));
  const b = ui.busy.has("notify");
  return html`<${Panel} id="alerts" span=${span} title="Phone alerts" icon="bell"
      acts=${html`<span class="tag ${!n.server_up ? "bad" : n.enabled ? "ok" : ""}">${!n.server_up ? "server stopped" : n.enabled ? "on" : "off"}</span>`}>
    <p class="pnote">Pushes to the ntfy app on your Android phone, privately over Tailscale.</p>
    <${Rows}>
      <div><div class="nm"><b>Send alerts</b></div>
        <${Toggle} checked=${n.enabled} disabled=${b} label="Phone alerts on" onChange=${(on) => ui.act("notify", "notify", { enabled: on })} /></div>
      ${Object.entries(n.kind_labels).map(([k, label]) => html`<div key=${k}><div class="nm">${label}</div>
        <${Toggle} checked=${n.kinds[k]} disabled=${b || !n.enabled} label=${label}
          onChange=${(on) => ui.act("notify", "notify", { kinds: { [k]: on } })} /></div>`)}
      <div><div class="nm">Skip jobs shorter than</div>
        <select class="sel" id="minjob" aria-label="Skip jobs shorter than" disabled=${b || !n.enabled || !n.kinds.job_done}
          onChange=${(e) => ui.act("notify", "notify", { min_job_seconds: Number(e.currentTarget.value) })}>
          ${[[0, "no limit"], [60, "1 minute"], [300, "5 minutes"], [900, "15 minutes"]].map(([v, t]) =>
            html`<option value=${v} selected=${n.min_job_seconds === v}>${t}</option>`)}
        </select></div>
    <//>
    <details class="setup" open=${!localStorage.ntfySetupDone}>
      <summary><${I} n="chevron-down" />Set up your phone</summary>
      <ol class="steps">
        <li>Install <b>ntfy</b> from Google Play or F-Droid, and keep <b>Tailscale</b> on.</li>
        <li>${onPhone ? html`Tap <b>Subscribe on this phone</b> below.`
          : html`In the app tap <b>+</b>, turn on <b>Use another server</b>, then paste the server and topic.`}</li>
        <li>Press <b>Send test</b>. Let ntfy run in the background so alerts arrive instantly.</li>
      </ol>
      <div class="kv"><span>Server</span><code>${n.server}</code><button class="btn sm ghost" onClick=${() => copy(n.server, "Server address")}>
        <${I} n="copy" />Copy</button></div>
      <div class="kv"><span>Topic</span><code title="Acts as a password">${n.topic}</code><button class="btn sm ghost" onClick=${() => copy(n.topic, "Topic")}>
        <${I} n="copy" />Copy</button></div>
    </details>
    <${Rows}><div style="justify-content:flex-end">
      ${onPhone && html`<a class="btn sm primary" href=${n.deep_link} onClick=${() => { localStorage.ntfySetupDone = "1"; }}>Subscribe on this phone</a>`}
      <button class="btn sm" disabled=${ui.busy.has("notify-test") || !n.server_up} onClick=${() => {
        localStorage.ntfySetupDone = "1"; ui.act("notify-test", "notify-test", {});
      }}><${I} n="bell" />Send test</button>
    </div><//>
  <//>`;
}

/* ---------------- storage & help ---------------- */
export function Storage({ S, span }) {
  const d = S.machine.disk, pct = (n) => Math.max(0.6, n / d.total * 100);
  const lv = d.used / d.total > .9 ? "bad" : d.used / d.total > .8 ? "warn" : "";
  return html`<${Panel} id="storage" span=${span} title="Storage" icon="hard-drive" acts=${html`<span class="tag">${GB(d.total - d.used)} free</span>`}>
    <div class="meter"><div class="ln"><b>Whole disk</b><span>${GB(d.used)} / ${GB(d.total)}</span></div>
      <div class="bar"><i class=${lv} style=${{ width: pct(d.used) + "%" }}></i></div></div>
    ${(S.storage || []).length ? S.storage.map(i => html`<div class="meter" key=${i.name} title=${i.path}>
      <div class="ln"><span>${i.name}</span><span>${GB(i.bytes)}</span></div>
        <div class="bar"><i style=${{ width: pct(i.bytes) + "%", background: "var(--faint)" }}></i></div></div>`)
      : html`<div class="empty">Measuring folder sizes… (updates every 30 min)</div>`}
  <//>`;
}
export function Help({ span, ui }) {
  const o = location.origin;
  const text = `hikma status              # everything at a glance (--json for scripts)
hikma mode video          # chat | video | on | off
hikma models              # full model names and their short handles
hikma load qwen4          # load / unload a chat model by handle
hikma events              # who changed what, and when
hikma notify test         # phone alert check
hikma help                # every command

curl -s ${o}/api/status
curl -s -X POST ${o}/api/mode -H 'X-Hikma: 1' \\
     -H 'Content-Type: application/json' -d '{"mode":"video"}'`;
  return html`<${Panel} id="help" span=${span} title="Command line & API" icon="terminal"
      acts=${html`<button class="btn sm ghost" onClick=${() => navigator.clipboard?.writeText(text).then(() => ui.say("Copied"))}>
        <${I} n="copy" />Copy</button>`}>
    <p class="pnote">Any Claude session on this machine can run <code class="mono">hikma</code>. From other devices: Tailscale SSH, or the web API.</p>
    <pre class="code" role="group" aria-label="Command line & API" tabindex="0">${text}</pre>
  <//>`;
}
