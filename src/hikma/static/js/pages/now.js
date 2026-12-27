/* Hikma dashboard · pages/now.js: everything that is running, in one place, with what it cost and when it should end */
import { html, useState, useEffect } from "../preact.js";
import { Panel, Seg, Toggle, chip, useJSON } from "../components.js";
import { GiB, I, KIND_ICON, clock, dur, fmtN } from "../lib.js";

const cost = (v, price) => v != null && price && v / 1000 * price >= 0.01 ? ` · ≈ ${(v / 1000 * price).toFixed(2)}` : "";
export const energy = (v, price) => v == null ? null : (v >= 1000 ? (v / 1000).toFixed(2) + " kWh" : v.toFixed(v < 10 ? 1 : 0) + " Wh") + cost(v, price);
/* what past runs of the same thing took: one sentence, or nothing before the first run */
export const usualText = (u) => !u ? null : u.runs < 2 || u.took_min === u.took_max ? `The last run took ${dur(u.took)}` : `Past runs took ${dur(u.took_min)} to ${dur(u.took_max)}`;
const using = (g) => g.using.map((u, i) => html`${i > 0 && " · "}<span>${u.text}</span>`);
const leftText = (left, usual) => left == null ? null : left > 0 ? `about ${dur(left)} left` : usual ? "longer than its past runs" : null;

/* who has the GPU: the booking, with a way to make and end one */
/* the usual reasons to book the GPU: one touch, or one's own words */
const WHYS = ["Testing a model", "Making a video", "Making pictures", "Speech work", "Maintenance"];
export function Booking({ g, ui, reload }) {
  const [open, setOpen] = useState(false), [minutes, setMinutes] = useState(30), [why, setWhy] = useState(""), [picked, setPicked] = useState("");
  const c = g?.claim;
  const book = () => ui.act("gpu-claim", "gpu-claim", { minutes, why }).then(() => { setOpen(false); setWhy(""); setPicked(""); reload(); });
  return html`<section class="panel booking" data-span="12" aria-label="GPU booking">
    <div class="bk-line"><span class=${"led " + (c ? "warn" : g?.free ? "ok" : "warn blink")}></span>
      <div class="nm"><b>${c ? html`Booked by <span translate="no">${c.by}</span> until ${clock(c.until)}` : g?.free ? "The GPU is free" : "The GPU is in use"}</b>
        <small>${c?.why ? html`<span translate="no" dir="auto">${c.why}</span>` : c ? "While it is booked, Hikma starts nothing on the GPU for anybody else." : g?.using?.length ? using(g)
          : "Book it to keep tools, scheduled actions and other sessions from starting something while you work."}</small></div>
      ${c ? html`<button class="btn sm" disabled=${ui.busy.has("gpu-release")} onClick=${() => ui.act("gpu-release", "gpu-release", { id: c.id }).then(reload)}><${I} n="check" />End the booking</button>`
        : html`<button class="btn sm" aria-expanded=${String(open)} onClick=${() => setOpen(!open)}><${I} n="calendar-clock" />Book the GPU</button>`}</div>
    ${c && g.using?.length > 0 && html`<p class="pnote">${using(g)}</p>`}
    ${open && !c && html`<div class="bk-form"><${Seg} label="For how long" value=${minutes} onChange=${setMinutes} options=${[[15, "15 min"], [30, "30 min"], [60, "1 h"], [120, "2 h"], [240, "4 h"]]} />
      <div class="pks" role="group" aria-label="What for">${WHYS.map(w => html`<button type="button" class="pk" key=${w} aria-pressed=${String(picked === w)}
        onClick=${e => { const on = picked !== w; setPicked(on ? w : ""); setWhy(on ? e.currentTarget.textContent.trim() : ""); }}>${w}</button>`)}</div>
      <input class="inp" maxlength="120" placeholder="What for (others see this)" aria-label="What for" value=${why} onInput=${e => { setPicked(""); setWhy(e.currentTarget.value); }} onKeyDown=${e => e.key === "Enter" && book()} />
      <button class="btn primary" disabled=${ui.busy.has("gpu-claim")} onClick=${book}>Book</button></div>`}
  </section>`;
}

/* the picture as it forms: asked for again only when a newer one has come */
function Shot({ t }) {
  const [img, setImg] = useState(null);
  useEffect(() => { let live = true; fetch("/api/preview", { cache: "no-store" }).then(r => r.json()).then(d => { if (live && d.image) setImg(d.image); }).catch(() => {}); return () => { live = false; }; }, [t]);
  return img && html`<img class="shot" src=${img} alt="The picture so far" />`;
}

function JobCard({ j, c, price, ui, preview }) {
  const p = j.progress, pct = p ? p.step / p.total * 100 : 2;
  const left = p?.eta != null && !j.usual ? p.eta : j.left;
  return html`<div class="jobcard">
    <div class="jc-top"><span class="led warn blink"></span><${I} n=${KIND_ICON[j.kind] || "image"} /><b translate="no">${j.label}</b>${j.of_tool && html`<span class="tag">step of a tool</span>`}
      <span class="grow"></span><span class="num big2">${Math.round(pct)}<small>%</small></span></div>
    <div class="track"><i style=${{ width: pct + "%" }}></i></div>
    ${preview?.on && preview.t && preview.job === j.id && html`<${Shot} t=${preview.t} />`}
    <div class="steps-line"><span>${p ? `step ${p.step}/${p.total}` : j.quiet ? "working on a step" : "loading models…"}${j.elapsed ? ` · ${dur(j.elapsed)} so far` : ""}</span><span>${leftText(left, j.usual) || ""}</span></div>
    <div class="chips">
      ${chip("memory-stick", j.held ? `${GiB(j.held)} GiB held` : null, "Memory ComfyUI holds right now")}
      ${chip("arrow-up", j.peak ? `${GiB(j.peak)} GiB peak` : null, "The most memory this job has held")}
      ${chip("timer", j.step_s ? `${Math.round(j.step_s)} s a step` : null, j.usual?.step_s ? `In past runs a step took ${Math.round(j.usual.step_s)} s` : "Time for one step")}
      ${chip("zap", energy(j.wh, price), "Energy the chip has used for this job")}
      ${chip("history", usualText(j.usual))}
    </div>
    ${!j.of_tool && html`<div class="jc-acts"><button class="btn sm danger" disabled=${ui.busy.has("comfy-cancel")} onClick=${() => ui.act("comfy-cancel", "comfy-cancel", { id: j.id },
      { title: "Stop the running job?", text: "ComfyUI stops after the current step. The partial result is not saved.", yes: "Stop job", danger: true })}><${I} n="octagon-x" />Stop job</button></div>`}
  </div>`;
}

function ToolCard({ r, price }) {
  return html`<div class="jobcard">
    <div class="jc-top"><span class="led warn blink"></span><${I} n=${r.icon || "workflow"} /><b translate="no">${r.label}</b>${r.gpu && html`<span class="tag">uses the GPU</span>`}
      <span class="grow"></span>${r.progress != null && html`<span class="num big2">${Math.round(r.progress)}<small>%</small></span>`}</div>
    ${r.progress != null && html`<div class="track"><i style=${{ width: r.progress + "%" }}></i></div>`}
    <div class="steps-line"><span translate="no" dir="auto">${r.text || ""}</span><span>${leftText(r.left, r.usual) || ""}</span></div>
    ${r.ask && html`<a class="asknote" href="#tools"><${I} n="message-circle" /><span>It waits for your answer:</span> <span translate="no" dir="auto">${r.ask}</span></a>`}
    <div class="chips">
      ${chip("clock", r.started ? `since ${clock(r.started)}` : null)}
      ${chip("zap", energy(r.wh, price), "Energy the chip has used since this started")}
      ${chip("arrow-down", r.free_low != null ? `${GiB(r.free_low)} GiB free at the lowest` : null, "The least free memory while this ran")}
      ${chip("history", usualText(r.usual))}
      <a class="chip link" href="#tools"><${I} n="arrow-right" />Open in Tools</a>
    </div></div>`;
}

function ChatCard({ j }) {
  const ctx = j.ctx ? (j.prompt_tokens + j.decoded) / j.ctx * 100 : 0, read = j.prompt_tokens ? j.prompt_done / j.prompt_tokens * 100 : 0;
  return html`<div class="jobcard">
    <div class="jc-top"><span class="led warn blink"></span><${I} n="message-square" /><b translate="no">${j.name}</b><span class="tag">${j.phase === "reading" ? "reading prompt" : "writing"}</span>
      <span class="grow"></span><span class="num big2">${j.phase === "reading" ? Math.round(read) + "%" : fmtN(j.decoded)}<small>${j.phase === "reading" ? "" : " tokens"}</small></span></div>
    <div class="track"><i style=${{ width: (j.phase === "reading" ? read : Math.min(100, j.remain != null ? j.decoded / (j.decoded + j.remain) * 100 : 50)) + "%" }}></i></div>
    <div class="chips">
      ${chip("gauge", j.speed ? `${j.speed} tok/s` : null, "Writing speed right now")}
      ${chip("file-text", `${fmtN(j.prompt_tokens)} prompt tokens`, j.cached ? `${fmtN(j.cached)} reused from cache` : "")}
      ${chip("layers", j.ctx ? `${ctx.toFixed(ctx < 1 ? 1 : 0)}% of ${Math.round(j.ctx / 1024)}K context` : null)}
      ${chip("clock", j.elapsed ? dur(j.elapsed) : null)}
    </div></div>`;
}

const DONE = { true: ["circle-check", "ok"], false: ["circle-x", "bad"] };
export function Ledger({ rows, price }) {
  if (!rows?.length) return html`<div class="quiet mx">Nothing has finished yet. Each finished job and tool run is kept here with its time, memory and energy.</div>`;
  return html`<div class="table ledger"><div class="tr th"><span>Finished</span><span>Took</span><span>Peak memory</span><span>Energy</span></div>
    ${rows.map(r => { const [ic, cls] = r.status === "cancelled" || r.status === "interrupted" ? ["octagon-x", "warn"] : DONE[!!r.ok];
      return html`<div class="tr" key=${r.t + r.name}><span class="nm"><b><svg class=${"i " + cls} width="16" height="16" aria-hidden="true"><use href=${"/static/icons.svg?v=10#" + ic} /></svg> <span translate="no">${r.label || r.name}</span></b>
        <small>${clock(r.t)} · ${r.kind === "tool" ? "tool" : r.what || "job"}${r.step_of ? " · step of a tool" : ""}</small></span>
        <span class="num">${dur(r.took || 0)}</span><span class="num">${r.peak ? GiB(r.peak) + " GiB" : "–"}</span><span class="num">${energy(r.wh) || "–"}${cost(r.wh, price) && html`<small class="cost">${cost(r.wh, price)}</small>`}</span></div>`; })}</div>`;
}

export function NowPage({ S, ui }) {
  const [D, reload] = useJSON("now", [], 3000);
  if (!D) return html`<div class="pagemsg">Loading…</div>`;
  const m = D.memory || {}, idle = !D.job && !D.tools.length && !D.chat.length && !D.tasks.length;
  return html`<div class="grid page">
    <div class="pagehead"><h1>Now</h1><p class="muted">Everything that is running, what it has used so far and when it should end. Looking here takes nothing from the work: every figure is one Hikma already keeps.</p></div>
    <${Booking} g=${D.gpu} ui=${ui} reload=${reload} />
    ${D.slow.length > 0 && html`<section class="panel" data-span="12"><div class="ph"><h2><${I} n="gauge" />Why it is slow</h2></div>
      <div class="rows">${D.slow.map(r => html`<div key=${r.key}><${I} n="triangle-alert" /><div class="nm"><span>${r.text}</span></div></div>`)}</div></section>`}
    <section class="panel" data-span="12"><div class="ph"><h2><${I} n="activity" />Running now</h2>
        <div class="acts"><label class="row sm" title="Shows the picture forming, for jobs queued from Create. Each step takes a little longer, so it is off unless you turn it on.">
            <${Toggle} checked=${D.preview?.on} disabled=${ui.busy.has("live-preview")} onChange=${v => ui.act("live-preview", "live-preview", { on: v }).then(reload)} label="Live preview" />Live preview</label>
          ${D.watts != null && html`<span class="tag" title="Power the chip draws right now">${Math.round(D.watts)} W</span>`}
          ${m.total && html`<span class="tag" title="Memory in use">${GiB(m.used)} / ${GiB(m.total)} GiB</span>`}</div></div>
      <div class="nowlist">
        ${idle && html`<div class="quiet">Nothing is running.</div>`}
        ${D.chat.map(j => html`<${ChatCard} key=${"c" + j.model + j.slot} j=${j} />`)}
        ${D.job && html`<${JobCard} j=${D.job} c=${S.comfy} price=${D.price} ui=${ui} preview=${D.preview} />`}
        ${D.tools.map(r => html`<${ToolCard} key=${r.id} r=${r} price=${D.price} />`)}
        ${D.tasks.map(t => html`<div class="jobcard" key=${t.id}><div class="jc-top"><span class="led warn blink"></span><${I} n="download" /><b translate="no">${t.title}</b><span class="grow"></span>
            ${t.progress != null && html`<span class="num big2">${Math.round(t.progress)}<small>%</small></span>`}</div>
          ${t.progress != null && html`<div class="track"><i style=${{ width: t.progress + "%" }}></i></div>`}
          ${t.detail && html`<div class="steps-line"><span translate="no">${t.detail}</span></div>`}</div>`)}
      </div></section>
    ${D.waiting.length > 0 && html`<${Panel} id="now-wait" span=${12} title="Waiting" icon="hourglass">
      <div class="rows">${D.waiting.map((w, i) => html`<div key=${w.kind + w.id}><span class="qn mono">${i + 1}</span><div class="nm"><b translate="no">${w.label}</b>
        <small>${w.kind === "held" ? `held until ${clock(w.due)}` : w.kind === "tool" ? (w.at ? `tool, not before ${clock(w.at)}` : w.after ? "tool, after the step before it" : "tool, in the queue") : "ComfyUI job, in the queue"}</small></div></div>`)}</div><//>`}
    <${Panel} id="now-done" span=${12} title="Finished lately" icon="history"><${Ledger} rows=${D.recent} price=${D.price} /><//>
  </div>`;
}
