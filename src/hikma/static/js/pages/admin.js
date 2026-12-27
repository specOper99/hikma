/* Hikma dashboard · pages/admin.js */
import { html, useState, useEffect, useRef } from "../preact.js";
import { Modal, Panel, Seg, useJSON } from "../components.js";
import { GB, I, ago, api, fmtN, liveModel, mname, now, riskText } from "../lib.js";
import { Services } from "../overview.js";
import { NewerPanel } from "./newer.js";
import { BesidePanel } from "./beside.js";
import { ChatKeysPanel } from "./keys.js";
import { AlertRulesPanel, SessionsPanel } from "./ops.js";
import { PlannerPanel, SetupPanel, VersionRow } from "./setup.js";

/* ---------------- admin pages: models and system ---------------- */
export function HelperNote({ ok }) {
  if (ok) return null;
  const cmd = "sudo bash root/install.sh";
  return html`<div class="setup-note"><${I} n="shield" /><div><b>One-time setup needed for root changes</b>
    <p>Adding, removing and installing chat models, system updates and restarts need a small root helper. Run this once on the server (in a terminal, or over Tailscale SSH):</p>
    <div class="copyline"><code>${cmd}</code><button class="btn sm" onClick=${() => navigator.clipboard?.writeText(cmd)}><${I} n="copy" />Copy</button></div>
    <p class="muted sm">It installs <code>/usr/local/sbin/hikma-root</code>, which can only do the listed jobs and checks every path it is given. Undo: <code>sudo rm /usr/local/sbin/hikma-root /etc/sudoers.d/hikma</code></p></div></div>`;
}

export function TaskList({ tasks, ui, kinds }) {
  const list = (tasks || []).filter(t => !kinds || kinds.includes(t.kind));
  if (!list.length) return html`<div class="quiet">No downloads or updates yet.</div>`;
  const icon = { running: "loader-circle", done: "circle-check", failed: "circle-x", cancelled: "octagon-x" };
  return html`<div class="hist">${list.map(t => html`<div class="task ${t.status}" key=${t.id}>
    <div class="t1"><svg class=${"i " + ({ done: "ok", failed: "bad", cancelled: "warn" }[t.status] || "")} width="16" height="16"><use href=${"/static/icons.svg?v=10#" + icon[t.status]} /></svg>
      <b>${t.title}</b><span class="grow"></span>
      ${t.status === "running" && t.progress != null && html`<span class="num">${Math.round(t.progress)}%</span>`}
      ${t.status !== "running" && t.ended && html`<span class="muted sm">${ago(t.ended)}</span>`}
      ${t.status === "running" && t.kind === "download" && html`<button class="btn sm ghost" onClick=${() => ui.act("task:" + t.id, "task-cancel", { id: t.id })}>Cancel</button>`}</div>
    ${t.status === "running" && t.progress != null && html`<div class="track"><i style=${{ width: t.progress + "%" }}></i></div>`}
    ${t.detail && html`<small class=${"mono " + (t.status === "failed" ? "bad-t" : "muted")}>${t.detail}</small>`}
  </div>`)}</div>`;
}

export function RemoveModel({ p, onDone }) {
  const [del, setDel] = useState(false);
  const own = p.files.filter(f => !f.shared);
  return html`<${Modal} cls="confirm" onClose=${() => onDone(null)} label=${"Remove " + p.name}>
    <div class="body"><h3>Remove ${p.name}?</h3>
      <p>It disappears from the chat server's list and from Open WebUI after the chat server restarts.</p>
      <div class="choice">
        <label><input type="radio" name="rm" checked=${!del} onChange=${() => setDel(false)} /><span><b>Keep the files</b><small>You can add it back later.</small></span></label>
        <label><input type="radio" name="rm" checked=${del} onChange=${() => setDel(true)} /><span><b>Delete its files too</b>
          <small>${own.length ? `Frees ${GB(own.reduce((a, f) => a + f.size, 0))} (${own.length} file${own.length > 1 ? "s" : ""}). Files another model also uses are kept.` : "All its files are shared with another model and are kept."}</small></span></label>
      </div></div>
    <div class="foot"><button class="btn cancel" onClick=${() => onDone(null)}>Cancel</button>
      <button class="btn danger solid" onClick=${() => onDone({ del })}>${del ? "Remove and delete" : "Remove"}</button></div>
  <//>`;
}

const CTX_SIZES = [4096, 8192, 16384, 32768, 65536, 131072, 262144];

/* Context length, thinking limit, LoRA and chat template of one chat model. onDone gets only what changed. */
/* the usual limits on a model's thinking, in tokens */
const THINK = [1024, 2048, 4096, 8192, 16384];
export function ModelSettings({ p, inv, onDone }) {
  const lora0 = p.files.find(f => f.role === "lora")?.path || "";
  const think0 = p.thinking == null ? "default" : String(p.thinking) === "0" ? "off" : "limit";
  const [ctx, setCtx] = useState(String(p.ctx || "")), [think, setThink] = useState(think0);
  const [limit, setLimit] = useState(think0 === "limit" ? String(p.thinking) : "2000");
  const [lora, setLora] = useState(lora0), [custom, setCustom] = useState(!!p.template);
  const [text, setText] = useState(""), [was, setWas] = useState(""), [err, setErr] = useState(null);
  useEffect(() => {
    if (!p.template) return;
    fetch("/api/preset-template?id=" + encodeURIComponent(p.id)).then(r => r.json())
      .then(d => { setText(d.text || ""); setWas(d.text || ""); }).catch(e => setErr(String(e)));
  }, []);
  const loras = inv.chat_files.filter(f => /lora/i.test(f.rel) && (f.path === lora0 || !f.used_by.some(u => u !== p.id)));
  const sizes = [...new Set([...CTX_SIZES, +p.ctx || 0])].filter(Boolean).sort((a, b) => a - b);
  const save = () => {
    const body = {};
    if (ctx !== String(p.ctx || "")) body.ctx = ctx ? +ctx : null;
    const th = think === "limit" ? String(Math.round(+limit)) : think;
    const th0 = think0 === "limit" ? String(p.thinking) : think0;
    if (th !== th0) body.thinking = th;
    if (lora !== lora0) body.lora = lora;
    if (custom ? text !== was : !!p.template) body.template = custom ? text : "";
    onDone(Object.keys(body).length ? body : null);
  };
  const [ownLimit, setOwnLimit] = useState(false);
  const bad = (think === "limit" && !(+limit >= 1 && +limit <= 1000000)) || (custom && !text.trim());
  return html`<${Modal} cls="confirm ms-wide" onClose=${() => onDone(null)} label=${"Settings: " + p.name}>
    <div class="body"><h3>Settings</h3><p translate="no">${p.name}</p>
      <label class="field"><span>Context length</span>
        <select class="sel" value=${ctx} onChange=${e => setCtx(e.currentTarget.value)}>
          <option value="">The model's own</option>
          ${sizes.map(n => html`<option value=${String(n)}>${`${Math.round(n / 1024)}K tokens`}</option>`)}</select></label>
      <div class="field"><span>Thinking</span>
        <div class="ms-row"><${Seg} label="Thinking" value=${think} onChange=${setThink} options=${[["default", "The model's own"], ["off", "Off"], ["limit", "Limit"]]} />
          ${think === "limit" && html`<${Seg} label="Thinking limit in tokens" value=${THINK.includes(+limit) && !ownLimit ? +limit : "own"} onChange=${x => { setOwnLimit(x === "own"); if (x !== "own") setLimit(String(x)); }}
            options=${[...THINK.map(n => [n, `${n / 1024}K`]), ["own", "Other…"]]} />`}
          ${think === "limit" && (ownLimit || !THINK.includes(+limit)) && html`<label class="ms-num"><input class="inp" type="number" min="1" max="1000000" step="100" value=${limit} onInput=${e => setLimit(e.currentTarget.value)} aria-label="Thinking limit in tokens" /><span>tokens</span></label>`}</div>
        <small class="muted">A limit stops a model that spends its whole answer thinking.</small></div>
      <label class="field"><span>LoRA (a small add-on file that changes how the model answers)</span>
        <select class="sel" value=${lora} onChange=${e => setLora(e.currentTarget.value)}>
          <option value="">None</option>
          ${loras.map(f => html`<option value=${f.path} translate="no">${f.rel}</option>`)}</select>
        ${!loras.length && html`<small class="muted">No LoRA file is in the chat model folder. Download one on this page with the target "chat".</small>`}</label>
      <div class="field"><span>Chat template</span>
        <div class="ms-row"><${Seg} label="Chat template" value=${custom ? "own" : "builtin"} onChange=${v => setCustom(v === "own")} options=${[["builtin", "Built into the model"], ["own", "My own"]]} /></div>
        ${custom && html`<textarea class="inp ms-area" translate="no" spellcheck=${false} value=${text} onInput=${e => setText(e.currentTarget.value)}
          placeholder="Paste a Jinja chat template" aria-label="Chat template text"></textarea>`}
        <small class="muted">Use your own when the chat server refuses the template that came with the model.</small>
        ${err && html`<small class="bad-t">${err}</small>`}</div>
      <p class="pnote nopad ms-note">Changes apply after the chat server restarts.</p></div>
    <div class="foot"><button class="btn cancel" onClick=${() => onDone(null)}>Cancel</button>
      <button class="btn primary" disabled=${bad} onClick=${save}>Save</button></div>
  <//>`;
}

export function TypeConfirm({ c, onDone }) {
  const [v, setV] = useState("");
  return html`<${Modal} cls="confirm" onClose=${() => onDone(false)} label=${c.title}>
    <div class="body"><h3>${c.title}</h3><p>${c.text}</p>
      <label class="field"><span>Type <b class="mono">${c.word}</b> to confirm</span><input class="inp" value=${v} onInput=${e => setV(e.currentTarget.value)} autofocus /></label></div>
    <div class="foot"><button class="btn cancel" onClick=${() => onDone(false)}>Cancel</button>
      <button class="btn danger solid" disabled=${v.trim().toLowerCase() !== c.word} onClick=${() => onDone(true)}>${c.yes}</button></div>
  <//>`;
}

export function ChatPresets({ S, inv, ui, reload }) {
  const [rm, setRm] = useState(null), [edit, setEdit] = useState(null);
  const live = S.models && liveModel(S);
  const st = Object.fromEntries((S.models || []).map(m => [m.id, m]));
  const sizes = Object.fromEntries(inv.chat_files.map(f => [f.path, f]));
  const pending = inv.presets.some(p => !inv.router_presets.includes(p.id)) || inv.router_presets.some(id => !inv.presets.find(p => p.id === id));
  const remove = async (p) => {
    const files = p.files.map(f => ({ ...f, size: sizes[f.path]?.size || 0, shared: (sizes[f.path]?.used_by || []).length > 1 }));
    const r = await new Promise(res => setRm({ p: { ...p, files }, res }));
    setRm(null);
    if (r) { await ui.act("rm:" + p.id, "preset-remove", { id: p.id, delete_files: r.del }); reload(); }
  };
  return html`<${Panel} id="m-chat" span=${12} title="Chat models" icon="message-square"
      acts=${html`${pending && html`<button class="btn sm" disabled=${ui.busy.has("restart:chat")} onClick=${() => ui.act("restart:chat", "service", { name: "chat", action: "restart" },
        { title: "Restart the chat server?", text: live ? `This unloads ${mname(live)} and applies the model list changes. Chats in progress stop.` : "This applies the model list changes.", yes: "Restart" })}><${I} n="rotate-cw" />Apply changes</button>`}`}>
    ${pending && html`<p class="pnote warn-t">The model list changed. Restart the chat server to apply it.</p>`}
    <div class="table"><div class="tr th"><span>Model</span><span>Size</span><span>Context</span><span>Status</span><span></span></div>
    ${inv.presets.map(p => {
      const m = st[p.id], s = m?.status || p.status, b = ui.busy.has("model:" + p.id) || ui.busy.has("rm:" + p.id);
      const isDef = S.settings?.default_model === p.id;
      return html`<div class="tr" key=${p.id}>
        <span class="nm"><b>${p.name}</b><small class="mono">${[p.id, p.quant, p.files.length > 1 ? p.files.map(f => f.role).filter((r, i, a) => r !== "model" && a.indexOf(r) === i).map(r => "+" + r).join(" ") : null].filter(Boolean).join(" · ")}</small></span>
        <span class="num">${p.size ? GB(p.size) : "–"}</span>
        <span class="num">${p.ctx ? Math.round(p.ctx / 1024) + "K" : "auto"}</span>
        <span><span class="tag ${{ loaded: "ok", loading: "warn", sleeping: "acc" }[s] || ""}">${{ unloaded: "off", sleeping: "asleep" }[s] || s}</span>${isDef && html` <span class="tag acc" title="Chat mode loads this model">default</span>`}</span>
        <span class="end">
          ${s === "unloaded" ? html`<button class="btn sm" disabled=${b} onClick=${() => ui.act("model:" + p.id, "model", { model: p.id, action: "load" },
              live ? { title: `Load ${p.name}?`, text: `This unloads ${mname(live)}.`, yes: "Load" } : null)}>Load</button>`
            : ["loaded", "loading", "sleeping"].includes(s) ? html`<button class="btn sm" disabled=${b} onClick=${() => ui.act("model:" + p.id, "model", { model: p.id, action: "unload" })}>Unload</button>` : null}
          ${!isDef && html`<button class="btn sm icon ghost" title="Make this the model Chat mode loads" aria-label=${"Make default: " + p.name} onClick=${() => ui.act("settings", "settings", { default_model: p.id })}><${I} n="star" /></button>`}
          <button class="btn sm icon ghost" title=${inv.helper ? "Settings: context, thinking, LoRA, chat template" : "Needs the one-time setup"} aria-label=${"Settings: " + p.name}
            disabled=${b || !inv.helper} onClick=${() => setEdit(p)}><${I} n="sliders-horizontal" /></button>
          <button class="btn sm icon ghost danger" title=${inv.helper ? "Remove this model" : "Needs the one-time setup"} aria-label=${"Remove " + p.name}
            disabled=${b || !inv.helper || ["loaded", "loading"].includes(s) || isDef} onClick=${() => remove(p)}><${I} n="trash-2" /></button>
        </span></div>`;
    })}</div>
    ${rm && html`<${RemoveModel} p=${rm.p} onDone=${rm.res} />`}
    ${edit && html`<${ModelSettings} p=${edit} inv=${inv} onDone=${async (body) => {
      const p = edit; setEdit(null);
      if (body) { await ui.act("set:" + p.id, "preset-set", { id: p.id, ...body }); reload(); }
    }} />`}
  <//>`;
}

/* what each chat model is for and how much it is used, with a line of the owner's own words, and what could go */
export function LibraryPanel({ S, ui }) {
  const [L, reload] = useJSON("library", [], 60000);
  if (!L) return null;
  const admin = S.me?.role === "admin", t = L.tidy;
  const when = (m) => m.days_ago == null ? "never used" : m.days_ago === 0 ? "used today" : m.days_ago === 1 ? "used yesterday" : `used ${m.days_ago} days ago`;
  const facts = (m) => [when(m), m.requests_30 ? `${fmtN(m.requests_30)} requests in 30 days` : null,
    m.speed ? `${m.speed} tok/s` : m.tested ? `${m.tested} tok/s in a test` : null].filter(Boolean).join(" · ");
  const save = (m, note) => { if (note.trim() !== m.note) ui.act("note:" + m.id, "model-note", { id: m.id, note }).then(reload); };
  return html`<${Panel} id="m-lib" span=${12} title="Which model for what" icon="list-ordered">
    <p class="pnote">Your own note for each model, with how recently and how much it is used. Most recently used first.</p>
    <div class="lib">${L.models.map(m => html`<div class="librow" key=${m.id}>
      <div class="nm"><b translate="no">${m.name}</b><small>${facts(m)}</small></div>
      ${admin ? html`<input class="inp" dir="auto" translate="no" maxlength="200" value=${m.note} placeholder="What is it good for?" aria-label=${"Note for " + m.name}
          onChange=${e => save(m, e.currentTarget.value)} />`
        : html`<span class="muted" translate="no" dir="auto">${m.note}</span>`}</div>`)}</div>
    ${(t.stale.length > 0 || t.unused_files.n > 0 || t.staging > 1e9) && html`<div class="side-sub pad">Could be tidied away</div><div class="rows libtidy">
      ${t.stale.length > 0 && html`<div><div class="nm"><b>${`Models not used for ${t.stale_days} days or more`}</b>
        <small class="wrap" translate="no">${t.stale.map(x => `${x.name} (${GB(x.frees)})`).join(", ")}</small></div>
        <span class="num">${GB(t.stale.reduce((a, x) => a + x.frees, 0))}</span></div>`}
      ${t.unused_files.n > 0 && html`<div><div class="nm"><b>Files that no model uses</b><small class="wrap">${`${t.unused_files.n} in Files on disk, under Unused.`}</small></div>
        <span class="num">${GB(t.unused_files.bytes)}</span></div>`}
      ${t.staging > 1e9 && html`<div><div class="nm"><b>Downloads that were never installed</b>
        <small class="wrap">Unfinished or leftover files in the staging folder. Clean them up on the System page when no download is running.</small></div>
        <span class="num">${GB(t.staging)}</span></div>`}</div>`}
  <//>`;
}

export function Files({ inv, ui, reload }) {
  const [only, setOnly] = useState(false), [open, setOpen] = useState(null);
  const unused = inv.chat_files.filter(f => !f.used_by.length);
  const list = only ? unused : inv.chat_files;
  const delChat = async (f) => { await ui.act("del:" + f.path, "chat-files-delete", { paths: [f.path] },
    { title: `Delete ${f.rel}?`, text: `No chat model uses this file. Deleting frees ${GB(f.size)} and cannot be undone.`, yes: "Delete", danger: true }); reload(); };
  const delComfy = async (f) => { await ui.act("del:" + f.path, "comfy-model-delete", { paths: [f.path] },
    { title: `Delete ${f.rel}?`, text: `${f.link ? "This removes the link only; the file it points to stays." : `Frees ${GB(f.size)}. Workflows that use it stop working.`} This cannot be undone.`, yes: "Delete", danger: true }); reload(); };
  return html`<${Panel} id="m-files" span=${12} title="Files on disk" icon="hard-drive"
      acts=${html`<span class="muted sm">${GB(inv.disk.free)} free of ${GB(inv.disk.total)}</span>
        <div class="seg"><button aria-pressed=${String(!only)} onClick=${() => setOnly(false)}>All</button><button aria-pressed=${String(only)} onClick=${() => setOnly(true)}>Unused ${unused.length ? `(${unused.length})` : ""}</button></div>`}>
    <div class="side-sub pad">Chat server · /var/lib/llama/models</div>
    ${list.length ? html`<div class="table files">${list.map(f => html`<div class="tr" key=${f.path}>
      <span class="nm"><b class="mono">${f.rel}</b></span><span class="num">${GB(f.size)}</span>
      <span class="used">${f.used_by.length ? f.used_by.map(u => html`<span class="tag">${u}</span>`) : html`<span class="tag warn">unused</span>`}</span>
      <span class="end">${!f.used_by.length && html`<button class="btn sm icon ghost danger" disabled=${!inv.helper || ui.busy.has("del:" + f.path)} title=${inv.helper ? "Delete" : "Needs the one-time setup"} aria-label=${"Delete " + f.rel} onClick=${() => delChat(f)}><${I} n="trash-2" /></button>`}</span>
    </div>`)}</div>` : html`<div class="quiet mx">Every chat model file is in use.</div>`}
    <div class="side-sub pad">ComfyUI · ~/AI/ComfyUI/models</div>
    <div class="folders">${inv.comfy.map(c => html`<div class="fold" key=${c.folder}>
      <button class="fh" aria-expanded=${String(open === c.folder)} onClick=${() => setOpen(open === c.folder ? null : c.folder)}>
        <${I} n=${open === c.folder ? "chevron-down" : "chevron-right"} /><b>${c.folder}</b><span class="muted sm">${c.files.length} file${c.files.length > 1 ? "s" : ""}</span><span class="grow"></span><span class="num">${GB(c.size)}</span></button>
      ${open === c.folder && html`<div class="table files">${c.files.map(f => html`<div class="tr" key=${f.path}>
        <span class="nm"><b class="mono">${f.rel.split("/").slice(1).join("/")}</b>${f.link && html`<small> link</small>`}</span><span class="num">${GB(f.size)}</span><span></span>
        <span class="end"><button class="btn sm icon ghost danger" disabled=${ui.busy.has("del:" + f.path)} title="Delete" aria-label=${"Delete " + f.rel} onClick=${() => delComfy(f)}><${I} n="trash-2" /></button></span></div>`)}</div>`}
    </div>`)}</div>
  <//>`;
}

export function GetModels({ S, inv, ui, want }) {
  const [q, setQ] = useState(""), [kind, setKind] = useState("gguf"), [res, setRes] = useState(null), [busy, setBusy] = useState(false);
  const [repo, setRepo] = useState(null), [pick, setPick] = useState(new Set()), [target, setTarget] = useState("chat");
  const [asId, setAsId] = useState(""), [ctx, setCtx] = useState("65536"), [err, setErr] = useState(null);
  const search = async (e) => {
    e?.preventDefault(); if (!q.trim()) return;
    setBusy(true); setErr(null); setRepo(null);
    try { const r = await fetch(`/api/hf/search?q=${encodeURIComponent(q)}&kind=${kind}`); const j = await r.json(); if (!r.ok) throw new Error(j.error); setRes(j); }
    catch (x) { setErr(x.message); } setBusy(false);
  };
  const openRepo = async (id) => {
    setBusy(true); setErr(null); setPick(new Set());
    try {
      const r = await fetch(`/api/hf/files?repo=${encodeURIComponent(id)}`); const j = await r.json(); if (!r.ok) throw new Error(j.error);
      setRepo(j); const gg = j.groups.some(g => g.gguf); setTarget(gg ? "chat" : "comfy:" + (inv.comfy_folders.includes("diffusion_models") ? "diffusion_models" : inv.comfy_folders[0]));
      setAsId(id.split("/")[1].toLowerCase().replace(/-gguf$/, "").replace(/[^a-z0-9._-]+/g, "-").slice(0, 40));
    } catch (x) { setErr(x.message); } setBusy(false);
  };
  /* another panel asked for a repository's files (Newer models): open it here and bring this panel into view */
  useEffect(() => { if (want) { openRepo(want.repo); document.getElementById("p-m-get")?.scrollIntoView({ behavior: "smooth", block: "start" }); } }, [want]);
  const chosen = repo ? repo.groups.filter(g => pick.has(g.key)) : [];
  const total = chosen.reduce((a, g) => a + g.size, 0);
  const hasMain = chosen.some(g => g.role === "model");
  const start = async () => {
    const body = { repo: repo.repo, files: chosen.flatMap(g => g.files.map(f => f.path)), target };
    if (target === "chat" && hasMain && asId) body.preset = { id: asId, ctx: +ctx || null };
    await ui.act("download", "download", body, { title: `Download ${GB(total)}?`, text: `${chosen.map(g => g.name).join(", ")} from ${repo.repo}${target === "chat" ? body.preset ? `, added to the chat models as "${asId}"` : ", into the chat model folder" : ` into ComfyUI's ${target.slice(6)} folder`}. Every file is checked against its published checksum.${riskText(S) ? " " + riskText(S) + " A download that is cut off continues afterwards." : ""}`, yes: "Download" });
    setPick(new Set());
  };
  return html`<${Panel} id="m-get" span=${12} title="Get models from Hugging Face" icon="download">
    <form class="searchbar" onSubmit=${search}>
      <div class="inp-i"><${I} n="search" /><input class="inp" placeholder="Search models, e.g. qwen4 35b, flux, wan video…" value=${q} onInput=${e => setQ(e.currentTarget.value)} aria-label="Search Hugging Face" /></div>
      <div class="seg"><button type="button" aria-pressed=${String(kind === "gguf")} onClick=${() => setKind("gguf")}>Chat (GGUF)</button><button type="button" aria-pressed=${String(kind === "all")} onClick=${() => setKind("all")}>Everything</button></div>
      <button class="btn primary" disabled=${busy || !q.trim()}>${busy ? "Searching…" : "Search"}</button>
    </form>
    ${err && html`<p class="pnote bad-t">${err}</p>`}
    ${repo ? html`<div class="repo">
        <div class="repo-h"><button class="btn sm ghost" onClick=${() => setRepo(null)}><${I} n="arrow-left" />Results</button>
          <b class="mono">${repo.repo}</b><a class="btn sm ghost" href=${"https://huggingface.co/" + repo.repo} target="_blank" rel="noopener noreferrer"><${I} n="external-link" />Model card</a></div>
        ${repo.groups.length ? html`<div class="table pickt">${repo.groups.map(g => html`<label class="tr" key=${g.key}>
            <span><input type="checkbox" checked=${pick.has(g.key)} onChange=${() => setPick(p => { const n = new Set(p); n.has(g.key) ? n.delete(g.key) : n.add(g.key); return n; })} /></span>
            <span class="nm"><b class="mono">${g.key}</b><small>${g.fit && g.fit !== "unknown" && html`<span class=${"fit " + g.fit.replace(" ", "-")} title="Rough estimate: weights + context + buffers against this machine's GPU memory">${{ fits: "fits", tight: "tight fit", "too big": "too big" }[g.fit]}</span> `}${[g.parts > 1 ? `${g.parts} parts` : null, g.role !== "model" ? { vision: "vision add-on (mmproj)", draft: "speed-up draft model" }[g.role] : null].filter(Boolean).join(" · ")}</small></span>
            <span class="num">${GB(g.size)}</span></label>`)}</div>` : html`<div class="quiet mx">No model files in this repository.</div>`}
        ${chosen.length > 0 && html`<div class="dlbar">
          <label class="field"><span>Install for</span><select class="sel" value=${target} onChange=${e => setTarget(e.currentTarget.value)}>
            <option value="chat" disabled=${!chosen.every(g => g.gguf)}>Chat server${!inv.helper ? " (needs setup)" : ""}</option>
            ${inv.comfy_folders.map(f => html`<option value=${"comfy:" + f}>ComfyUI · ${f}</option>`)}</select></label>
          ${target === "chat" && hasMain && html`<label class="field"><span>Chat model name</span><input class="inp mono" value=${asId} onInput=${e => setAsId(e.currentTarget.value.toLowerCase())} placeholder="leave empty to only download" /></label>
            <label class="field sm-f"><span>Context</span><select class="sel" value=${ctx} onChange=${e => setCtx(e.currentTarget.value)}>${[16384, 32768, 65536, 131072, 262144].map(n => html`<option value=${n}>${n / 1024}K</option>`)}</select></label>`}
          <span class="grow"></span>
          <span class="tot"><b class="num">${GB(total)}</b><small>${GB(inv.disk.free)} free</small></span>
          <button class="btn primary" disabled=${ui.busy.has("download") || (target === "chat" && !inv.helper) || total + 20e9 > inv.disk.free} onClick=${start}><${I} n="download" />Download</button>
        </div>`}
      </div>`
    : res && (res.length ? html`<div class="table results">${res.map(m => html`<button class="tr" key=${m.id} onClick=${() => openRepo(m.id)}>
          <span class="nm"><b class="mono">${m.id}</b><small>${[m.updated && "updated " + m.updated, ...m.tags].filter(Boolean).join(" · ")}</small></span>
          <span class="num">${fmtN(m.downloads)}<small> dl</small></span><span>${m.gated && html`<span class="tag warn" title="Needs a Hugging Face login and accepted terms">gated</span>`}</span><${I} n="chevron-right" /></button>`)}</div>`
      : html`<div class="quiet mx">Nothing found.</div>`)}
    ${!res && !repo && html`<p class="pnote">Downloads run on the server, resume after a dropped connection, and are checked against Hugging Face's checksums before they are installed. Chat models can be added to the model list in the same step.</p>`}
  <//>`;
}

export function ModelsPage({ S, ui }) {
  const [inv, reload, err] = useJSON("inventory?fresh=1", [], 30000);
  const running = (S.tasks || []).filter(t => t.status === "running").length;
  const prev = useRef(running), [want, setWant] = useState(null);
  useEffect(() => { if (prev.current > running) reload(); prev.current = running; }, [running]);
  if (!inv) return html`<div class="pagemsg">${err ? "Could not load: " + err : "Loading…"}</div>`;
  return html`<div class="grid page">
    <div class="pagehead" data-span="12"><h1>Models</h1><p class="muted">Everything installed on this server, and new models from Hugging Face.</p></div>
    <${HelperNote} ok=${inv.helper} />
    <${ChatPresets} S=${S} inv=${inv} ui=${ui} reload=${reload} />
    <${NewerPanel} S=${S} ui=${ui} onFiles=${(repo) => setWant({ repo })} />
    <${BesidePanel} S=${S} ui=${ui} />
    <${GetModels} S=${S} inv=${inv} ui=${ui} want=${want} />
    <${Panel} id="m-tasks" span=${12} title="Downloads" icon="hourglass" acts=${(S.tasks || []).some(t => t.status !== "running") && html`<button class="btn sm ghost" onClick=${() => ui.act("task-clear", "task-clear", {})}>Clear finished</button>`}>
      <div class="padded"><${TaskList} tasks=${S.tasks} ui=${ui} kinds=${["download"]} /></div><//>
    <${LibraryPanel} S=${S} ui=${ui} />
    <${PlannerPanel} S=${S} />
    <${Files} inv=${inv} ui=${ui} reload=${reload} />
  </div>`;
}

const ROLE_TEXT = { viewer: "can look, can't change anything", operator: "everyday control: modes, models, services, jobs, chat", admin: "everything" };
export function AccessPanel({ S, ui }) {
  const isAdmin = S.me?.role === "admin";
  const [A, reload] = useJSON(isAdmin ? "tokens" : "status", [isAdmin], 0);
  const [name, setName] = useState(""), [role, setRole] = useState("viewer"), [made, setMade] = useState(null);
  if (!isAdmin) return html`<${Panel} id="s-access" span=${6} title="Access" icon="shield">
    <div class="padded"><p class="pnote nopad">You are signed in as <b>${S.me?.who}</b> with the <b>${S.me?.role}</b> role: ${ROLE_TEXT[S.me?.role] || ""}.</p></div><//>`;
  if (!A || !A.tokens) return null;
  const create = async () => {
    const d = await api("token-create", { name: name.trim(), role });
    if (d.ok) { setMade({ name: name.trim(), token: d.token }); setName(""); reload(); } else ui.toast(d.error, true);
  };
  const revoke = (t) => ui.act("tok:" + t.id, "token-revoke", { id: t.id }, { title: `Revoke the token "${t.name}"?`,
    text: "Anything using it stops working at once. This can't be undone.", yes: "Revoke", danger: true }).then(reload);
  const users = Object.entries(A.users || {});
  return html`<${Panel} id="s-access" span=${6} title="Access" icon="shield">
    <p class="pnote">You (the machine owner) are always an admin. Other people use their own Tailscale account; scripts use tokens.</p>
    <div class="side-sub pad">People</div>
    <div class="rows">
      <div><div class="nm"><b>This machine and your Tailscale account</b><small>admin · ${ROLE_TEXT.admin}</small></div></div>
      ${users.map(([login, r]) => html`<div key=${login}><div class="nm"><b class="mono">${login}</b><small>${r} · ${ROLE_TEXT[r] || "unknown role"}</small></div></div>`)}
      <div><small class="muted">To add a person, share this machine with them in Tailscale, then add <code>"their@login" = "viewer"</code> under <code>[access] users</code> in the config file and restart Hikma.</small></div>
    </div>
    <div class="side-sub pad">API tokens</div>
    <div class="rows">${A.tokens.map(t => html`<div key=${t.id}><span class="led ok"></span><div class="nm"><b>${t.name}</b><small>${t.role} · made ${ago(t.created)} · ${t.last_used ? "used " + ago(t.last_used) : "never used"}</small></div>
        <button class="btn sm ghost danger" disabled=${ui.busy.has("tok:" + t.id)} onClick=${() => revoke(t)}>Revoke</button></div>`)}
      ${!A.tokens.length && html`<div><small class="muted">No tokens yet. Make one for Home Assistant, Prometheus or a script.</small></div>`}</div>
    ${made ? html`<div class="padded"><div class="tokenbox"><b>Copy the token for "${made.name}" now: it won't be shown again.</b>
        <div class="copyline"><code>${made.token}</code><button class="btn sm" onClick=${() => { navigator.clipboard?.writeText(made.token); ui.toast("Token copied"); }}><${I} n="copy" />Copy</button></div>
        <small class="muted">Use it as <code>Authorization: Bearer …</code></small>
        <button class="btn sm ghost" onClick=${() => setMade(null)}>Done</button></div></div>`
      : html`<form class="padded tokenform" onSubmit=${e => { e.preventDefault(); create(); }}>
        <label class="field"><span>Name</span><input class="inp" value=${name} onInput=${e => setName(e.currentTarget.value)} placeholder="e.g. home assistant" maxlength="60" /></label>
        <label class="field"><span>Role</span><select class="sel" value=${role} onChange=${e => setRole(e.currentTarget.value)}>
          ${["viewer", "operator", "admin"].map(r => html`<option value=${r}>${r}</option>`)}</select></label>
        <button class="btn" disabled=${!name.trim()}><${I} n="plus" />Make token</button></form>`}
  <//>`;
}

export function SystemPage({ S, ui }) {
  const [sys, reload, err] = useJSON("system", [], 8000);
  const [typed, setTyped] = useState(null);
  if (!sys) return html`<div class="pagemsg">${err ? "Could not load: " + err : "Loading…"}</div>`;
  const up = sys.updates || {}, upd = (sys.tasks || []).find(t => t.kind === "updates" && t.status === "running");
  const job = S.comfy?.running, dl = (S.tasks || []).some(t => t.status === "running");
  const reboot = async () => {
    if (!(await new Promise(res => setTyped({ title: "Restart the computer?", word: "restart", yes: "Restart now",
      text: `Everything stops for about a minute${S.models && liveModel(S) ? `, and ${mname(liveModel(S))} has to load again` : ""}. Services come back on their own, and so does this dashboard.`, res })))) return setTyped(null);
    setTyped(null); await ui.act("reboot", "reboot", { confirm: "restart" });
  };
  const clean = (kind, label, text) => ui.act("clean:" + kind, "cleanup", { kind }, { title: label + "?", text, yes: "Clean up" }).then(reload);
  const row = (k, v) => html`<div class="kv"><span>${k}</span><code>${v || "–"}</code></div>`;
  return html`<div class="grid page">
    <div class="pagehead" data-span="12"><h1>System</h1><p class="muted">Updates, restarts and housekeeping, from anywhere on your tailnet.</p></div>
    <${HelperNote} ok=${sys.helper} />
    <div class="duo"><div class="col">
      <${Panel} id="s-updates" span=${6} title="System updates" icon="refresh-cw"
          acts=${html`<button class="btn sm" disabled=${!sys.helper || !!upd || ui.busy.has("upd-check")} onClick=${() => ui.act("upd-check", "updates-check", {}).then(reload)}>Check now</button>`}>
        <div class="padded">
          ${sys.updates?.reboot && html`<div class="alert warn inl"><${I} n="triangle-alert" /><span>A restart is needed to finish earlier updates.</span></div>`}
          ${upd ? html`<div class="task"><div class="t1"><${I} n="loader-circle" /><b>${upd.title}</b></div><small class="mono muted">${upd.detail}</small></div>`
          : up.checked ? html`<p class="pnote nopad">${up.items.length ? `${up.items.length} update${up.items.length > 1 ? "s" : ""} available` : "Everything is up to date"} · checked ${ago(up.checked)}</p>
            ${up.items.length > 0 && html`<div class="table upd">${up.items.slice(0, 60).map(x => html`<div class="tr" key=${x.name}><span class="mono">${x.name}</span><span class="mono muted">${x.old} → ${x.new}</span></div>`)}</div>
              <div class="jc-acts"><button class="btn primary" disabled=${ui.busy.has("upd")} onClick=${() => ui.act("upd", "updates-install", {},
                { title: `Install ${up.items.length} update${up.items.length > 1 ? "s" : ""}?`, text: "Packages are upgraded, never removed. Services keep running; some updates take effect after a restart.", yes: "Install" }).then(reload)}>Install updates</button></div>`}`
          : html`<p class="pnote nopad">${sys.helper ? "Not checked yet." : "Needs the one-time setup."}</p>`}
          ${(sys.tasks || []).filter(t => t.kind === "updates" && t.status !== "running").slice(0, 1).map(t => html`<small class=${"mono " + (t.status === "failed" ? "bad-t" : "muted")}>Last: ${t.title} · ${t.detail} · ${ago(t.ended)}</small>`)}
        </div><//>
      <${Panel} id="s-power" span=${6} title="Restart" icon="power">
        <div class="padded">
          <p class="pnote nopad">Restart the whole computer. ${job ? "A ComfyUI job is running, so restart is blocked until it finishes." : dl ? "A download or update is running, so restart is blocked." : "Nothing is running that a restart would cut off."}</p>
          <div class="jc-acts"><button class="btn danger" disabled=${!sys.helper || job || dl || ui.busy.has("reboot")} onClick=${reboot}><${I} n="power" />Restart computer…</button></div>
        </div><//>
    </div><div class="col">
      <${Panel} id="s-ver" span=${6} title="Software" icon="cpu">
        <${VersionRow} />${row("Operating system", sys.os)}${row("Kernel", sys.kernel)}${row("llama.cpp", sys.llama)}${row("ComfyUI", sys.comfyui)}${row("Open WebUI image", sys.openwebui)}${row("Docker", sys.docker)}
        ${row("Root helper", sys.helper ? "installed" : "not installed")}<//>
      <${Panel} id="s-clean" span=${6} title="Free up space" icon="eraser">
        <div class="rows">
          ${[["docker", "Unused Docker images", "Old container images and build cache", "Removes images no container uses. Open WebUI and ntfy keep theirs."],
             ["journal", "System logs", sys.cleanup?.journal ? `${sys.cleanup.journal} now; trims to 1 GB` : "Trims to 1 GB", "Older log entries are deleted.", true],
             ["comfy-temp", "ComfyUI temp files", sys.cleanup?.["comfy-temp"] ? GB(sys.cleanup["comfy-temp"]) : "empty", "Preview images from past jobs are deleted. Saved outputs stay."],
             ["staging", "Partial downloads", sys.cleanup?.staging ? GB(sys.cleanup.staging) : "empty", "Unfinished downloads are deleted and would start from zero."]].map(([k, t, d, txt, root]) => html`<div key=${k}>
            <div class="nm"><b>${t}</b><small>${d}</small></div>
            <div class="end"><button class="btn sm" disabled=${ui.busy.has("clean:" + k) || (root && !sys.helper)} onClick=${() => clean(k, "Clean up " + t.toLowerCase(), txt)}>Clean</button></div></div>`)}
        </div><//>
    </div></div>
    <div class="duo"><div class="col"><${SessionsPanel} /><${AccessPanel} S=${S} ui=${ui} /><${ChatKeysPanel} S=${S} ui=${ui} /></div><div class="col"><${AlertRulesPanel} ui=${ui} /><${SetupPanel} /></div></div>
    <${Services} S=${S} ui=${ui} span=${12} />
    ${typed && html`<${TypeConfirm} c=${typed} onDone=${typed.res} />`}
  </div>`;
}
