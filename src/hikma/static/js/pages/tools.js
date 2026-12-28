/* Hikma dashboard · pages/tools.js: the owner's own programs, with a form, progress and results */
import { html, useState, useEffect } from "../preact.js";
import { Modal, NumberInput, Seg, TextModal, Toggle, useJSON } from "../components.js";
import { DataList, Name, When } from "../list.js";
import { GB, I, KINDS, KIND_ICON, Kind, ago, api, clock, dur, kindOf, lsGet, lsSet, now, riskText } from "../lib.js";
import { usualText } from "./now.js";

const STATE = {
  running: ["loader-circle", ""], cancelling: ["loader-circle", ""], done: ["circle-check", "ok"], failed: ["circle-x", "bad"],
  cancelled: ["octagon-x", "warn"], interrupted: ["unplug", "warn"], queued: ["hourglass", ""],
};
const ICONS = ["workflow", "film", "image", "images", "mic", "file-text", "box", "wand-sparkles", "sparkles", "bot", "terminal", "layers", "zap", "download",
  "upload", "message-square"];

/* a file for a tool: sent from this device, or one that is already in the Gallery */
function FileField({ f, value, onChange, ui, max, follows, bare }) {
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
  return html`<div class="field">
    ${!bare && html`<span class="flabel" translate="no">${f.icon && html`<${I} n=${f.icon} />`}${f.label}${f.required ? " *" : ""}</span>`}
    <label class=${"drop" + (pct != null ? " off" : "")} onDragOver=${e => e.preventDefault()} onDrop=${e => {
      e.preventDefault(); send(e.dataTransfer.files[0]);
    }}>
      <${I} n=${pct != null ? "loader-circle" : value ? "circle-check" : "upload"} s=${22} />
      ${pct != null ? html`<span>${`Sending… ${pct}%`}</span>`
        : value?.prev ? html`<span><b>The result of the step before</b></span>`
        : value ? html`<span><b translate="no">${value.name || value.output}</b>${value.size ? html` <span class="muted">${GB(value.size)}</span>` : ""}</span>`
        : html`<span>Choose a file, or drop one here${f.accept.length ? html` <span class="muted mono" translate="no">
          ${f.accept.join(" ")}</span>` : ""}</span>`}
      <input type="file" class="sr" accept=${f.accept.join(",")} disabled=${pct != null} onChange=${e => {
        send(e.currentTarget.files[0]); e.currentTarget.value = "";
      }} />
    </label>
    <div class="filealt">
      ${follows && !value?.prev && html`<button class="btn sm" onClick=${() => onChange({ prev: true })}>
        <${I} n="arrow-right" />The result of the step before</button>`}
      <button class="btn sm ghost" aria-expanded=${String(pick)} onClick=${() => setPick(!pick)}><${I} n="images" />From the Gallery</button>
      ${value && html`<button class="btn sm ghost" onClick=${() => onChange(null)}><${I} n="x" />Remove</button>`}
      ${pick && (!G ? html`<span class="muted sm">Loading…</span>` : !outputs.length
        ? html`<span class="muted sm">Nothing in the Gallery fits this field.</span>`
        : html`<select class="sel" aria-label="A file from the Gallery" onChange=${e => {
          if (e.currentTarget.value) { onChange({ output: e.currentTarget.value, name: e.currentTarget.value.split("/").pop() }); setPick(false); }
        }}>
            <option value="">Choose…</option>${outputs.map(g => html`<option value=${g.rel} key=${g.rel} translate="no">${g.rel}</option>`)}</select>`)}
    </div>
    ${f.hint && html`<small class="muted" translate="no">${f.hint}</small>`}</div>`;
}

/* one sound at a time, for the choices that can be listened to */
let playing = null;
function Listen({ list, value }) {
  const [on, setOn] = useState(false);
  useEffect(() => () => { if (playing?.who === value) { playing.pause(); playing = null; } }, []);
  const toggle = (e) => {
    e.stopPropagation(); e.preventDefault();
    const mine = playing?.who === value;
    if (playing) { playing.pause(); playing.off(); playing = null; }
    if (mine) return;
    const a = new Audio(`/api/tool-sound?list=${encodeURIComponent(list)}&value=${encodeURIComponent(value)}`);
    a.who = value; a.off = () => setOn(false); a.onended = () => { a.off(); if (playing === a) playing = null; };
    playing = a; setOn(true);
    a.play().catch(() => a.onended());
  };
  return html`<button type="button" class="btn sm icon ghost" title=${on ? "Stop" : "Listen"} aria-label=${on ? "Stop" : "Listen"} onClick=${toggle}>
    <${I} n=${on ? "square" : "play"} /></button>`;
}

/* One of several. Few words: buttons side by side. Choices that say what they are or can be heard: a card each.
   Otherwise a list that drops down; where the settings allow it, its last entry is a word of one's own. */
const OWN = "\u0001own";
function Choice({ f, value, onChange }) {
  const opts = f.options || [], notes = f.notes || {}, sounds = f.sounds || [];
  const [typing, setTyping] = useState(() => !!f.other && value != null && value !== "" && !opts.includes(value));
  const pick = (o) => onChange(o === value && !f.required ? null : o);
  if (!opts.length && !f.other) return html`<span class="muted sm">Nothing to choose from yet.</span>`;
  const own = f.other && html`<input class="inp own" dir="auto" maxlength="80" placeholder="Type your own" aria-label="Type your own"
    value=${typing ? value ?? "" : ""}
    onFocus=${() => { if (!typing) { setTyping(true); onChange(null); } }} onInput=${e => { setTyping(true); onChange(e.currentTarget.value || null); }} />`;
  if (f.from && opts.length <= 12 && (sounds.length > 0 || Object.keys(notes).length > 0))
    return html`<div class="opts" role="radiogroup" aria-label=${f.label}>
    ${opts.map(o => html`<div class="opt" key=${o} role="radio" tabindex="0" aria-checked=${String(!typing && value === o)} onClick=${() => {
      setTyping(false); pick(o);
    }}
        onKeyDown=${e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setTyping(false); pick(o); } }}>
      <span class="opt-led"></span><span class="opt-t"><b translate="no">${o}</b>
        ${notes[o] && html`<small translate="no" dir="auto">${notes[o]}</small>`}</span>
      ${sounds.includes(o) && html`<${Listen} list=${f.from} value=${o} />`}</div>`)}${own}</div>`;
  if (opts.length <= 5 && !f.other && opts.join("").length <= 44) return html`<span translate="no">
    <${Seg} value=${value ?? ""} options=${opts.map(o => [o, o])} onChange=${pick} label=${f.label} /></span>`;
  return html`<span class="ownrow"><select class="sel" aria-label=${f.label} value=${typing ? OWN : value ?? ""} onChange=${e => {
    const x = e.currentTarget.value; setTyping(x === OWN); onChange(x === OWN || !x ? null : x);
  }}>
      ${(!f.required || value == null) && html`<option value="">–</option>`}
        ${opts.map(o => html`<option value=${o} key=${o} translate="no">${notes[o] ? `${o} · ${notes[o]}` : o}</option>`)}
      ${f.other && html`<option value=${OWN}>Other…</option>`}</select>
    ${typing && html`<input class="inp" dir="auto" maxlength="80" placeholder="Type your own" aria-label="Type your own" value=${value ?? ""}
      onInput=${e => onChange(e.currentTarget.value || null)} />`}</span>`;
}

/* several of a list, as buttons that stay pressed; where the settings allow it, a word of one's own can be added */
const listOf = (v) => Array.isArray(v) ? v : v ? String(v).split(",").map(x => x.trim()).filter(Boolean) : [];
function Tags({ f, value, onChange }) {
  const picked = listOf(value), opts = f.options || [], full = picked.length >= f.most;
  const [draft, setDraft] = useState("");
  const flip = (o) => { const next = picked.includes(o) ? picked.filter(x => x !== o) : [...picked, o]; onChange(next.length ? next : null); };
  const add = () => { const w = draft.replace(/,/g, " ").trim(); if (w && !picked.includes(w) && !full) onChange([...picked, w]); setDraft(""); };
  return html`<div class="pks" role="group" aria-label=${f.label}>
    ${[...opts, ...picked.filter(x => !opts.includes(x))].map(o => html`<button type="button" class="pk" key=${o} translate="no"
      aria-pressed=${String(picked.includes(o))} disabled=${full && !picked.includes(o)} onClick=${() => flip(o)}>
      ${picked.includes(o) && html`<${I} n="check" />`}${o}</button>`)}
    ${f.other && html`<input class="inp own" dir="auto" maxlength="60" placeholder="Add your own" aria-label="Add your own" disabled=${full} value=${draft}
      onInput=${e => setDraft(e.currentTarget.value)}
      onKeyDown=${e => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); } }} onBlur=${add} />`}</div>`;
}

function Field({ f, value, onChange, ui, max, follows, bare }) {
  const label = !bare && html`<span class="flabel" translate="no">${f.icon && html`<${I} n=${f.icon} />`}${f.label}${f.required ? " *" : ""}</span>`;
  const hint = f.hint && html`<small class="muted" translate="no" dir="auto">${f.hint}</small>`;
  if (f.kind === "file") return html`<${FileField} f=${f} value=${value} onChange=${onChange} ui=${ui} max=${max} follows=${follows} bare=${bare} />`;
  if (f.kind === "check") return html`<div class="field checkf"><span class="row"><${Toggle} checked=${!!value} onChange=${onChange} label=${f.label} />
    ${label}</span>${hint}</div>`;
  if (f.kind === "choice") return html`<div class="field">${label}<${Choice} f=${f} value=${value} onChange=${onChange} />${hint}</div>`;
  if (f.kind === "tags") return html`<div class="field">${label}<${Tags} f=${f} value=${value} onChange=${onChange} />${hint}</div>`;
  if (f.kind === "number") return html`<div class="field numf">${label}<${NumberInput} value=${value} onChange=${onChange} min=${f.min} max=${f.max}
    step=${f.step || (f.whole ? 1 : 0)} start=${f.default} label=${f.label} />${hint}</div>`;
  return html`<label class="field">${label}
    ${f.long ? html`<textarea class="inp ta big" rows="4" dir="auto" maxlength=${f.max} aria-label=${f.label} value=${value ?? ""}
      onInput=${e => onChange(e.currentTarget.value)}></textarea>`
      : html`<input class="inp" dir="auto" maxlength=${f.max} aria-label=${f.label} value=${value ?? ""} onInput=${e => onChange(e.currentTarget.value)} />`}
        ${hint}</label>`;
}

/* Fields that stand for one another (a saved voice, a described one, a copied one): a switch, and the one that is chosen */
const filled = (x) => x != null && x !== "" && x !== false && !(Array.isArray(x) && !x.length);
function Alt({ name, fields, val, set, chosen, choose, ui, max, follows }) {
  const cur = chosen ?? (fields.find(f => filled(val(f)))?.name || "");
  const f = fields.find(x => x.name === cur);
  const to = (v) => { choose(v); for (const x of fields) if (x.name !== v && filled(val(x))) set(x.name, null); };
  return html`<div class="field altf"><span class="flabel" translate="no">${fields[0].icon && html`<${I} n=${fields[0].icon} />`}${name}</span>
    <div class="seg multi" role="group" aria-label=${name}><button type="button" aria-pressed=${String(cur === "")} onClick=${() => to("")}>Automatic</button>
      ${fields.map(x => html`<button type="button" key=${x.name} translate="no" aria-pressed=${String(cur === x.name)} onClick=${() => to(x.name)}>
        ${x.alt_as}</button>`)}</div>
    ${f && html`<div class="altbody"><${Field} f=${f} bare value=${val(f)} onChange=${x => set(f.name, x)} ui=${ui} max=${max}
      follows=${follows} /></div>`}</div>`;
}

/* The form of a tool: its fields in order, with headings, alternatives behind a switch, and the rarely needed ones under "More options" */
function Form({ t, val, set, ui, max, follows }) {
  const [chosen, setChosen] = useState({});
  const one = (f) => html`<${Field} key=${t.name + f.name} f=${f} value=${val(f)} onChange=${x => set(f.name, x)} ui=${ui} max=${max} follows=${follows} />`;
  /* small controls (a number, a switch, a short choice) sit side by side; everything else takes a line of its own */
  const small = (f) => !f.alt && !f.section && (f.kind === "number" || f.kind === "check" || f.kind === "choice"
    && !(f.from && ((f.sounds || []).length || Object.keys(f.notes || {}).length)));
  const lay = (fields) => {
    const out = [], done = new Set();
    let row = null;
    for (const f of fields) {
      if (small(f)) { if (!row) out.push(row = []); row.push(one(f)); continue; }
      row = null;
      if (f.section) out.push(html`<h3 class="fsec" key=${"s-" + f.name} translate="no">${f.section}</h3>`);
      if (!f.alt) { if (f.section && (f.kind === "number" || f.kind === "check")) out.push(row = [one(f)]); else out.push(one(f)); continue; }
      if (done.has(f.alt)) continue;
      done.add(f.alt);
      out.push(html`<${Alt} key=${t.name + "alt" + f.alt} name=${f.alt} fields=${fields.filter(x => x.alt === f.alt)} val=${val} set=${set}
        chosen=${chosen[t.name + f.alt]}
        choose=${v => setChosen(o => ({ ...o, [t.name + f.alt]: v }))} ui=${ui} max=${max} follows=${follows} />`);
    }
    return out.map((x, i) => Array.isArray(x) ? (x.length > 1 ? html`<div class="frow" key=${t.name + "row" + i}>${x}</div>` : x[0]) : x);
  };
  const main = t.fields.filter(f => !f.advanced), more = t.fields.filter(f => f.advanced);
  const changed = more.filter(f => filled(val(f)) && String(val(f)) !== String(f.default ?? "")).length;
  return html`${lay(main)}${more.length > 0 && html`<details class="fmore" key=${t.name + "more"} open=${more.some(f => f.required) || undefined}>
    <summary><${I} n="sliders-horizontal" /><span>More options</span>${changed > 0 && html`<span class="tag acc">${changed}</span>`}
      <${I} n="chevron-down" /></summary>
    <div class="morebody">${lay(more)}</div></details>`}`;
}

/* A question a running tool asks before it goes on: what it made so far, and the choices. An item can be marked
   (for a choice that works on the marked ones), and its text changed where the tool allows it. */
function Ask({ r, ui, reload, open }) {
  const q = r.ask, [marks, setMarks] = useState({});
  const marking = q.choices.some(c => c.marks), n = Object.keys(marks).length, busy = ui.busy.has("ask:" + r.id);
  const mark = (it) => setMarks(m => { const o = { ...m }; if (it.id in o) delete o[it.id]; else o[it.id] = it.text; return o; });
  const answer = (c) => ui.act("ask:" + r.id, "tool-answer", { id: r.id, ask: q.id, choice: c.id,
    marks: c.marks ? Object.fromEntries(Object.entries(marks).map(([k, text]) => [k, q.items.find(it => it.id === k).edit ? { text } : {}]))
      : {} }).then(reload);
  return html`<div class="ask">
    <div class="ask-h"><${I} n="message-circle" /><b translate="no" dir="auto">${q.title}</b></div>
    ${q.text && html`<p translate="no" dir="auto">${q.text}</p>`}
    ${q.items.length > 0 && html`<div class="ask-items">
      ${q.items.map(it => { const on = it.id in marks, f = it.file, pic = f && f.rel && !f.missing && ["image", "video"].includes(f.type);
      return html`<div class=${"ask-it" + (on ? " on" : "")} key=${it.id}>
        ${pic ? html`<button class="ask-pic" title="Look at it" aria-label=${"Look at " + it.label} onClick=${() => open(f)}>
          <img loading="lazy" src=${"/api/thumb?f=" + encodeURIComponent(f.rel) + "&m=" + (f.mtime || 0)} alt="" /></button>`
          : f && f.rel && !f.missing ? html`<button class="chip link" translate="no" onClick=${() => open(f)}><${I} n=${KIND_ICON[f.type] || "file-text"} />
            ${f.name}</button>` : null}
        <b translate="no" dir="auto">${it.label}</b>
        ${on && it.edit ? html`<textarea class="inp ta" rows="3" dir="auto" maxlength="2000" aria-label=${"Text of " + it.label} value=${marks[it.id]}
          onInput=${e => {
          const v = e.currentTarget.value; setMarks(m => ({ ...m, [it.id]: v }));
        }}></textarea>`
          : it.text && html`<small class="muted" translate="no" dir="auto">${it.text}</small>`}
        ${marking && html`<button class="btn sm" aria-pressed=${String(on)} onClick=${() => mark(it)}><${I} n=${on ? "check" : "circle"} />
          ${on ? "Marked" : "Mark"}</button>`}</div>`; })}</div>`}
    ${marking && q.items.some(it => it.edit) && html`<small class="muted">Mark an item to change its text.</small>`}
    <div class="ask-acts">${q.choices.map((c, i) => html`<button key=${c.id} class=${"btn" + (i === 0 ? " primary" : "")} disabled=${busy || (c.marks && !n)}
      title=${c.marks && !n ? "Mark at least one item first" : null} onClick=${() => answer(c)}><span translate="no">${c.label}</span>
      ${c.marks && n > 0 ? html` <span class="num">(${n})</span>` : null}</button>`)}</div>
    ${(q.until || q.otherwise) && html`<small class="muted">
      ${q.until ? html`<span>${`Without an answer by ${clock(q.until)}:`}</span> ` : html`<span>Without an answer:</span> `}
      <span translate="no" dir="auto">${q.otherwise || "the tool decides"}</span></small>`}
  </div>`;
}

/* what a run was asked to do, in the person's own words */
const saidOf = (r) => Object.entries(r.shown || {}).map(([k, v]) => v === true ? k : String(v)).join(" · ");
const RUN_WORD = { running: "running", queued: "waiting", cancelling: "stopping", done: "finished", failed: "failed", interrupted: "cut off",
  cancelled: "stopped" };
const over = (r) => !["running", "cancelling", "queued"].includes(r.status);
/* one line on how it goes, or on why it did not */
const statusText = (r) => r.status === "running" ? html`<span translate="no">${r.text || ""}</span>${r.text && r.ask ? " · " : ""}
  ${r.ask ? "Waits for your answer" : null}`
  : r.status === "failed" ? html`<span class="bad-t">Failed: <span translate="no">${r.detail}</span></span>`
  : r.status === "interrupted" ? (r.can_resume ? "It was cut off. It can carry on from the work it kept." : "It was cut off.")
  : r.status === "queued" ? (r.after ? "Waits for the step before it." : r.at ? `Waits until ${clock(r.at)}.` : "Waits in the queue.")
  : r.status === "cancelled" ? (!r.detail || r.detail === "you stopped it" ? "You stopped it." : `Not started: ${r.detail}`) : null;

function RunMore({ r, ui, reload, open }) {
  const said = statusText(r), live = r.status === "running";
  return html`<div class="runmore">
    ${live && r.progress != null && html`<div class="track"><i style=${{ width: r.progress + "%" }}></i></div>`}
    ${said && html`<small class="muted">${said}</small>`}
    ${live && r.ask && html`<${Ask} key=${r.ask.id} r=${r} ui=${ui} reload=${reload} open=${open} />`}
    ${r.results.length > 0 && html`<div class="chips">${r.results.map(x => x.rel && !x.missing
      ? html`<button class="chip link" key=${x.path} translate="no" title=${x.rel} onClick=${() => open(x)}><${I} n=${KIND_ICON[x.type] || "file-text"} />
        ${x.name}</button>`
      : html`<span class="chip" key=${x.path} translate="no" title=${x.path}><${I} n="file-text" />${x.name}</span>`)}</div>`}</div>`;
}
function Runs({ T, ui, reload, onLog }) {
  const open = (x) => ["image", "video", "3d", "audio"].includes(x.type) ? ui.setMedia({ path: x.rel, name: x.name, size: x.size || 0, mtime: x.mtime || now(),
    type: x.type }) : window.open("/api/output?f=" + encodeURIComponent(x.rel), "_blank", "noopener");
  const act = (r, name, confirm) => ui.act("tool:" + r.id, name, { id: r.id }, confirm).then(reload), busy = (r) => ui.busy.has("tool:" + r.id);
  const took = (r) => r.started && !["queued"].includes(r.status) ? (r.ended || now()) - r.started : null;
  return html`<${DataList} id="runs" label="Runs" cls="runs" items=${T.runs} sort="-when" size=${25} rowKey=${r => r.id} rowName=${r => r.label}
    rowCls=${r => "run " + r.status} empty="Nothing has run yet." cols=${[
      { id: "name", label: "Tool", main: true, get: r => r.label, text: r => `${r.label} ${saidOf(r)}`,
        cell: r => { const [icon, tone] = STATE[r.status] || STATE.running, said = saidOf(r);
        return html`<${Name} pre=${html`<${I} n=${icon} c=${tone} />`} b=${r.label} data
          small=${said && html`<span class="runsaid" translate="no" dir="auto">${said}</span>`} title=${said} />`; } },
      { id: "status", label: "Status", get: r => RUN_WORD[r.status], cell: r => html`<span class="tag ${(STATE[r.status] || STATE.running)[1]}">
        ${RUN_WORD[r.status] || r.status}</span>${r.status === "running" && r.progress != null && html` <span class="num">${r.progress}%</span>`}` },
      { id: "when", label: "Started", num: true, get: r => r.status === "queued" ? 9e12 : r.started, text: () => "", cell: r => r.status === "queued" ? "–"
        : html`<${When} t=${r.started} />` },
      { id: "took", label: "Took", num: true, get: took, cell: r => took(r) == null ? "–"
        : html`<span title=${r.resumes > 0 ? `carried on ${r.resumes}×` : null}>${dur(took(r))}</span>` }]}
    filters=${[{ id: "status", label: "Status", get: r => r.status, name: x => RUN_WORD[x] || x }, { id: "tool", label: "Tool", get: r => r.label }]}
    under=${r => (statusText(r) || r.results.length > 0 || r.status === "running") && html`<${RunMore} r=${r} ui=${ui} reload=${reload} open=${open} />`}
    acts=${r => [
      r.status === "running" && { label: "Stop", text: true, disabled: busy(r),
        run: () => act(r, "tool-cancel", { title: "Stop this tool?", text: r.label + ". What it has made so far is kept.", yes: "Stop", danger: true }) },
      r.can_resume && { label: "Carry on", text: true, title: "Start again from the work it kept", disabled: busy(r), run: () => act(r, "tool-resume") },
      r.status === "queued" && { label: "Take off the queue", text: true, disabled: busy(r), run: () => act(r, "tool-cancel") },
      r.status !== "queued" && { label: "Log", icon: "file-text", title: "What it printed", run: () => onLog(r) },
      over(r) && { label: "Remove", icon: "x", title: "Remove from this list (its files stay)", run: () => act(r, "tool-forget") }]}
    batch=${[{ label: "Take off the list", icon: "eraser", can: over, run: async (rs) => {
      await ui.act("tool-forget", "tool-forget", { ids: rs.map(r => r.id) }); reload();
    } }]} />`;
}

/* a field of a tool, in the form that adds or changes one */
function FieldRow({ f, set, remove, lists }) {
  const picks = f.kind === "choice" || f.kind === "tags";
  const up = (k) => (e) => set({ ...f, [k]: e.currentTarget.value });
  return html`<div class="fldrow">
    <input class="inp" translate="no" dir="ltr" placeholder="name" aria-label="Field name" value=${f.name || ""} onInput=${up("name")} />
    <input class="inp" dir="auto" placeholder="Label on the form" aria-label="Label on the form" value=${f.label || ""} onInput=${up("label")} />
    <select class="sel" aria-label="Kind" value=${f.kind} onChange=${up("kind")}>
      ${[["text", "Text"], ["number", "Number"], ["choice", "Choice"], ["tags", "Several of a list"], ["check", "On/off switch"],
      ["file", "File"]].map(([v, t]) => html`<option value=${v} key=${v}>${t}</option>`)}</select>
    <input class="inp mono" dir="ltr" placeholder=${f.kind === "check" ? "--flag (needed)" : "--flag (or none: placed last)"} aria-label="Flag"
      value=${f.flag || ""} onInput=${up("flag")} />
    ${picks && lists.length > 0 && html`<select class="sel" aria-label="Where its options come from" value=${f.from || ""} onChange=${up("from")}>
      <option value="">Options typed here</option>
      ${lists.map(x => html`<option value=${x} key=${x} translate="no">${x}</option>`)}</select>`}
    ${picks && !f.from && html`<input class="inp wide" dir="auto" placeholder="Options, separated by commas" aria-label="Options" value=${f.options || ""}
      onInput=${up("options")} />`}
    ${f.kind === "file" && html`<input class="inp wide mono" dir="ltr" placeholder="Endings it takes, such as .mp4 .mkv" aria-label="Endings it takes"
      value=${f.accept || ""} onInput=${up("accept")} />`}
    ${f.kind === "number" && html`<input class="inp" type="number" placeholder="Smallest" aria-label="Smallest" value=${f.min ?? ""} onInput=${up("min")} />
      <input class="inp" type="number" placeholder="Largest" aria-label="Largest" value=${f.max ?? ""} onInput=${up("max")} />
      <input class="inp" type="number" placeholder="Step" aria-label="Step" value=${f.step ?? ""} onInput=${up("step")} />`}
    ${!["file", "check"].includes(f.kind) && !f.alt && html`<input class="inp" dir="auto" placeholder="Starting value" aria-label="Starting value"
      value=${f.default ?? ""} onInput=${up("default")} />`}
    <input class="inp" dir="auto" placeholder="Heading above it" aria-label="Heading above it" value=${f.section || ""} onInput=${up("section")} />
    <select class="sel" translate="no" aria-label="Icon" value=${f.icon || ""} onChange=${up("icon")}><option value="">–</option>
      ${ICONS.map(x => html`<option value=${x} key=${x}>${x}</option>`)}</select>
    ${f.kind !== "check" && html`<input class="inp" dir="auto" placeholder="One of a group, named" aria-label="One of a group, named"
      title="Fields with the same group name stand for one another: the form shows a switch and one of them" value=${f.alt || ""} onInput=${up("alt")} />`}
    ${f.alt && html`<input class="inp" dir="auto" placeholder="Its word on the switch" aria-label="Its word on the switch" value=${f.alt_as || ""}
      onInput=${up("alt_as")} />`}
    <input class="inp wide" dir="auto" placeholder="A hint under the field" aria-label="Hint" value=${f.hint || ""} onInput=${up("hint")} />
    <span class="row">${f.kind !== "check" && !f.alt && html`<label class="row sm">
      <${Toggle} checked=${!!f.required} onChange=${v => set({ ...f, required: v })} label="Needed" />Needed</label>`}
      ${picks && html`<label class="row sm"><${Toggle} checked=${!!f.other} onChange=${v => set({ ...f, other: v })}
        label="A word of one's own too" />A word of one's own too</label>`}
      <label class="row sm"><${Toggle} checked=${!!f.advanced} onChange=${v => set({ ...f, advanced: v })}
        label="Under More options" />Under More options</label>
      ${f.kind === "text" && html`<label class="row sm">
        <${Toggle} checked=${!!f.long} onChange=${v => set({ ...f, long: v })} label="Several lines" />Several lines</label>`}
      <span class="grow"></span><button class="btn sm icon ghost" title="Remove this field" aria-label="Remove this field" onClick=${remove}>
        <${I} n="trash-2" /></button></span>
  </div>`;
}
const lines = (t) => String(t || "").split("\n").map(x => x.trim()).filter(Boolean);
const num = (v) => v === "" || v == null ? undefined : +v;
/* the form's fields as the settings write them */
const toField = (f) => {
  const alt = f.kind !== "check" && String(f.alt || "").trim() || undefined, picks = f.kind === "choice" || f.kind === "tags";
  const o = { name: f.name, kind: f.kind, label: f.label, flag: f.flag, hint: f.hint, required: f.kind !== "check" && !alt && !!f.required || undefined,
    advanced: !!f.advanced || undefined, section: f.section || undefined, icon: f.icon || undefined, alt, alt_as: alt && f.alt_as || undefined };
  if (f.kind === "text") o.long = !!f.long || undefined;
  if (f.kind === "number") { o.min = num(f.min); o.max = num(f.max); o.step = num(f.step); }
  if (picks) {
    if (f.from) o.from = f.from; else o.options = String(f.options || "").split(",").map(x => x.trim()).filter(Boolean);
    o.other = !!f.other || undefined;
  }
  if (f.kind === "file") o.accept = String(f.accept || "").split(/[\s,]+/).filter(Boolean);
  if (!["file", "check"].includes(f.kind) && !alt && f.default !== "" && f.default != null) o.default = f.kind === "number" ? +f.default : f.default;
  return o;
};
const fromTool = (t) => ({ name: t.name, label: t.label || "", detail: t.detail || "", icon: t.icon || "workflow", gpu: !!t.gpu, program: t.command[0],
  args: t.command.slice(1).join("\n"), resume: (t.resume || []).join("\n"),
  fields: (t.fields || []).map(f => ({ ...f, options: (f.options || []).join(", "), accept: (f.accept || []).join(" ") })) });

/* add a tool from the dashboard, or change one that was added here */
function ToolEditor({ name, ui, onClose }) {
  const [E] = useJSON("tool-editor", [], 0);
  const [d, setD] = useState(null);
  useEffect(() => {
    if (E && !d) {
      const t = E.made.find(x => x.name === name);
      setD(t ? fromTool(t) : { name: "", label: "", detail: "", icon: "workflow", gpu: false, program: E.programs[0] || "", args: "", resume: "", fields: [] });
    }
  }, [E]);
  const up = (k) => (e) => setD({ ...d, [k]: e.currentTarget.value });
  const save = async () => {
    const tool = { name: d.name.trim(), label: d.label.trim(), detail: d.detail.trim(), icon: d.icon, gpu: d.gpu, command: [d.program, ...lines(d.args)],
      resume: lines(d.resume), fields: d.fields.map(toField) };
    const r = await api("tool-save", { tool });
    ui.toast(r.message || r.error || "Failed", !r.ok);
    if (r.ok) onClose(true);
  };
  const remove = async () => {
    if (!(await ui.ask({ title: "Remove this tool?", text: "It leaves the Tools page. Its program and the files it made stay where they are.", yes: "Remove",
      danger: true }))) return;
    const r = await api("tool-delete", { name });
    ui.toast(r.message || r.error || "Failed", !r.ok);
    if (r.ok) onClose(true);
  };
  return html`<${Modal} cls="tooled" onClose=${() => onClose(false)} label=${name ? "Change a tool" : "Add a tool"}>
    <div class="ph"><h2><${I} n="pencil" />${name ? "Change a tool" : "Add a tool"}</h2>
      <div class="acts"><button class="btn sm icon ghost" aria-label="Close" onClick=${() => onClose(false)}><${I} n="x" /></button></div></div>
    ${!E || !d ? html`<div class="pagemsg">Loading…</div>` : html`<div class="createform">
      <p class="pnote nopad">A tool is a program that runs on this computer with what people type into its form. Only programs in the folders the settings name can be chosen: <span class="mono" translate="no" dir="ltr">${E.dirs.join(" ")}</span></p>
      <div class="duo2"><label class="field"><span>Name</span><input class="inp mono" translate="no" dir="ltr" disabled=${!!name} maxlength="24"
        placeholder="short-name" value=${d.name} onInput=${up("name")} /></label>
        <label class="field"><span>Title on the page</span><input class="inp" dir="auto" maxlength="60" value=${d.label} onInput=${up("label")} /></label></div>
      <label class="field"><span>What it does</span><input class="inp" dir="auto" maxlength="300" value=${d.detail} onInput=${up("detail")} /></label>
      <div class="duo2"><label class="field"><span>Program</span><select class="sel mono" translate="no" dir="ltr" value=${d.program} onChange=${up("program")}>
          ${!E.programs.includes(d.program) && html`<option value=${d.program}>${d.program || "–"}</option>`}
            ${E.programs.map(x => html`<option value=${x} key=${x}>${x}</option>`)}</select></label>
        <label class="field"><span>Icon</span><select class="sel" translate="no" value=${d.icon} onChange=${up("icon")}>
          ${ICONS.map(x => html`<option value=${x} key=${x}>${x}</option>`)}</select></label></div>
      <div class="duo2"><label class="field"><span>Words always given to it, one a line</span>
        <textarea class="inp ta mono" translate="no" dir="ltr" rows="2" value=${d.args} onInput=${up("args")}></textarea></label>
        <label class="field"><span>Words to carry on after a cut, one a line</span>
          <textarea class="inp ta mono" translate="no" dir="ltr" rows="2" placeholder=${"--job\n{job}"} value=${d.resume}
          onInput=${up("resume")}></textarea></label></div>
      <label class="row"><${Toggle} checked=${d.gpu} onChange=${v => setD({ ...d, gpu: v })}
        label="It uses the GPU" />It uses the GPU: one such tool runs at a time, and it respects a booking</label>
      <div class="side-sub">The form</div>
      ${d.fields.map((f, i) => html`<${FieldRow} key=${i} f=${f} lists=${E.lists || []}
        set=${x => setD({ ...d, fields: d.fields.map((y, j) => j === i ? x : y) })}
        remove=${() => setD({ ...d, fields: d.fields.filter((_, j) => j !== i) })} />`)}
      <div><button class="btn sm" onClick=${() => setD({ ...d, fields: [...d.fields, { name: "", kind: "text", label: "" }] })}>
        <${I} n="plus" />Add a field</button></div>
      <div class="gobar">${name && html`<button class="btn ghost danger" onClick=${remove}><${I} n="trash-2" />Remove the tool</button>`}
        <span class="grow"></span>
        <button class="btn ghost" onClick=${() => onClose(false)}>Cancel</button>
          <button class="btn primary" disabled=${!d.name.trim() || !d.program} onClick=${save}>Save</button></div>
    </div>`}<//>`;
}

/* only one file of a tool is "the result of the step before": choosing it for one field takes it from the others */
const f_one = (t, name, x, old) => { if (x?.prev && old) for (const k of Object.keys(old)) if (k !== name && old[k]?.prev) old[k] = null; return x; };

/* The tools to choose from. A few stand in one row; many are grouped by the kind of work, each kind with its
   colour, and a box finds one by a word of its name or of what it does. */
function Picker({ tools, runs, sel, onPick }) {
  const [q, setQ] = useState("");
  const busy = (x) => runs.some(r => r.tool === x.name && r.status === "running");
  const card = (x, many) => html`<button role="tab" aria-selected=${String(x.name === sel)} class="tpl" key=${x.name} title=${many ? x.detail : null}
    onClick=${() => onPick(x.name)}>
    <${Kind} n=${x.icon} /><span><b translate="no">${x.label}</b>
      ${(!many || busy(x)) && html`<small>${busy(x) ? "running" : x.gpu ? "uses the GPU" : ""}</small>`}</span></button>`;
  if (tools.length <= 6) return html`<div class="tplrow" data-span="12" role="tablist" aria-label="Tools">${tools.map(x => card(x, false))}</div>`;
  const word = q.trim().toLowerCase();
  const shown = tools.filter(x => !word || (x.label + " " + x.detail).toLowerCase().includes(word));
  return html`<section class="toolpick" data-span="12">
    <div class="inp-i sm-s"><${I} n="search" /><input class="inp" type="search" placeholder="Find a tool" aria-label="Find a tool" value=${q}
      onInput=${e => setQ(e.currentTarget.value)} /></div>
    ${KINDS.map(([k, name]) => [k, name, shown.filter(x => kindOf(x.icon) === k)]).filter(g => g[2].length).map(([k, name, list]) =>
      html`<div class="toolgroup" key=${k}>
      <h3 class="toolhead" data-k=${k}>${name}</h3><div class="toolgrid" role="tablist" aria-label=${name}>${list.map(x => card(x, true))}</div></div>`)}
    ${!shown.length && html`<p class="muted sm">No tool has that word.</p>`}
  </section>`;
}

export function ToolsPage({ S, ui }) {
  const live = (S.tools?.running || []).length > 0 || (S.tools?.queued || []).length > 0;
  const [T, reload] = useJSON("tools", [live], live ? 2500 : 15000);
  const [sel, setSel] = useState(() => lsGet("hikma.tool", null)), [vals, setVals] = useState({}), [log, setLog] = useState(null);
  const [chain, setChain] = useState([]), [at, setAt] = useState(""), [edit, setEdit] = useState(null);
  const t = T?.tools.find(x => x.name === sel) || T?.tools[0];
  useEffect(() => { if (t) lsSet("hikma.tool", t.name); }, [t?.name]);
  if (!T) return html`<div class="pagemsg">Loading…</div>`;
  const admin = !S.me || S.me.role === "admin";
  const v = vals[t?.name] || {};
  const val = (f) => f.name in v ? v[f.name] : f.default ?? null;
  const set = (name, x) => setVals(o => ({ ...o, [t.name]: { ...(o[t.name] || {}), [name]: f_one(t, name, x, o[t.name]) } }));
  const missing = t ? t.fields.filter(f => f.required && !filled(val(f))) : [];
  const follows = chain.length > 0, takes = t ? t.fields.filter(f => f.kind === "file") : [];
  const handed = takes.find(f => val(f)?.prev);
  const first = follows ? T.tools.find(x => x.name === chain[0].tool) : t;
  const running = first && T.runs.find(r => r.status === "running" && (r.tool === first.name || (first.gpu && T.tools.find(x => x.name === r.tool)?.gpu)));
  const step = () => {
    const values = {};
    for (const f of t.fields) {
      const x = val(f);
      if (x != null && x !== "" && !x.prev) values[f.name] = f.kind === "file" ? (x.upload ? { upload: x.upload } : { output: x.output }) : x;
    }
    return { tool: t.name, label: t.label, values, into: handed?.name };
  };
  const ready = !missing.length && (!follows || handed);
  const then = () => { setChain([...chain, step()]); setVals(o => ({ ...o, [t.name]: {} })); };
  const start = async (queue) => {
    const steps = [...chain, step()];
    if (!queue && first.gpu && S.gpu?.chat_idle != null && S.gpu.chat_idle < 180 && !(await ui.ask({ title: "The chat model was in use a moment ago",
      text: "A tool that uses the GPU may unload the chat model to make room. Start it now, or add it to the queue for later.", yes: "Start now" }))) return;
    await ui.act("tool-run", "tool-run", { tool: steps[0].tool, values: steps[0].values,
      then: steps.slice(1).map(x => ({ tool: x.tool, values: x.values, into: x.into })), queue: queue || undefined, at: queue && at ? at : undefined });
    setChain([]); setAt("");
    reload();
  };
  /* where the list of tools fills the screen (a phone), choosing one brings its form into view */
  const pick = (name) => {
    setSel(name);
    requestAnimationFrame(() => {
      const f = document.getElementById("tool-form");
      if (f && f.getBoundingClientRect().top > innerHeight * 0.6) f.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  };
  return html`<div class="grid page">
    <div class="pagehead withact"><div><h1>Tools</h1>
      <p class="muted">Your own programs, started from any device. Hikma runs them, shows how far they are, keeps what they make and tells your phone when they end.</p></div>
      ${T.editor && admin && html`<button class="btn" onClick=${() => setEdit({ name: null })}><${I} n="plus" />Add a tool</button>`}</div>
    ${T.problems.map(p => html`<div class="alert warn" data-span="12" key=${p}><${I} n="triangle-alert" />
      <span>A tool in the settings was left out: <span translate="no">${p}</span></span></div>`)}
    ${!T.tools.length ? html`<section class="panel" data-span="12">
      <div class="empty"><${I} n="workflow" /><span>No tools yet. List a program in the settings file and it appears here with a form.</span>
      <a class="doclink" href="guide.html?doc=tools" target="_blank" rel="noopener noreferrer">How to add a tool</a></div></section>` : html`
    <${Picker} tools=${T.tools} runs=${T.runs} sel=${t.name} onPick=${pick} />
    <section class="panel" data-span="12" id="tool-form">
      <div class="ph"><h2><${I} n=${t.icon} /><span translate="no">${t.label}</span></h2>
        ${t.made && admin && html`<div class="acts"><button class="btn sm ghost" onClick=${() => setEdit({ name: t.name })}>
          <${I} n="pencil" />Change</button></div>`}</div>
      ${follows && html`<div class="chainbar"><${I} n="list-ordered" />
        ${chain.map((c, i) => html`<span class="tag" key=${i} translate="no">${i + 1} · ${c.label}</span>`)}
        <span class="tag acc">${`${chain.length + 1} · `}<span translate="no">${t.label}</span></span>
        <span class="muted sm">Each tool works on what the one before it made. Choose the next tool above and fill in its form.</span><span class="grow"></span>
        <button class="btn sm ghost" onClick=${() => setChain([])}><${I} n="x" />Start over</button></div>`}
      ${t.detail && html`<p class="pnote" translate="no" dir="auto">${t.detail}</p>`}
      ${usualText(t.usual) && html`<p class="pnote">${usualText(t.usual)}
        ${t.usual.wh >= 0.5 ? ` · ${t.usual.wh < 1000 ? Math.round(t.usual.wh) + " Wh" : (t.usual.wh / 1000).toFixed(2) + " kWh"}` : ""}</p>`}
      ${t.gpu && riskText(S) && html`<p class="pnote warn-t">
        ${riskText(S)} ${t.resume ? "If the power goes, this tool carries on by itself afterwards." : "A long run may be cut off."}</p>`}
      ${t.gpu && S.gpu?.claim && html`<p class="pnote warn-t">The GPU is booked by <span translate="no">
        ${S.gpu.claim.by}</span> until ${clock(S.gpu.claim.until)}. A tool added to the queue starts when the booking ends.</p>`}
      <div class="createform">
        <${Form} t=${t} val=${val} set=${set} ui=${ui} max=${T.upload_max} follows=${follows} />
        <div class="gobar"><span class="muted sm">${follows && !takes.length ? "This tool takes no file, so it cannot follow another. Choose a different one."
            : missing.length ? html`Still needed: <span translate="no">${missing.map(f => f.label).join(", ")}</span>`
            : follows && !handed ? "Choose which file is the result of the step before."
            : running ? (running.tool !== first.name
              ? `${running.label} is running and uses the GPU too. Wait for it, stop it, or add this to the queue.` : `${running.label} is running. Wait for it, stop it, or add this to the queue.`)
            : first.gpu ? "It uses the GPU: one such tool runs at a time." : ""}</span><span class="grow"></span>
          ${(Object.keys(v).length > 0 || follows) && html`<button class="btn ghost" onClick=${() => {
            setVals(o => ({ ...o, [t.name]: {} }));
          }}>Reset</button>`}
          <button class="btn ghost" disabled=${!ready || chain.length >= 5} title="Add another tool that works on what this one makes" onClick=${then}>
            <${I} n="arrow-right" />Then…</button>
          <label class="field attime"><span>Not before</span><input class="inp" type="time" value=${at} onInput=${e => setAt(e.currentTarget.value)} /></label>
          <button class="btn" disabled=${!ready || ui.busy.has("tool-run")} title="It starts by itself when the tool and the GPU are free"
            onClick=${() => start(true)}><${I} n="hourglass" />Add to queue</button>
          <button class="btn primary" disabled=${!!running || !ready || ui.busy.has("tool-run")} onClick=${() => start(false)}><${I} n="play" />
            ${ui.busy.has("tool-run") ? "Starting…" : "Start"}</button></div>
      </div>
    </section>`}
    ${(T.runs.length > 0 || T.tools.length > 0) && html`<section class="panel" data-span="12">
      <div class="ph"><h2><${I} n="history" />Runs</h2></div>
      <${Runs} T=${T} ui=${ui} reload=${reload} onLog=${setLog} />
      ${!T.survives_restart && T.tools.length > 0
        && html`<p class="pnote">${T.tools.some(x => x.resume)
        ? "On this machine a running tool stops when the dashboard restarts. Those that can carry on do so afterwards."
        : "On this machine a running tool stops when the dashboard restarts."}</p>`}
    </section>`}
    ${log && html`<${TextModal} title=${log.label} onClose=${() => setLog(null)} load=${async () => (await api("tool-log?id=" + log.id)).text} />`}
    ${edit && html`<${ToolEditor} name=${edit.name} ui=${ui} onClose=${(changed) => { setEdit(null); if (changed) reload(); }} />`}
  </div>`;
}
