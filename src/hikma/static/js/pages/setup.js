/* Hikma dashboard · pages/setup.js: memory planner, webhooks, setup check, version */
import { html, useState } from "../preact.js";
import { Panel, useJSON } from "../components.js";
import { GiB, I, ago } from "../lib.js";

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
        <input type="range" min="0" max="90" step="5" value=${keep} onInput=${e => setKeep(+e.currentTarget.value)} aria-label="Memory to keep free for images and video, in GiB" /></label>
        <span class="muted sm">${GiB(cap)} GiB left for a chat model</span></div>
      <div class="planwrap" tabindex="0" role="region" aria-label="Memory by model and context length"><table class="plan">
        <thead><tr><th scope="col">Model</th>${P.contexts.map(c => html`<th scope="col" key=${c}>${c / 1024}K</th>`)}</tr></thead>
        <tbody>${P.models.map(m => html`<tr key=${m.id}><th scope="row">${m.name}</th>${P.contexts.map(c => {
          const r = m.plan.find(x => x.ctx === c);
          if (!r) return html`<td key=${c} class="na" title=${m.plan.length ? "Longer than this model was trained for" : "The model file could not be read"}>–</td>`;
          const [cls, word] = FIT[fitOf(r.need, cap)];
          return html`<td key=${c} class=${cls + (m.ctx === c ? " cur" : "")} title=${`${GiB(r.need)} GiB in total, ${GiB(r.kv)} GiB of it for the context${m.ctx === c ? " (current setting)" : ""}`}><b>${Math.round(r.need / 2 ** 30)}</b><small>${word}</small></td>`;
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
      acts=${!f && html`<button class="btn sm" onClick=${() => setF({ name: "", url: "", format: "discord", kinds: [...W.kinds], enabled: true })}><${I} n="plus" />Add</button>`}>
    <p class="pnote">Post finished jobs and problems to Discord, Slack, Home Assistant or your own address. Muting applies here too.</p>
    ${f && html`<form class="editor" onSubmit=${e => { e.preventDefault(); save(); }}>
      <div class="erow"><label class="field grow"><span>Name</span><input class="inp" value=${f.name} maxlength="60" required onInput=${e => set({ name: e.currentTarget.value })} placeholder="e.g. Discord" /></label>
        <label class="field"><span>Format</span><select class="sel" value=${f.format} onChange=${e => set({ format: e.currentTarget.value })}>${W.formats.map(x => html`<option value=${x}>${FORMAT_TEXT[x]}</option>`)}</select></label></div>
      <label class="field"><span>Webhook address</span><input class="inp mono" type="url" value=${f.url} required=${!f.id} autocomplete="off" onInput=${e => set({ url: e.currentTarget.value })}
        placeholder=${f.id ? "leave empty to keep the current address" : "https://…"} /></label>
      <div class="erow">${W.kinds.map(k => html`<label class="chk" key=${k}><input type="checkbox" checked=${f.kinds.includes(k)} onChange=${() => set({ kinds: f.kinds.includes(k) ? f.kinds.filter(x => x !== k) : [...f.kinds, k] })} />${KIND_TEXT[k]}</label>`)}
        <span class="grow"></span><button type="button" class="btn ghost" onClick=${() => setF(null)}>Cancel</button><button class="btn primary" disabled=${!f.name.trim() || !f.kinds.length}>Save</button></div></form>`}
    <div class="rows">${W.items.map(h => html`<div key=${h.id}><span class="led ${!h.enabled ? "" : h.last && !h.last.ok ? "bad" : "ok"}"></span>
        <div class="nm"><b>${h.name}</b><small><span class="mono">${h.address}</span> · ${h.kinds.map(k => KIND_TEXT[k].toLowerCase()).join(", ")}${h.last ? html` · last ${ago(h.last.t)}: ${h.last.ok ? "delivered" : "failed, " + h.last.detail}` : ""}</small></div>
        <div class="end"><button class="btn sm" disabled=${ui.busy.has("hooktest")} onClick=${() => ui.act("hooktest", "webhook-test", { id: h.id }).then(reload)}>Test</button>
          <button class="btn sm icon ghost" aria-label=${"Edit " + h.name} title="Edit" onClick=${() => edit(h)}><${I} n="pencil" /></button>
          <button class="btn sm icon ghost danger" aria-label=${"Delete " + h.name} title="Delete" onClick=${() => ui.act("hookdel", "webhook-delete", { id: h.id }, { title: `Delete the webhook "${h.name}"?`, text: "Alerts stop going there.", yes: "Delete", danger: true }).then(reload)}><${I} n="trash-2" /></button></div></div>`)}
      ${!W.items.length && !f && html`<div><small class="muted">None yet.</small></div>`}</div><//>`;
}

/* ---------------- setup check and version (System page) ---------------- */
export function SetupPanel() {
  const [D, reload] = useJSON("doctor", [], 0);
  const [all, setAll] = useState(false);
  const shown = D ? D.items.filter(x => all || x.ok !== true) : [];
  return html`<${Panel} id="s-setup" span=${6} title="Setup check" icon="circle-check" acts=${html`<button class="btn sm ghost" onClick=${reload}><${I} n="refresh-cw" />Check again</button>`}>
    ${!D ? html`<div class="quiet mx">Checking…</div>` : html`
      <p class="pnote">${D.summary.missing ? `${D.summary.missing} thing${D.summary.missing > 1 ? "s" : ""} still to set up.` : "Everything Hikma needs is in place."} ${D.summary.ok} of ${D.items.length} ready${D.summary.optional ? `, ${D.summary.optional} optional` : ""}.</p>
      ${shown.length > 0 && html`<div class="rows">${shown.map(x => html`<div key=${x.group + x.name}><span class="led ${x.ok === true ? "ok" : x.ok === false ? "bad" : ""}"></span>
        <div class="nm"><b>${x.name}</b><small>${x.detail}</small>${x.fix && html`<small class="fix">${x.fix}</small>`}</div></div>`)}</div>`}
      <div class="padded"><button class="btn sm ghost" aria-expanded=${String(all)} onClick=${() => setAll(!all)}>${all ? "Show only what's missing" : "Show every check"}</button></div>`}<//>`;
}

export function VersionRow() {
  const [R] = useJSON("release", [], 0);
  return html`<div class="kv"><span>Hikma</span><code>${R ? R.current : "…"}${R?.newer ? ` (${R.latest} is available)` : R?.latest ? " (newest)" : ""}</code>
    ${R?.newer && html`<a class="btn sm" href=${R.url} target="_blank" rel="noopener noreferrer">What's new</a>`}</div>`;
}
