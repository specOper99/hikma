/* Hikma dashboard · pages/setup.js: memory planner, webhooks, setup check, version */
import { html, useState } from "../preact.js";
import { Panel, useJSON } from "../components.js";
import { DataList, Name, When } from "../list.js";
import { GiB, I } from "../lib.js";

/* ---------------- memory planner (Models page) ---------------- */
export const fitOf = (need, capacity) => need <= capacity * 0.9 ? "fits" : need <= capacity ? "tight" : "too big";
const FIT = { fits: ["fits", "fits"], tight: ["tight", "tight"], "too big": ["too-big", "no"] };

export function PlannerPanel({ S }) {
  const [P, , err] = useJSON("planner", [], 0);
  const [keep, setKeep] = useState(0);
  if (err) return null;
  const cap = P ? Math.max(0, P.capacity - keep * 2 ** 30) : 0;
  return html`<${Panel} id="m-plan" span=${12} title="What fits in memory" icon="gauge">
    <p class="pnote">Memory each chat model needs at different context lengths (how much text it can keep in mind). Estimates from the model files; the current setting is outlined.</p>
    ${!P ? html`<div class="quiet mx">Reading the model files…</div>` : html`
      <div class="planbar"><label class="field"><span>Keep free for images and video: <b>${keep} GiB</b></span>
        <input type="range" min="0" max="90" step="5" value=${keep} onInput=${e => setKeep(+e.currentTarget.value)}
          aria-label="Memory to keep free for images and video, in GiB" /></label>
        <span class="muted sm">${GiB(cap)} GiB left for a chat model</span></div>
      <div class="planwrap" tabindex="0" role="region" aria-label="Memory by model and context length"><table class="plan">
        <thead><tr><th scope="col">Model</th>${P.contexts.map(c => html`<th scope="col" key=${c}>${c / 1024}K</th>`)}</tr></thead>
        <tbody>${P.models.map(m => html`<tr key=${m.id}><th scope="row">${m.name}</th>${P.contexts.map(c => {
          const r = m.plan.find(x => x.ctx === c);
          if (!r) return html`<td key=${c} class="na"
            title=${m.plan.length ? "Longer than this model was trained for" : "The model file could not be read"}>–</td>`;
          const [cls, word] = FIT[fitOf(r.need, cap)];
          return html`<td key=${c} class=${cls + (m.ctx === c ? " cur" : "")}
            title=${`${GiB(r.need)} GiB in total, ${GiB(r.kv)} GiB of it for the context${m.ctx === c ? " (current setting)" : ""}`}>
            <b>${Math.round(r.need / 2 ** 30)}</b><small>${word}</small></td>`;
        })}</tr>`)}</tbody></table></div>
      <p class="pnote planfoot">Numbers are GiB. "Tight" leaves less than a tenth spare.</p>`}<//>`;
}

/* ---------------- webhooks (Health page) ---------------- */
const KIND_TEXT = { job_done: "Finished jobs", job_failed: "Failed jobs", alert: "Problems", newer: "Newer models", ask: "Questions from tools" };
const FORMAT_TEXT = { json: "JSON (Home Assistant, n8n, your own)", discord: "Discord", slack: "Slack or Mattermost" };

export const WebhooksPanel = (props) => props.S.me?.role === "admin" ? html`<${Webhooks} ...${props} />` : null;  // admins only
function Webhooks({ ui }) {
  const [W, reload] = useJSON("webhooks", [], 0);
  const [f, setF] = useState(null);
  if (!W?.items) return null;
  const set = (p) => setF(x => ({ ...x, ...p }));
  const save = () => ui.act("hook", "webhook-save", f).then(() => { setF(null); reload(); });
  const edit = (h) => setF({ id: h.id, name: h.name, url: "", format: h.format, kinds: h.kinds, enabled: h.enabled });
  return html`<${Panel} id="hl-hooks" span=${6} title="Send alerts to other apps" icon="network"
      acts=${!f && html`<button class="btn sm" onClick=${() => setF({ name: "", url: "", format: "discord", kinds: [...W.kinds], enabled: true })}>
        <${I} n="plus" />Add</button>`}>
    <p class="pnote">Post finished jobs and problems to Discord, Slack, Home Assistant or your own address. Muting applies here too.</p>
    ${f && html`<form class="editor" onSubmit=${e => { e.preventDefault(); save(); }}>
      <div class="erow"><label class="field grow"><span>Name</span>
        <input class="inp" value=${f.name} maxlength="60" required onInput=${e => set({ name: e.currentTarget.value })} placeholder="e.g. Discord" /></label>
        <label class="field"><span>Format</span><select class="sel" value=${f.format} onChange=${e => set({ format: e.currentTarget.value })}>
          ${W.formats.map(x => html`<option value=${x}>${FORMAT_TEXT[x]}</option>`)}</select></label></div>
      <label class="field"><span>Webhook address</span><input class="inp mono" type="url" value=${f.url} required=${!f.id} autocomplete="off"
        onInput=${e => set({ url: e.currentTarget.value })}
        placeholder=${f.id ? "leave empty to keep the current address" : "https://…"} /></label>
      <div class="erow">${W.kinds.map(k => html`<label class="chk" key=${k}>
        <input type="checkbox" checked=${f.kinds.includes(k)}
        onChange=${() => set({ kinds: f.kinds.includes(k) ? f.kinds.filter(x => x !== k) : [...f.kinds, k] })} />${KIND_TEXT[k]}</label>`)}
        <span class="grow"></span><button type="button" class="btn ghost" onClick=${() => setF(null)}>Cancel</button>
          <button class="btn primary" disabled=${!f.name.trim() || !f.kinds.length}>Save</button></div></form>`}
    <${DataList} id="hooks" label="Send alerts to other apps" items=${W.items} sort="name" rowKey=${h => h.id} rowName=${h => h.name} empty="None yet." cols=${[
        { id: "name", label: "Name", main: true, get: h => h.name, text: h => `${h.name} ${h.address}`,
          cell: h => html`<${Name} pre=${html`<span class="led ${!h.enabled ? "" : h.last && !h.last.ok ? "bad" : "ok"}"></span>`} b=${h.name} data
          small=${html`<span class="mono" translate="no">${h.address}</span>`} />` },
        { id: "kinds", label: "What it gets", get: h => h.kinds.length, text: h => h.kinds.map(k => KIND_TEXT[k]).join(" "),
          cell: h => html`<span class="sm">${h.kinds.map((k, i) => html`${i ? ", " : ""}<span key=${k}>${KIND_TEXT[k]}</span>`)}</span>` },
        { id: "last", label: "Last sent", get: h => h.last?.t,
          cell: h => h.last ? html`<span class="sm"><${When} t=${h.last.t} />: <span class=${h.last.ok ? "" : "bad-t"}>
          ${h.last.ok ? "delivered" : "failed, " + h.last.detail}</span></span>` : html`<span class="faint">–</span>` }]}
      acts=${h => [{ label: "Test", text: true, disabled: ui.busy.has("hooktest"), run: () => ui.act("hooktest", "webhook-test", { id: h.id }).then(reload) },
        { label: "Edit", icon: "pencil", run: () => edit(h) },
        { label: "Delete", icon: "trash-2", danger: true, run: () => ui.act("hookdel", "webhook-delete", { id: h.id },
          { title: `Delete the webhook "${h.name}"?`, text: "Alerts stop going there.", yes: "Delete", danger: true }).then(reload) }]} /><//>`;
}

/* ---------------- setup check and version (System page) ---------------- */
export function SetupPanel() {
  const [D, reload, err] = useJSON("doctor", [], 0);
  return html`<${Panel} id="s-setup" span=${6} title="Setup check" icon="circle-check"
    acts=${html`<button class="btn sm ghost" onClick=${reload}><${I} n="refresh-cw" />Check again</button>`}>
    ${D && html`<p class="pnote">${D.summary.missing
      ? `${D.summary.missing} thing${D.summary.missing > 1 ? "s"
      : ""} still to set up.` : "Everything Hikma needs is in place."} ${D.summary.ok} of ${D.items.length} ready${D.summary.optional
      ? `, ${D.summary.optional} optional` : ""}.</p>`}
    <${CheckList} id="setup" label="Setup check" items=${D && D.items} error=${err} retry=${reload}
      words=${{ ok: "ready", warn: "optional", bad: "missing" }} /><//>`;
}

/* checks of any kind: what is wrong comes first, with how to put it right under it (also on the Health page) */
const CHECK = { ok: ["circle-check", 3], warn: ["triangle-alert", 2], bad: ["circle-x", 1] };
const markOf = (x) => x.ok === true ? "ok" : x.ok === false ? "bad" : "warn";
export function CheckList({ id, label, items, error, retry, words }) {
  return html`<${DataList} id=${id} label=${label} items=${items} error=${error} retry=${retry} sort="state,group" rowKey=${x => x.group + x.name}
    rowName=${x => x.name} rowCls=${x => "check " + markOf(x)} cols=${[
      { id: "name", label: "Check", main: true, get: x => x.name, text: x => `${x.name} ${x.detail || ""} ${x.fix || ""}`,
        cell: x => html`<${Name} pre=${html`<${I} n=${CHECK[markOf(x)][0]} c=${markOf(x)} label=${words[markOf(x)]} />`} b=${x.name}
        small=${html`<span class="wrap">${x.detail}</span>${x.ok !== true && x.fix && html`<span class="fix">${x.fix}</span>`}`} />` },
      { id: "group", label: "Group", get: x => x.group, cell: x => html`<span class="sm muted">${x.group}</span>` },
      { id: "state", label: "Result", get: x => CHECK[markOf(x)][1], text: x => words[markOf(x)], cell: x => html`<span class="tag ${markOf(x)}">
        ${words[markOf(x)]}</span>` }]}
    filters=${[{ id: "state", label: "Result", get: markOf, options: [["bad", words.bad], ["warn", words.warn], ["ok", words.ok]] },
      { id: "group", label: "Group", get: x => x.group }]} />`;
}

export function VersionRow() {
  const [R] = useJSON("release", [], 0);
  return html`<div class="kv"><span>Hikma</span><code>${R ? R.current : "…"}${R?.newer ? ` (${R.latest} is available)` : R?.latest ? " (newest)" : ""}</code>
    ${R?.newer && html`<a class="btn sm" href=${R.url} target="_blank" rel="noopener noreferrer">What's new</a>`}</div>`;
}
