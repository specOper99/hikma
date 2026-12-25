/* Hikma dashboard · pages/tools.js: the owner's own programs, with a form, progress and results */
import { html, useState, useEffect } from "../preact.js";
import { Seg, TextModal, Toggle, useJSON } from "../components.js";
import { GB, I, KIND_ICON, ago, api, dur, lsGet, lsSet, now, riskText } from "../lib.js";

const STATE = {
  running: ["loader-circle", ""], cancelling: ["loader-circle", ""], done: ["circle-check", "ok"], failed: ["circle-x", "bad"],
  cancelled: ["octagon-x", "warn"], interrupted: ["unplug", "warn"],
};

/* a file for a tool: sent from this device, or one that is already in the Gallery */
function FileField({ f, value, onChange, ui, max }) {
  const [pct, setPct] = useState(null), [pick, setPick] = useState(false);
  const [G] = useJSON(pick ? "gallery?limit=120" : null, [pick], 0);
  const fits = (name) => !f.accept.length || f.accept.some(a => name.toLowerCase().endsWith(a));
  const send = (file) => {
    if (!file) return;
    if (!fits(file.name)) return ui.toast(`This needs a file ending in ${f.accept.join(" ")}`, true);
    if (file.size > max) return ui.toast(`Files up to ${Math.round(max / 2 ** 30)} GiB`, true);
    setPct(0);
    const x = new XMLHttpRequest();  // fetch cannot report how much of a large file has been sent
    x.open("POST", "/api/tool-upload?name=" + encodeURIComponent(file.name));
    x.setRequestHeader("X-Hikma", "1");
    x.setRequestHeader("Content-Type", "application/octet-stream");
    x.upload.onprogress = (e) => { if (e.lengthComputable) setPct(Math.round(100 * e.loaded / e.total)); };
    x.onerror = () => { setPct(null); ui.toast("The file could not be sent", true); };
    x.onload = () => {
      setPct(null);
      let d = {};
      try { d = JSON.parse(x.responseText); } catch (e) {}
      if (d.ok && d.upload) onChange({ upload: d.upload, name: d.name, size: d.size });
      else ui.toast(d.error || d.message || "The file could not be sent", !d.ok);
    };
    x.send(file);
  };
  const outputs = (G?.items || []).filter(g => fits(g.rel));
  return html`<div class="field"><span>${f.label}${f.required ? " *" : ""}</span>
    <label class=${"drop" + (pct != null ? " off" : "")} onDragOver=${e => e.preventDefault()} onDrop=${e => { e.preventDefault(); send(e.dataTransfer.files[0]); }}>
      <${I} n=${pct != null ? "loader-circle" : value ? "circle-check" : "upload"} s=${22} />
      ${pct != null ? html`<span>${`Sending… ${pct}%`}</span>`
        : value ? html`<span><b translate="no">${value.name || value.output}</b>${value.size ? html` <span class="muted">${GB(value.size)}</span>` : ""}</span>`
        : html`<span>Choose a file, or drop one here${f.accept.length ? html` <span class="muted mono" translate="no">${f.accept.join(" ")}</span>` : ""}</span>`}
      <input type="file" class="sr" accept=${f.accept.join(",")} disabled=${pct != null} onChange=${e => { send(e.currentTarget.files[0]); e.currentTarget.value = ""; }} />
    </label>
    <div class="filealt">
      <button class="btn sm ghost" aria-expanded=${String(pick)} onClick=${() => setPick(!pick)}><${I} n="images" />From the Gallery</button>
      ${value && html`<button class="btn sm ghost" onClick=${() => onChange(null)}><${I} n="x" />Remove</button>`}
      ${pick && (!G ? html`<span class="muted sm">Loading…</span>` : !outputs.length ? html`<span class="muted sm">Nothing in the Gallery fits this field.</span>`
        : html`<select class="sel" aria-label="A file from the Gallery" onChange=${e => { if (e.currentTarget.value) { onChange({ output: e.currentTarget.value, name: e.currentTarget.value.split("/").pop() }); setPick(false); } }}>
            <option value="">Choose…</option>${outputs.map(g => html`<option value=${g.rel} key=${g.rel} translate="no">${g.rel}</option>`)}</select>`)}
    </div>
    ${f.hint && html`<small class="muted" translate="no">${f.hint}</small>`}</div>`;
}

function Field({ f, value, onChange, ui, max }) {
  const label = html`<span translate="no">${f.label}${f.required ? " *" : ""}</span>`;
  const hint = f.hint && html`<small class="muted" translate="no">${f.hint}</small>`;
  if (f.kind === "file") return html`<${FileField} f=${f} value=${value} onChange=${onChange} ui=${ui} max=${max} />`;
  if (f.kind === "check") return html`<div class="field checkf"><span class="row"><${Toggle} checked=${!!value} onChange=${onChange} label=${f.label} />${label}</span>${hint}</div>`;
  if (f.kind === "choice") return html`<div class="field">${label}
    ${f.options.length <= 4 ? html`<span translate="no"><${Seg} value=${value ?? ""} options=${f.options.map(o => [o, o])} onChange=${v => onChange(v === value && !f.required ? null : v)} label=${f.label} /></span>`
      : html`<select class="sel" translate="no" value=${value ?? ""} onChange=${e => onChange(e.currentTarget.value || null)}>${!f.required && html`<option value="">–</option>`}${f.options.map(o => html`<option value=${o} key=${o}>${o}</option>`)}</select>`}${hint}</div>`;
  if (f.kind === "number") return html`<label class="field numf">${label}
    <input class="inp" type="number" min=${f.min} max=${f.max} step=${f.whole ? 1 : "any"} value=${value ?? ""} onInput=${e => onChange(e.currentTarget.value === "" ? null : +e.currentTarget.value)} />${hint}</label>`;
  return html`<label class="field">${label}
    ${f.long ? html`<textarea class="inp ta big" rows="4" dir="auto" maxlength=${f.max} value=${value ?? ""} onInput=${e => onChange(e.currentTarget.value)}></textarea>`
      : html`<input class="inp" dir="auto" maxlength=${f.max} value=${value ?? ""} onInput=${e => onChange(e.currentTarget.value)} />`}${hint}</label>`;
}

function Run({ r, ui, reload, onLog }) {
  const [icon, tone] = STATE[r.status] || STATE.running, live = r.status === "running";
  const said = Object.entries(r.shown || {}).map(([k, v]) => v === true ? k : String(v)).join(" · ");
  const act = (name, confirm) => ui.act("tool:" + r.id, name, { id: r.id }, confirm).then(reload);
  const open = (x) => ["image", "video"].includes(x.type) ? ui.setMedia({ path: x.rel, name: x.name, size: x.size || 0, mtime: x.mtime || now(), type: x.type }) : window.open("/api/output?f=" + encodeURIComponent(x.rel), "_blank", "noopener");
  return html`<div class=${"task " + r.status}>
    <div class="t1"><svg class=${"i " + tone} width="16" height="16" aria-hidden="true"><use href=${"/static/icons.svg?v=9#" + icon} /></svg>
      <b translate="no">${r.label}</b><span class="grow"></span>
      ${live && r.progress != null && html`<span class="num">${r.progress}%</span>`}
      ${!live && r.ended && html`<span class="muted sm">${ago(r.ended)}</span>`}
      ${live && html`<button class="btn sm ghost" disabled=${ui.busy.has("tool:" + r.id)} onClick=${() => act("tool-cancel", { title: "Stop this tool?", text: r.label + ". What it has made so far is kept.", yes: "Stop", danger: true })}>Stop</button>`}
      ${r.can_resume && html`<button class="btn sm" disabled=${ui.busy.has("tool:" + r.id)} title="Start again from the work it kept" onClick=${() => act("tool-resume")}><${I} n="play" />Carry on</button>`}
      <button class="btn sm icon ghost" title="What it printed" aria-label="Log" onClick=${() => onLog(r)}><${I} n="file-text" /></button>
      ${!live && r.status !== "cancelling" && html`<button class="btn sm icon ghost" title="Remove from this list (its files stay)" aria-label="Remove from this list" onClick=${() => act("tool-forget")}><${I} n="x" /></button>`}</div>
    ${live && r.progress != null && html`<div class="track"><i style=${{ width: r.progress + "%" }}></i></div>`}
    ${said && html`<small class="muted runsaid" translate="no" dir="auto">${said}</small>`}
    <small class=${r.status === "failed" ? "bad-t" : "muted"}>${live ? html`<span translate="no">${r.text || ""}</span>${r.text ? " · " : ""}${`Running for ${dur(now() - r.started)}`}`
      : r.status === "done" ? `Finished in ${dur(r.ended - r.started)}`
      : r.status === "failed" ? html`Failed: <span translate="no">${r.detail}</span>`
      : r.status === "interrupted" ? (r.can_resume ? "It was cut off. It can carry on from the work it kept." : "It was cut off.")
      : r.status === "cancelling" ? "Stopping…" : "You stopped it."}${r.resumes > 0 ? ` · carried on ${r.resumes}×` : ""}</small>
    ${r.results.length > 0 && html`<div class="chips">${r.results.map(x => x.rel && !x.missing
      ? html`<button class="chip link" key=${x.path} translate="no" title=${x.rel} onClick=${() => open(x)}><${I} n=${KIND_ICON[x.type] || "file-text"} />${x.name}</button>`
      : html`<span class="chip" key=${x.path} translate="no" title=${x.path}><${I} n="file-text" />${x.name}</span>`)}</div>`}
  </div>`;
}

export function ToolsPage({ S, ui }) {
  const live = (S.tools?.running || []).length > 0;
  const [T, reload] = useJSON("tools", [live], live ? 2500 : 15000);
  const [sel, setSel] = useState(() => lsGet("hikma.tool", null)), [vals, setVals] = useState({}), [log, setLog] = useState(null);
  const t = T?.tools.find(x => x.name === sel) || T?.tools[0];
  useEffect(() => { if (t) lsSet("hikma.tool", t.name); }, [t?.name]);
  if (!T) return html`<div class="pagemsg">Loading…</div>`;
  const v = vals[t?.name] || {};
  const val = (f) => f.name in v ? v[f.name] : f.default ?? null;
  const set = (name, x) => setVals(o => ({ ...o, [t.name]: { ...(o[t.name] || {}), [name]: x } }));
  const missing = t ? t.fields.filter(f => f.required && (val(f) == null || val(f) === "" || val(f) === false)) : [];
  const running = T.runs.find(r => r.status === "running" && (r.tool === t?.name || (t?.gpu && T.tools.find(x => x.name === r.tool)?.gpu)));
  const start = async () => {
    const values = {};
    for (const f of t.fields) { const x = val(f); if (x != null && x !== "") values[f.name] = f.kind === "file" ? (x.upload ? { upload: x.upload } : { output: x.output }) : x; }
    await ui.act("tool-run", "tool-run", { tool: t.name, values });
    reload();
  };
  const finished = T.runs.filter(r => !["running", "cancelling"].includes(r.status)).length;
  return html`<div class="grid page">
    <div class="pagehead"><h1>Tools</h1><p class="muted">Your own programs, started from any device. Hikma runs them, shows how far they are, keeps what they make and tells your phone when they end.</p></div>
    ${T.problems.map(p => html`<div class="alert warn" data-span="12" key=${p}><${I} n="triangle-alert" /><span>A tool in the settings was left out: <span translate="no">${p}</span></span></div>`)}
    ${!T.tools.length ? html`<section class="panel" data-span="12"><div class="empty"><${I} n="workflow" /><span>No tools yet. List a program in the settings file and it appears here with a form.</span>
      <a class="doclink" href="/docs/tools.md" target="_blank" rel="noopener noreferrer">How to add a tool</a></div></section>` : html`
    <div class="tplrow" data-span="12" role="tablist" aria-label="Tools">${T.tools.map(x => html`<button role="tab" aria-selected=${String(x.name === t.name)} class="tpl" key=${x.name} onClick=${() => setSel(x.name)}>
      <${I} n=${x.icon} /><span><b translate="no">${x.label}</b><small>${T.runs.some(r => r.tool === x.name && r.status === "running") ? "running" : x.gpu ? "uses the GPU" : ""}</small></span></button>`)}</div>
    <section class="panel" data-span="12">
      <div class="ph"><h2><${I} n=${t.icon} /><span translate="no">${t.label}</span></h2></div>
      ${t.detail && html`<p class="pnote" translate="no" dir="auto">${t.detail}</p>`}
      ${t.gpu && riskText(S) && html`<p class="pnote warn-t">${riskText(S)} ${t.resume ? "If the power goes, this tool carries on by itself afterwards." : "A long run may be cut off."}</p>`}
      <div class="createform">
        ${t.fields.map(f => html`<${Field} key=${t.name + f.name} f=${f} value=${val(f)} onChange=${x => set(f.name, x)} ui=${ui} max=${T.upload_max} />`)}
        <div class="gobar"><span class="muted sm">${running ? (running.tool !== t.name ? `${running.label} is running and uses the GPU too. Wait for it or stop it.` : `${running.label} is running. Wait for it or stop it.`)
            : missing.length ? html`Still needed: <span translate="no">${missing.map(f => f.label).join(", ")}</span>` : t.gpu ? "It uses the GPU: one such tool runs at a time." : ""}</span><span class="grow"></span>
          ${Object.keys(v).length > 0 && html`<button class="btn ghost" onClick=${() => setVals(o => ({ ...o, [t.name]: {} }))}>Reset</button>`}
          <button class="btn primary" disabled=${!!running || missing.length > 0 || ui.busy.has("tool-run")} onClick=${start}><${I} n="play" />${ui.busy.has("tool-run") ? "Starting…" : "Start"}</button></div>
      </div>
    </section>`}
    ${(T.runs.length > 0 || T.tools.length > 0) && html`<section class="panel" data-span="12">
      <div class="ph"><h2><${I} n="history" />Runs</h2>${finished > 0 && html`<div class="acts"><button class="btn sm ghost" onClick=${() => ui.act("tool-forget", "tool-forget", {}, { title: "Clear the finished runs?", text: "They leave this list. The files they made stay where they are.", yes: "Clear" }).then(reload)}><${I} n="eraser" />Clear finished</button></div>`}</div>
      ${!T.runs.length ? html`<div class="empty"><${I} n="info" /><span>Nothing has run yet.</span></div>`
        : html`<div class="hist runs">${T.runs.map(r => html`<${Run} key=${r.id} r=${r} ui=${ui} reload=${reload} onLog=${setLog} />`)}</div>`}
      ${!T.survives_restart && T.tools.length > 0 && html`<p class="pnote">${T.tools.some(x => x.resume) ? "On this machine a running tool stops when the dashboard restarts. Those that can carry on do so afterwards."
        : "On this machine a running tool stops when the dashboard restarts."}</p>`}
    </section>`}
    ${log && html`<${TextModal} title=${log.label} onClose=${() => setLog(null)} load=${async () => (await api("tool-log?id=" + log.id)).text} />`}
  </div>`;
}
