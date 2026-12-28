/* Hikma dashboard · pages/beside.js: the same prompts to two chat models, side by side (Models page) */
import { html, useState } from "../preact.js";
import { Panel, useJSON } from "../components.js";
import { DataList, Name, When } from "../list.js";
import { GB, I } from "../lib.js";
import { Rich } from "./chat.js";

const STATE = { running: ["acc", "running"], failed: ["bad", "failed"], stopped: ["warn", "stopped"] };

/* The owner's own questions. `list` is the edited copy; null while nothing was changed. */
function Prompts({ B, ui, reload }) {
  const [list, setList] = useState(null);
  const cur = list || B.prompts;
  const put = (i, v) => setList(cur.map((p, k) => k === i ? v : p));
  const save = (prompts) => ui.act("sbs-prompts", "side-by-side-prompts", { prompts }).then(() => { setList(null); reload(); });
  return html`<details class="sbs-prompts"><summary>${`Your prompts (${cur.length})`}</summary>
    ${!B.own && !list && html`<p class="pnote nopad">These are examples. Put your own here: the questions you really ask.</p>`}
    ${cur.map((p, i) => html`<div class="sbs-p" key=${i}><textarea class="ta" rows="2" dir="auto" maxlength="4000" aria-label=${"Prompt " + (i + 1)} value=${p}
      onInput=${e => put(i, e.currentTarget.value)}></textarea>
      <button class="btn sm icon ghost" title="Remove this prompt" aria-label=${"Remove prompt " + (i + 1)}
        onClick=${() => setList(cur.filter((_, k) => k !== i))}><${I} n="x" /></button></div>`)}
    <div class="sbs-acts"><button class="btn sm ghost" disabled=${cur.length >= B.max} onClick=${() => setList([...cur, ""])}>
      <${I} n="plus" />Add a prompt</button>
      ${list && html`<button class="btn sm primary" disabled=${ui.busy.has("sbs-prompts")} onClick=${() => save(list)}><${I} n="check" />Save</button>
        <button class="btn sm ghost" onClick=${() => setList(null)}>Cancel</button>`}
      ${B.own && !list && html`<button class="btn sm ghost" disabled=${ui.busy.has("sbs-prompts")}
        onClick=${() => save([])}>Back to the examples</button>`}</div></details>`;
}

/* One answer. Without a name (a blind pair that has no pick yet) its speed stays hidden too: it would give the model away. */
function Answer({ got, name, nth, picked, onPick, canPick }) {
  return html`<div class=${"sbs-a" + (picked ? " on" : "")}>
    <div class="sbs-h">${name ? html`<b translate="no">${name}</b>` : html`<b>${nth ? "Second answer" : "First answer"}</b>`}
      ${name && got && got.tps && html`<small class="muted">${`${got.tps} tokens/s`}</small>`}</div>
    ${!got ? html`<div class="muted sm">Waiting for its answer…</div>`
      : got.error ? html`<div class="warn-t sm"><span>It gave no answer:</span> <span translate="no">${got.error}</span></div>`
      : html`<${Rich} text=${got.text || ""} />${got.cut && html`<small class="muted">Cut off at the length limit.</small>`}`}
    ${canPick && html`<button class="btn sm" aria-pressed=${String(!!picked)} onClick=${onPick}><${I} n="check" />This one</button>`}</div>`;
}

function Row({ run, row, i, ui, reload, can }) {
  const hidden = run.blind && !row.pick;  // in a blind run the names of a pair appear once it has a pick
  const order = run.blind && row.flip ? ["b", "a"] : ["a", "b"];
  const pick = (v) => ui.act(`sbs-pick:${run.id}:${i}`, "side-by-side-pick", { id: run.id, row: i, pick: row.pick === v ? "" : v }).then(reload);
  const canPick = can && row.a && row.b && !row.a.error && !row.b.error;
  return html`<div class="sbs-row">
    <div class="sbs-q" translate="no" dir="auto">${row.prompt}</div>
    <div class="sbs-pair">${order.map((side, k) => html`<${Answer} key=${side} got=${row[side]} name=${hidden ? null : run.names[side]} nth=${k}
      picked=${row.pick === side} canPick=${canPick} onPick=${() => pick(side)} />`)}</div>
    ${canPick && html`<div class="sbs-acts mid"><button class="btn sm ghost" aria-pressed=${String(row.pick === "same")}
      onClick=${() => pick("same")}>No difference</button></div>`}</div>`;
}

function Run({ run, ui, reload, can }) {
  const n = run.tally, total = run.rows.length;
  const fact = (side) => html`<div><b translate="no">${run.names[side]}</b>
    ${run.speed[side] != null && html`<span>${`${run.speed[side]} tokens/s`}</span>`}
    ${run.load && run.load[side] != null && html`<span>${`loaded in ${Math.round(run.load[side])} s`}</span>`}
    ${run.need && run.need[side] && html`<span><span>needs about</span> <span class="num" translate="no">${GB(run.need[side])}</span></span>`}
    ${n.open < total && html`<span class="tag ok">${`preferred in ${n[side]} of ${total}`}</span>`}</div>`;
  return html`<div class="sbs-run">
    ${run.note && html`<p class="pnote warn-t" translate="no">${run.note}</p>`}
    ${(!run.blind || !n.open) && html`<div class="sbs-facts">${fact("a")}${fact("b")}
      ${n.same > 0 && html`<div><span class="muted">${`No difference: ${n.same}`}</span></div>`}</div>`}
    ${run.blind && n.open > 0 && html`<p class="pnote">The names and speeds of this run appear once every pair has a pick.</p>`}
    ${run.rows.map((row, i) => html`<${Row} key=${i} run=${run} row=${row} i=${i} ui=${ui} reload=${reload} can=${can} />`)}
    ${can && run.status !== "running" && html`<div class="sbs-acts"><button class="btn sm ghost" disabled=${ui.busy.has("sbs-rm:" + run.id)}
      onClick=${() => ui.act("sbs-rm:" + run.id, "side-by-side-remove", { id: run.id },
        { title: "Remove this run?", text: "Its answers and your picks are deleted.", yes: "Remove", danger: true }).then(reload)}>
        <${I} n="trash-2" />Remove this run</button></div>`}</div>`;
}

const pairOf = (r) => `${r.names.a} / ${r.names.b}`;
export function BesidePanel({ S, ui }) {
  const [open, setOpen] = useState({});  // run -> shown or not; the newest one is, until it is closed
  const task = (S.tasks || []).find(t => t.kind === "beside" && t.status === "running");
  const [B, reload] = useJSON("side-by-side", [!!task], task ? 4000 : 0);
  const models = S.models || [], loaded = models.find(m => m.status === "loaded");
  const [a, setA] = useState(""), [b, setB] = useState(""), [blind, setBlind] = useState(false), [thinking, setThinking] = useState(false);
  if (!B || models.length < 2) return null;
  const shown = (r) => open[r.id] ?? r.id === B.runs[0]?.id;
  const can = S.me?.role !== "viewer", busy = !!task || !!B.running || ui.busy.has("sbs");
  const one = a || (loaded || models[0]).id, two = b || models.find(m => m.id !== one).id;
  const opts = (skip) => models.filter(m => m.id !== skip).map(m => html`<option value=${m.id} key=${m.id}>${m.name}</option>`);
  const run = () => ui.act("sbs", "side-by-side", { a: one, b: two, blind, thinking }, { title: "Run both models?",
    text: `Each model is loaded in turn and answers ${B.prompts.length} prompts. This takes the GPU for a few minutes. ${loaded
      ? "The model that is loaded now is loaded again at the end." : "Nothing stays loaded at the end."}`, yes: "Run" }).then(reload);
  return html`<${Panel} id="m-beside" span=${12} title="Side by side" icon="columns-2">
    <p class="pnote">The same prompts go to two chat models, one after the other, and their answers are shown next to each other. Pick the better one each time: the count tells you whether a new model is better for you before you replace anything.</p>
    ${can && html`<div class="sbs-form">
      <label class="field"><span>The one you have</span><select class="sel" value=${one} disabled=${busy} onChange=${e => setA(e.currentTarget.value)}>
        ${opts(two)}</select></label>
      <label class="field"><span>The one to try</span><select class="sel" value=${two} disabled=${busy} onChange=${e => setB(e.currentTarget.value)}>
        ${opts(one)}</select></label>
      <label class="chk" title="Which model wrote which answer stays hidden until you have picked, and the order changes from prompt to prompt">
        <input type="checkbox" checked=${blind} onChange=${e => setBlind(e.currentTarget.checked)} />Hide the names until I pick</label>
      <label class="chk" title="Slower. Models that cannot think ignore it.">
        <input type="checkbox" checked=${thinking} onChange=${e => setThinking(e.currentTarget.checked)} />Let them think first</label>
      <button class="btn primary" disabled=${busy} onClick=${run}><${I} n="play" />${busy ? "Running…" : "Run"}</button></div>`}
    ${task && html`<div class="padded"><div class="task running"><div class="t1"><${I} n="loader-circle" /><b>${task.detail || "Starting…"}</b>
      <span class="grow"></span>
        ${task.progress != null && html`<span class="num">${Math.round(task.progress)}%</span>`}
        ${can && html`<button class="btn sm ghost" disabled=${ui.busy.has("sbs-stop")} onClick=${() => ui.act("sbs-stop", "task-cancel", { id: task.id })}>
          <${I} n="square" />Stop</button>`}</div>
      ${task.progress != null && html`<div class="track"><i style=${{ width: task.progress + "%" }}></i></div>`}</div></div>`}
    ${can && html`<${Prompts} B=${B} ui=${ui} reload=${reload} />`}
    ${!B.runs.length && !task && html`<div class="quiet mx">No run yet. Choose two models and press Run.</div>`}
    ${B.runs.length > 0 && html`<${DataList} id="beside" label="Side by side" items=${B.runs} sort="-when" size=${25} rowKey=${r => r.id} rowName=${pairOf}
      under=${r => shown(r) && html`<${Run} run=${r} ui=${ui} reload=${reload} can=${can} />`} cols=${[
        { id: "name", label: "Models", main: true, get: pairOf,
          cell: r => html`<${Name} b=${html`<span translate="no">${r.names.a}</span> <span class="muted">beside</span> <span translate="no">
          ${r.names.b}</span>`}>${r.blind && html` <span class="tag">blind</span>`}<//>` },
        { id: "status", label: "Status", get: r => STATE[r.status]?.[1] || "finished", cell: r => html`<span class="tag ${STATE[r.status]?.[0] || "ok"}">
          ${STATE[r.status]?.[1] || "finished"}</span>` },
        { id: "open", label: "Still to pick", num: true, get: r => r.tally.open, cell: r => r.tally.open || "–" },
        { id: "when", label: "When", num: true, get: r => r.t, cell: r => html`<${When} t=${r.t} />` }]}
      filters=${[{ id: "model", label: "Model", get: r => [r.names.a, r.names.b] }]}
      acts=${r => [{ label: "Answers", icon: shown(r) ? "chevron-up" : "chevron-down", open: shown(r), run: () => setOpen({ ...open, [r.id]: !shown(r) })
        }]} />`}<//>`;
}
