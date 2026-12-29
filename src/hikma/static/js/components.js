/* Hikma dashboard · components.js */
import { html, useState, useEffect, useRef, useCallback, useErrorBoundary } from "./preact.js";
import { GB, I, ago, api } from "./lib.js";
import { Says, Wait, later } from "./messages.js";

/* the viewer of 3D models is code that only a 3D model needs */
export const Model3D = later(() => import("./viewer3d.js"), "Model3D");

/* ---------------- small components ---------------- */
export function Toggle({ checked, disabled, onChange, label }) {
  return html`<label class="tog"><input type="checkbox" role="switch" aria-label=${label} checked=${!!checked} disabled=${disabled}
    onChange=${(e) => { const v = e.currentTarget.checked; e.currentTarget.checked = !v; onChange(v); }} /><span></span></label>`;
}
/* A part of the page that fails says so and can be tried again; the rest of the page goes on. The server writes it to
   the activity log (once an hour for the same fault), so the owner hears of a page that failed for someone else. */
export function Guard({ name, children }) {
  const [err, again] = useErrorBoundary((e) => {
    console.warn(`Hikma: ${name} failed:`, e);
    api("page-error", { where: name, error: String(e?.message || e).slice(0, 300), stack: String(e?.stack || "").slice(0, 2000) }).catch(() => {});
  });
  if (!err) return children;
  return html`<div class="oops" role="alert"><${I} n="triangle-alert" />
    <p><b>This part of the page stopped working.</b> <code translate="no">${String(err.message || err)}</code></p>
    <button type="button" class="btn sm" onClick=${again}><${I} n="rotate-cw" />Try again</button></div>`;
}
/* a panel without the usual heading; `at` names it for the messages of what is pressed in it */
export function Box({ at, id, cls, span = 12, label, children }) {
  return html`<section class=${"panel" + (cls ? " " + cls : "")} id=${id} data-span=${span} data-says=${at}
    aria-label=${label}>${children}<${Says} at=${at} /></section>`;
}
export function Panel({ id, span, title, icon, acts, children }) {
  return html`<section class="panel" id=${"p-" + id} data-span=${span} data-says=${"p-" + id} aria-labelledby=${"h-" + id}>
    <div class="ph"><h2 id=${"h-" + id}><${I} n=${icon} />${title}</h2>${acts && html`<div class="acts">${acts}</div>`}</div>
    <${Guard} name=${title}>${children}<//>
    <${Says} at=${"p-" + id} />
  </section>`;
}
let modals = 0;
export function Modal({ cls, onClose, children, label }) {
  const ref = useRef(), says = useRef(null);
  says.current ??= "d-" + ++modals;
  useEffect(() => {
    const d = ref.current;
    d.showModal();
    const close = () => onClose && onClose();
    d.addEventListener("close", close);
    const click = (e) => { if (e.target === d) d.close(); };
    d.addEventListener("click", click);
    return () => { d.removeEventListener("close", close); d.removeEventListener("click", click); if (d.open) d.close(); };
  }, []);
  return html`<dialog ref=${ref} class=${cls} data-says=${says.current} aria-label=${label}>${children}<${Says} at=${says.current} /></dialog>`;
}
export const Mark = () => html`<svg class="mark" viewBox="0 0 64 64" aria-hidden="true"><g fill="var(--accent)"><rect x="14" y="14" width="36" height="36" />
  <rect x="14" y="14" width="36" height="36" transform="rotate(45 32 32)" /></g><circle cx="32" cy="32" r="10" fill="var(--bg)" />
    <circle cx="32" cy="32" r="4.2" fill="var(--accent)" /></svg>`;

export const chip = (icon, text, title) => text == null || text === "" ? null : html`<span class="chip" title=${title || ""}><${I} n=${icon} />${text}</span>`;

/* ---------------- logs, media, confirm ---------------- */
export const LOG_NAMES = [["chat", "Chat server"], ["speech", "Speech-to-text"], ["comfyui", "ComfyUI"], ["openwebui", "Open WebUI"],
  ["alerts", "Phone alerts (ntfy)"], ["comfy-idle", "ComfyUI idle unload"], ["dashboard", "This dashboard"]];
export function Logs({ name, onClose, services }) {
  /* the built-in names, then any service of the owner's own */
  const names = [...LOG_NAMES, ...(services || []).filter(v => !LOG_NAMES.some(([k]) => k === v.name)).map(v => [v.name, v.label])];
  const [n, setN] = useState(name), [text, setText] = useState(null), [err, setErr] = useState(null), pre = useRef();
  const load = useCallback(async () => {
    setText(null); setErr(null);
    try { const d = await api(`logs?name=${encodeURIComponent(n)}&n=400`); setText((d.text || d.error || "(empty)").replace(/\x1b\[[0-9;]*m/g, "")); }
    catch (e) { setErr(e.message); }
  }, [n]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (pre.current) pre.current.scrollTop = pre.current.scrollHeight; }, [text]);
  return html`<${Modal} cls="logs" onClose=${onClose} label="Logs">
    <div class="dh"><b>Logs</b>
      <select class="sel" id="logsel" aria-label="Service" onChange=${(e) => setN(e.currentTarget.value)}>
        ${names.map(([v, t]) => html`<option value=${v} selected=${v === n}>${t}</option>`)}</select>
      <button class="btn sm" onClick=${load}><${I} n="rotate-cw" />Refresh</button>
      <button class="btn icon ghost" aria-label="Close" onClick=${onClose}><${I} n="x" /></button></div>
    ${text == null ? html`<${Wait} err=${err} again=${load} />` : html`<pre ref=${pre}>${text}</pre>`}
  <//>`;
}
export function Media({ o, onClose }) {
  const src = "/api/output?f=" + encodeURIComponent(o.path), seen = o.type === "image" || o.type === "video";
  return html`<${Modal} cls="media" onClose=${onClose} label=${o.name}>
    <div class="dh"><b>${o.name}</b><span class="mono muted" style="font-size:12px">${GB(o.size)} · ${ago(o.mtime)}</span>
      <a class="btn sm" href=${src} target="_blank" rel="noopener"><${I} n=${seen ? "maximize-2" : "download"} />${seen ? "Full size" : "Download"}</a>
      <button class="btn icon ghost" aria-label="Close" onClick=${onClose}><${I} n="x" /></button></div>
    <div class=${"stage" + (o.type === "3d" ? " s3d" : "")}>
      ${o.type === "image" ? html`<img src=${src} alt=${o.name} />` : o.type === "video" ? html`<video src=${src} controls autoplay playsinline></video>`
      : o.type === "audio" ? html`<audio src=${src} controls autoplay></audio>`
      : o.type === "3d" ? html`<${Model3D} src=${src} name=${o.name} size=${o.size} />`
      : html`<div class="noprev"><${I} n="file-text" s=${40} /><p>This file has no preview here. Download it to open it.</p></div>`}</div>
  <//>`;
}
/* A question before something happens. With c.input ({label, value, max}) it asks for one line of text and answers with it. */
export function Confirm({ c, onDone }) {
  const yes = useRef(), box = useRef();
  const [typed, setTyped] = useState(c.input?.value || "");
  useEffect(() => {
    setTimeout(() => { if (c.input) { box.current?.focus(); box.current?.select(); } else yes.current?.parentElement.querySelector(".cancel")?.focus(); }, 0);
  }, []);
  const done = () => onDone(c.input ? typed.trim() || false : true);
  return html`<${Modal} cls="confirm asks" onClose=${() => onDone(false)} label=${c.title}>
    <form class="askform" onSubmit=${e => { e.preventDefault(); done(); }}>
    <div class="body"><h3>${c.title}</h3>${c.text && html`<p>${c.text}</p>`}${c.more && html`<p>${c.more}</p>`}
      ${c.input && html`<label class="field"><span>${c.input.label}</span><input ref=${box} class="inp" dir="auto" maxlength=${c.input.max || 80} value=${typed}
        onInput=${e => setTyped(e.currentTarget.value)} /></label>`}</div>
    <div class="foot"><button type="button" class="btn cancel" onClick=${() => onDone(false)}>Cancel</button>
      ${c.alt && html`<button type="button" class="btn" onClick=${() => onDone("alt")}>${c.alt.label}</button>`}
      <button ref=${yes} class=${"btn " + (c.danger ? "danger solid" : "primary")} disabled=${c.input && !typed.trim()}>
        ${c.yes || "Confirm"}</button></div></form>
  <//>`;
}

/* A number without typing: with few steps a less and a more button, with more of them a slider beside the box, else the box alone.
   `start` is where the buttons count from while the box is empty. */
export function NumberInput({ value, onChange, min, max, step, label, start, look }) {
  const steps = step ? (max - min) / step : Infinity;
  const fit = (x) => Math.min(max, Math.max(min, +(+x).toFixed(6)));
  const from = value ?? start ?? min, empty = value == null || value === "";
  const box = html`<input class="inp" type="number" min=${min} max=${max} step=${step || "any"} aria-label=${label} value=${value ?? ""}
    onInput=${e => onChange(e.currentTarget.value === "" ? null : +e.currentTarget.value)} />`;
  if (look === "stepper" || !look && steps <= 40) return html`<span class="stepper">
    <button type="button" class="btn icon" aria-label="Less" disabled=${+from <= min} onClick=${() => onChange(fit(+from - step))}><${I} n="minus" /></button>
    ${box}
    <button type="button" class="btn icon" aria-label="More" disabled=${!empty && +value >= max} onClick=${() => onChange(fit(empty ? +from : +from + step))}>
      <${I} n="plus" /></button></span>`;
  if (look === "slider" || !look && steps <= 2000) return html`<span class="slide"><input type="range" min=${min} max=${max} step=${step} aria-label=${label}
    value=${from} onInput=${e => onChange(fit(e.currentTarget.value))} />${box}</span>`;
  return box;
}

/* runs of two or more half-width panels flow in two columns; everything else sits on the grid */
export function layout(list) {
  const out = [];
  for (let i = 0; i < list.length;) {
    if (list[i].span === 6 && list[i + 1]?.span === 6) {
      const run = [];
      while (list[i]?.span === 6) run.push(list[i++]);
      out.push({ duo: run, key: "duo-" + run[0].id });
    } else out.push(list[i++]);
  }
  return out;
}

/* An answer that was asked for before the page was drawn: its panel starts full, and nothing below it has to move. */
const had = new Map();
export const have = (path, answer) => had.set(path, answer);
const take = (path) => { const d = had.get(path); had.delete(path); return d ?? null; };
export function useJSON(path, deps, every) {
  const was = useRef(null);
  const [d, setD] = useState(() => was.current = take(path)), [err, setErr] = useState(null);
  const load = useCallback(async () => {
    if (path == null) return;  // nothing to ask for yet
    try {
      const r = await fetch("/api/" + path, { cache: "no-store" }); const j = await r.json();
      if (!r.ok) throw new Error(j.error || r.status); setD(j); setErr(null);
    }
    catch (e) { setErr(e.message); }
  }, [path]);
  useEffect(() => {
    if (was.current == null) load();
    was.current = null;
    const t = every && setInterval(() => { if (!document.hidden) load(); }, every);
    addEventListener("hikma-changed", load);  // something was undone
    return () => { clearInterval(t); removeEventListener("hikma-changed", load); };
  }, [load, every, ...(deps || [])]);
  return [d, load, err];
}

export const bar = (pct, cls) => html`<span class=${"mini " + (cls || "")}><i style=${{ width: Math.max(0, Math.min(100, pct)) + "%" }}></i></span>`;

export function TextModal({ title, load, onClose }) {
  const [t, setT] = useState(null), [err, setErr] = useState(null), ref = useRef();
  const get = () => {
    setErr(null);
    load().then(x => { setT(x || "(empty)"); setTimeout(() => { if (ref.current) ref.current.scrollTop = 1e9; }, 0); }).catch(e => setErr(e.message));
  };
  useEffect(get, []);
  return html`<${Modal} cls="logs" onClose=${onClose} label=${title}>
    <div class="ph"><h2><${I} n="file-text" />${title}</h2>
      <div class="acts"><button class="btn sm icon ghost" aria-label="Close" onClick=${onClose}><${I} n="x" /></button></div></div>
    ${t == null ? html`<${Wait} err=${err} again=${get} />`
      : html`<pre class="code" ref=${ref} role="group" aria-label=${title} tabindex="0">${t}</pre>`}<//>`;
}

export function Seg({ value, options, onChange, label }) {
  return html`<div class="seg" role="group" aria-label=${label}>
    ${options.map(([v, t]) => html`<button key=${v} aria-pressed=${String(value === v)} onClick=${() => onChange(v)}>${t}</button>`)}</div>`;
}

export function Stat({ k, v, sub }) {
  return html`<div class="stat"><small>${k}</small><b class="num">${v}</b>${sub && html`<span class="muted sm">${sub}</span>`}</div>`;
}
/* the same tiles while their numbers are on the way, so that nothing below them moves when they come */
export const StatsSoon = ({ names, err }) => html`<div class="stats" data-span="12">${names.map(k => html`<${Stat} key=${k} k=${k} v="–"
  sub=${err ? "not known" : "Checking…"} />`)}</div>`;
