/* Hikma dashboard · pages/admin.js */
import { html, useState, useEffect, useRef } from "../preact.js";
import { Modal, Panel, Seg, bar, useJSON } from "../components.js";
import { DataList, Name, Rows, When } from "../list.js";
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

const TASK = { running: ["loader-circle", "acc", "running"], done: ["circle-check", "ok", "done"], failed: ["circle-x", "bad", "failed"],
  cancelled: ["octagon-x", "warn", "stopped"] };
export function TaskList({ tasks, ui, kinds }) {
  const list = (tasks || []).filter(t => !kinds || kinds.includes(t.kind));
  return html`<${DataList} id="downloads" label="Downloads" items=${list} sort="-started" rowKey=${t => t.id} rowName=${t => t.title}
    empty="No downloads or updates yet." cols=${[
      { id: "name", label: "What", main: true, get: t => t.title, text: t => `${t.title} ${t.detail || ""}`,
        cell: t => html`<${Name} pre=${html`<${I} c=${TASK[t.status]?.[1]} n=${TASK[t.status]?.[0] || "info"} />`} b=${t.title}
          small=${t.detail && html`<span class=${"mono" + (t.status === "failed" ? " bad-t" : "")}>${t.detail}</span>`} title=${t.detail} />` },
      { id: "status", label: "Status", get: t => TASK[t.status]?.[2], cell: t => t.status === "running" && t.progress != null
        ? html`<span class="num">${bar(t.progress)}${Math.round(t.progress)}%</span>` : html`<span class="tag ${TASK[t.status]?.[1] || ""}">
        ${TASK[t.status]?.[2] || t.status}</span>` },
      { id: "size", label: "Size", num: true, get: t => t.size, cell: t => t.size ? GB(t.size) : "–" },
      { id: "started", label: "Started", num: true, get: t => t.started, cell: t => html`<${When} t=${t.started} />` }]}
    filters=${[{ id: "status", label: "Status", get: t => TASK[t.status]?.[2] }]}
    acts=${t => t.status === "running" && t.kind === "download" ? [{ label: "Cancel", icon: "x", run: () => ui.act("task:" + t.id, "task-cancel", { id: t.id })
      }] : []}
    batch=${[{ label: "Take off the list", icon: "eraser", can: t => t.status !== "running", run: (ts) => ui.act("task-clear", "task-clear",
      { ids: ts.map(t => t.id) }) }]} />`;
}

export function RemoveModel({ p, onDone }) {
  const [del, setDel] = useState(false);
  const own = p.files.filter(f => !f.shared);
  return html`<${Modal} cls="confirm" onClose=${() => onDone(null)} label=${"Remove " + p.name}>
    <div class="body"><h3>Remove ${p.name}?</h3>
      <p>It disappears from the chat server's list and from Open WebUI after the chat server restarts.</p>
      <div class="choice">
        <label><input type="radio" name="rm" checked=${!del} onChange=${() => setDel(false)} />
          <span><b>Keep the files</b><small>You can add it back later.</small></span></label>
        <label><input type="radio" name="rm" checked=${del} onChange=${() => setDel(true)} /><span><b>Delete its files too</b>
          <small>${own.length ? `Frees ${GB(own.reduce((a, f) => a + f.size, 0))} (${own.length} file${own.length > 1 ? "s"
            : ""}). Files another model also uses are kept.` : "All its files are shared with another model and are kept."}</small></span></label>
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
        <div class="ms-row"><${Seg} label="Thinking" value=${think} onChange=${setThink}
          options=${[["default", "The model's own"], ["off", "Off"], ["limit", "Limit"]]} />
          ${think === "limit" && html`<${Seg} label="Thinking limit in tokens" value=${THINK.includes(+limit) && !ownLimit ? +limit : "own"} onChange=${x => {
            setOwnLimit(x === "own"); if (x !== "own") setLimit(String(x));
          }}
            options=${[...THINK.map(n => [n, `${n / 1024}K`]), ["own", "Other…"]]} />`}
          ${think === "limit" && (ownLimit || !THINK.includes(+limit)) && html`<label class="ms-num">
            <input class="inp" type="number" min="1" max="1000000" step="100" value=${limit} onInput=${e => setLimit(e.currentTarget.value)}
            aria-label="Thinking limit in tokens" /><span>tokens</span></label>`}</div>
        <small class="muted">A limit stops a model that spends its whole answer thinking.</small></div>
      <label class="field"><span>LoRA (a small add-on file that changes how the model answers)</span>
        <select class="sel" value=${lora} onChange=${e => setLora(e.currentTarget.value)}>
          <option value="">None</option>
          ${loras.map(f => html`<option value=${f.path} translate="no">${f.rel}</option>`)}</select>
        ${!loras.length
          && html`<small class="muted">No LoRA file is in the chat model folder. Download one on this page with the target "chat".</small>`}</label>
      <div class="field"><span>Chat template</span>
        <div class="ms-row"><${Seg} label="Chat template" value=${custom ? "own" : "builtin"} onChange=${v => setCustom(v === "own")}
          options=${[["builtin", "Built into the model"], ["own", "My own"]]} /></div>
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
      <label class="field"><span>Type <b class="mono">${c.word}</b> to confirm</span><input class="inp" value=${v} onInput=${e => setV(e.currentTarget.value)}
        autofocus /></label></div>
    <div class="foot"><button class="btn cancel" onClick=${() => onDone(false)}>Cancel</button>
      <button class="btn danger solid" disabled=${v.trim().toLowerCase() !== c.word} onClick=${() => onDone(true)}>${c.yes}</button></div>
  <//>`;
}

const LIVE = ["loaded", "loading", "sleeping"], STATUS = { unloaded: "off", sleeping: "asleep" };
const usedText = (days) => days == null ? html`<span class="muted">never</span>` : days === 0 ? "today" : days === 1 ? "yesterday" : `${days} days ago`;
export function ChatPresets({ S, inv, ui, reload }) {
  const [rm, setRm] = useState(null), [edit, setEdit] = useState(null);
  const live = S.models && liveModel(S);
  const st = Object.fromEntries((S.models || []).map(m => [m.id, m]));
  const sizes = Object.fromEntries(inv.chat_files.map(f => [f.path, f]));
  const pending = inv.presets.some(p => !inv.router_presets.includes(p.id)) || inv.router_presets.some(id => !inv.presets.find(p => p.id === id));
  /* what is known of each model: its files, how much it is used, and whether it fits beside what is in memory now */
  const [L, reloadL] = useJSON("library", [], 60000), [F] = useJSON("fit", [live?.id], 60000);
  const admin = S.me?.role === "admin", lib = Object.fromEntries((L?.models || []).map(m => [m.id, m])),
    fit = Object.fromEntries((F || []).map(f => [f.model, f]));
  const saveNote = (p, note) => { if (note.trim() !== p.note) ui.act("note:" + p.id, "model-note", { id: p.id, note }).then(reloadL); };
  const items = inv.presets.map(p => {
    const s = st[p.id]?.status || p.status, l = lib[p.id] || {}, f = fit[p.id] || {};
    return { ...p, st: s, isDef: S.settings?.default_model === p.id, busy: ui.busy.has("model:" + p.id) || ui.busy.has("rm:" + p.id), note: l.note || "",
      days_ago: l.days_ago, requests_30: l.requests_30 || 0, speed: l.speed, tested: l.tested,
      need: f.need, fits: LIVE.includes(s) || !!f.ok, extra: [...new Set(p.files.map(x => x.role))].filter(r => r !== "model") };
  });
  const remove = async (p) => {
    const files = p.files.map(f => ({ ...f, size: sizes[f.path]?.size || 0, shared: (sizes[f.path]?.used_by || []).length > 1 }));
    const r = await new Promise(res => setRm({ p: { ...p, files }, res }));
    setRm(null);
    if (r) { await ui.act("rm:" + p.id, "preset-remove", { id: p.id, delete_files: r.del }); reload(); }
  };
  return html`<${Panel} id="m-chat" span=${12} title="Chat models" icon="message-square"
      acts=${html`${pending && html`<button class="btn sm" disabled=${ui.busy.has("restart:chat")}
        onClick=${() => ui.act("restart:chat", "service", { name: "chat", action: "restart" },
        { title: "Restart the chat server?",
          text: live ? `This unloads ${mname(live)} and applies the model list changes. Chats in progress stop.` : "This applies the model list changes.",
          yes: "Restart" })}><${I} n="rotate-cw" />Apply changes</button>`}`}>
    ${pending && html`<p class="pnote warn-t">The model list changed. Restart the chat server to apply it.</p>`}
    <${DataList} id="models" cls="models" label="Chat models" items=${items} sort="name" rowKey=${p => p.id} rowName=${p => p.name} cols=${[
        { id: "name", label: "Model", main: true, get: p => p.name, text: p => `${p.name} ${p.id} ${p.quant || ""} ${p.note}`,
          cell: p => html`<${Name} b=${p.name} data
            small=${html`<span class="mono" translate="no">
            ${[p.id, p.quant, p.ctx ? Math.round(p.ctx / 1024) + "K" : null, ...p.extra.map(r => "+" + r)].filter(Boolean).join(" · ")}</span>`} />` },
        { id: "note", label: "Good for", get: p => p.note || null, cell: p => admin ? html`<textarea class="inp note" rows="2" dir="auto" translate="no"
          maxlength="200" value=${p.note} placeholder="What is it good for?" aria-label=${"Note for " + p.name}
              onKeyDown=${e => {
                if (e.key === "Enter") { e.preventDefault(); e.currentTarget.blur(); }
              }} onChange=${e => saveNote(p, e.currentTarget.value)} />`
          : html`<span class="sm" translate="no" dir="auto">${p.note}</span>` },
        { id: "size", label: "Size", num: true, get: p => p.size || null, cell: p => p.size ? GB(p.size) : "–" },
        { id: "need", label: "Memory", num: true, get: p => p.need,
          cell: p => p.need ? html`<span class=${p.fits ? "" : "warn-t"} title=${p.fits ? "Fits in memory now" : "Does not fit beside what is in memory now"}>
          ${Math.round(p.need / 2 ** 30)} GiB</span>` : F ? "–" : "…" },
        { id: "ctx", label: "Context", num: true, hide: true, get: p => +p.ctx || null, cell: p => p.ctx ? Math.round(p.ctx / 1024) + "K" : "auto" },
        { id: "used", label: "Last used", num: true, get: p => p.days_ago == null ? null : -p.days_ago, cell: p => usedText(p.days_ago) },
        { id: "requests", label: "Requests in 30 days", num: true, hide: true, get: p => p.requests_30, cell: p => fmtN(p.requests_30) },
        { id: "speed", label: "Speed", num: true, get: p => p.speed || p.tested, cell: p => p.speed || p.tested
          ? html`<span title=${p.speed ? "In real use" : "In a speed test"}>${p.speed || p.tested} tok/s</span>` : "–" },
        { id: "status", label: "Status", get: p => STATUS[p.st] || p.st,
          cell: p => html`<span class="tag ${{ loaded: "ok", loading: "warn", sleeping: "acc" }[p.st] || ""}">${STATUS[p.st] || p.st}</span>
          ${p.isDef && html` <span class="tag acc" title="Chat mode loads this model">default</span>`}` }]}
      filters=${[{ id: "fits", label: "Memory", get: p => p.fits ? "yes" : "no", options: [["yes", "Fits now"]] },
        { id: "loaded", label: "Status", get: p => LIVE.includes(p.st) ? "yes" : "no", options: [["yes", "Loaded"]] }]}
      acts=${p => [
        p.st === "unloaded" ? { label: "Load", text: true, disabled: p.busy, run: () => ui.act("model:" + p.id, "model", { model: p.id, action: "load" },
          live ? { title: `Load ${p.name}?`, text: `This unloads ${mname(live)}.`, yes: "Load" } : null) }
          : LIVE.includes(p.st) ? { label: "Unload", text: true, disabled: p.busy,
            run: () => ui.act("model:" + p.id, "model", { model: p.id, action: "unload" }) } : null,
        { label: "Settings", icon: "sliders-horizontal", title: inv.helper ? "Settings: context, thinking, LoRA, chat template" : "Needs the one-time setup",
          disabled: p.busy || !inv.helper, run: () => setEdit(p) },
        !p.isDef && { label: "Make default", icon: "star", title: "Make this the model Chat mode loads",
          run: () => ui.act("settings", "settings", { default_model: p.id }) },
        { label: "Remove", icon: "trash-2", danger: true, title: inv.helper ? "Remove this model" : "Needs the one-time setup", disabled: p.busy || !inv.helper
          || ["loaded", "loading"].includes(p.st) || p.isDef, run: () => remove(p) }]} />
    ${rm && html`<${RemoveModel} p=${rm.p} onDone=${rm.res} />`}
    ${edit && html`<${ModelSettings} p=${edit} inv=${inv} onDone=${async (body) => {
      const p = edit; setEdit(null);
      if (body) { await ui.act("set:" + p.id, "preset-set", { id: p.id, ...body }); reload(); }
    }} />`}
  <//>`;
}

/* what could go: models and files nobody has used for a while */
export function TidyPanel() {
  const [L] = useJSON("library", [], 60000), t = L?.tidy;
  if (!t || !(t.stale.length > 0 || t.unused_files.n > 0 || t.staging > 1e9)) return null;
  return html`<${Panel} id="m-lib" span=${12} title="Could be tidied away" icon="eraser">
    <${Rows}>
      ${t.stale.length > 0 && html`<div><div class="nm"><b>${`Models not used for ${t.stale_days} days or more`}</b>
        <small class="wrap" translate="no">${t.stale.map(x => `${x.name} (${GB(x.frees)})`).join(", ")}</small></div>
        <span class="num">${GB(t.stale.reduce((a, x) => a + x.frees, 0))}</span></div>`}
      ${t.unused_files.n > 0 && html`<div><div class="nm"><b>Files that no model uses</b>
        <small class="wrap">${`${t.unused_files.n} in Files on disk, under Unused.`}</small></div>
        <span class="num">${GB(t.unused_files.bytes)}</span></div>`}
      ${t.staging > 1e9 && html`<div><div class="nm"><b>Downloads that were never installed</b>
        <small class="wrap">Unfinished or leftover files in the staging folder. Clean them up on the System page when no download is running.</small></div>
        <span class="num">${GB(t.staging)}</span></div>`}<//>
  <//>`;
}

export function Files({ inv, ui, reload }) {
  const items = [...inv.chat_files.map(f => ({ ...f, kind: "Chat models", name: f.rel, chat: true })),
    ...inv.comfy.flatMap(c => c.files.map(f => ({ ...f, kind: "ComfyUI: " + c.folder, name: f.rel.split("/").slice(1).join("/"), used_by: [] })))];
  const can = (f) => f.chat ? !f.used_by.length && inv.helper : true;
  const del = async (fs) => {
    const chat = fs.filter(f => f.chat), comfy = fs.filter(f => !f.chat), one = fs.length === 1, links = comfy.filter(f => f.link);
    const sure = await ui.ask({ title: one ? `Delete ${fs[0].rel}?` : `Delete ${fs.length} files?`, yes: "Delete", danger: true,
      text: `${!one ? fs.map(f => f.rel).join(", ").slice(0, 400) + ". " : ""}${one && links.length ? "This removes the link only; the file it points to stays."
        : `Frees ${GB(fs.reduce((a, f) => a + (f.link ? 0 : f.size), 0))}.`}${chat.length ? " No chat model uses " + (chat.length > 1 ? "the chat model files."
        : one ? "this file." : "the chat model file.") : ""}${comfy.length && !(one && links.length)
        ? " ComfyUI workflows that use a deleted file stop working." : ""} This cannot be undone.` });
    if (!sure) return false;
    if (chat.length) await ui.act("del-files", "chat-files-delete", { paths: chat.map(f => f.path) });
    if (comfy.length) await ui.act("del-files", "comfy-model-delete", { paths: comfy.map(f => f.path) });
    reload();
  };
  const busy = ui.busy.has("del-files");
  return html`<${Panel} id="m-files" span=${12} title="Files on disk" icon="hard-drive"
    acts=${html`<span class="muted sm">${GB(inv.disk.free)} free of ${GB(inv.disk.total)}</span>`}>
    <${DataList} id="files" label="Files on disk" items=${items} sort="-size" rowKey=${f => f.path} rowName=${f => f.rel} cols=${[
        { id: "name", label: "File", main: true, get: f => f.name, text: f => f.rel, cell: f => html`<${Name} b=${f.name} mono data title=${f.path}>
          ${f.link && html` <span class="tag" title="A link: the file itself is somewhere else">link</span>`}<//>` },
        { id: "kind", label: "Kind", get: f => f.kind, cell: f => html`<span class="sm">${f.kind}</span>` },
        { id: "size", label: "Size", num: true, get: f => f.size, cell: f => GB(f.size) },
        { id: "used", label: "Used by", get: f => f.chat ? f.used_by.join(" ") || "unused" : null, cell: f => !f.chat
          ? html`<span class="faint" title="Hikma cannot tell which workflows use a file">–</span>` : html`<span class="tagrow">
          ${f.used_by.length ? f.used_by.map(u => html`<span class="tag" key=${u} translate="no">${u}</span>`)
          : html`<span class="tag warn">unused</span>`}</span>` },
        { id: "changed", label: "Changed", num: true, get: f => f.mtime, cell: f => html`<${When} t=${f.mtime} />` }]}
      filters=${[{ id: "unused", label: "Use", get: f => f.chat && !f.used_by.length ? "yes" : "no", options: [["yes", "Unused"]] },
        { id: "kind", label: "Kind", get: f => f.kind }]}
      acts=${f => f.chat && f.used_by.length ? [] : [{ label: "Delete", icon: "trash-2", danger: true, title: can(f) ? "Delete" : "Needs the one-time setup",
        disabled: !can(f) || busy, run: () => del([f]) }]}
      batch=${[{ label: "Delete", icon: "trash-2", danger: true, can, disabled: busy, run: del }]} /><//>`;
}

const FITS = { fits: "fits", tight: "tight fit", "too big": "too big" }, ROLE = { vision: "vision add-on (mmproj)", draft: "speed-up draft model" };
export function GetModels({ S, inv, ui, want }) {
  const [q, setQ] = useState(""), [kind, setKind] = useState("gguf"), [res, setRes] = useState(null), [busy, setBusy] = useState(false);
  const [repo, setRepo] = useState(null), [pick, setPick] = useState(new Set()), [target, setTarget] = useState("chat");
  const [asId, setAsId] = useState(""), [ctx, setCtx] = useState("65536"), [err, setErr] = useState(null);
  const search = async (e) => {
    e?.preventDefault(); if (!q.trim()) return;
    setBusy(true); setErr(null); setRepo(null);
    try {
      const r = await fetch(`/api/hf/search?q=${encodeURIComponent(q)}&kind=${kind}`);
      const j = await r.json(); if (!r.ok) throw new Error(j.error); setRes(j);
    }
    catch (x) { setErr(x.message); } setBusy(false);
  };
  const openRepo = async (id) => {
    setBusy(true); setErr(null); setPick(new Set());
    try {
      const r = await fetch(`/api/hf/files?repo=${encodeURIComponent(id)}`); const j = await r.json(); if (!r.ok) throw new Error(j.error);
      setRepo(j); const gg = j.groups.some(g => g.gguf);
      setTarget(gg ? "chat" : "comfy:" + (inv.comfy_folders.includes("diffusion_models") ? "diffusion_models" : inv.comfy_folders[0]));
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
    await ui.act("download", "download", body,
      { title: `Download ${GB(total)}?`,
      text: `${chosen.map(g => g.name).join(", ")} from ${repo.repo}${target === "chat" ? body.preset
      ? `, added to the chat models as "${asId}"` : ", into the chat model folder"
      : ` into ComfyUI's ${target.slice(6)} folder`}. Every file is checked against its published checksum.${riskText(S) ? " " + riskText(S)
      + " A download that is cut off continues afterwards." : ""}`, yes: "Download" });
    setPick(new Set());
  };
  return html`<${Panel} id="m-get" span=${12} title="Get models from Hugging Face" icon="download">
    <form class="searchbar" onSubmit=${search}>
      <div class="inp-i"><${I} n="search" /><input class="inp" placeholder="Search models, e.g. qwen4 35b, flux, wan video…" value=${q}
        onInput=${e => setQ(e.currentTarget.value)} aria-label="Search Hugging Face" /></div>
      <div class="seg"><button type="button" aria-pressed=${String(kind === "gguf")} onClick=${() => setKind("gguf")}>Chat (GGUF)</button>
        <button type="button" aria-pressed=${String(kind === "all")} onClick=${() => setKind("all")}>Everything</button></div>
      <button class="btn primary" disabled=${busy || !q.trim()}>${busy ? "Searching…" : "Search"}</button>
    </form>
    ${err && html`<p class="pnote bad-t">${err}</p>`}
    ${repo ? html`<div class="repo">
        <div class="repo-h"><button class="btn sm ghost" onClick=${() => setRepo(null)}><${I} n="arrow-left" />Results</button>
          <b class="mono">${repo.repo}</b><a class="btn sm ghost" href=${"https://huggingface.co/" + repo.repo} target="_blank" rel="noopener noreferrer">
            <${I} n="external-link" />Model card</a></div>
        ${repo.groups.length ? html`<${DataList} key=${repo.repo} id="repo" label="Files in this repository" items=${repo.groups} sort="name"
          rowKey=${g => g.key} rowName=${g => g.key} choice=${[pick, setPick]} cols=${[
            { id: "name", label: "File", main: true, get: g => g.key,
              cell: g => html`<${Name} b=${g.key} mono data small=${[g.parts > 1 ? `${g.parts} parts` : null, ROLE[g.role]].filter(Boolean).join(" · ")} />` },
            { id: "fit", label: "Memory", get: g => ["fits", "tight", "too big"].indexOf(g.fit) + 1 || null, text: g => FITS[g.fit], cell: g => FITS[g.fit]
              ? html`<span class=${"fit " + g.fit.replace(" ", "-")} title="Rough estimate: weights + context + buffers against this machine's GPU memory">
              ${FITS[g.fit]}</span>` : "–" },
            { id: "size", label: "Size", num: true, get: g => g.size, cell: g => GB(g.size) }]}
          filters=${[{ id: "fit", label: "Memory", get: g => g.fit === "unknown" ? null : g.fit, options: [["fits", "fits"], ["tight", "tight fit"],
            ["too big", "too big"]] }]} />` : html`<div class="quiet mx">No model files in this repository.</div>`}
        ${chosen.length > 0 && html`<div class="dlbar">
          <label class="field"><span>Install for</span><select class="sel" value=${target} onChange=${e => setTarget(e.currentTarget.value)}>
            <option value="chat" disabled=${!chosen.every(g => g.gguf)}>Chat server${!inv.helper ? " (needs setup)" : ""}</option>
            ${inv.comfy_folders.map(f => html`<option value=${"comfy:" + f}>ComfyUI · ${f}</option>`)}</select></label>
          ${target === "chat" && hasMain && html`<label class="field"><span>Chat model name</span>
            <input class="inp mono" value=${asId} onInput=${e => setAsId(e.currentTarget.value.toLowerCase())}
            placeholder="leave empty to only download" /></label>
            <label class="field sm-f"><span>Context</span><select class="sel" value=${ctx} onChange=${e => setCtx(e.currentTarget.value)}>
              ${[16384, 32768, 65536, 131072, 262144].map(n => html`<option value=${n}>${n / 1024}K</option>`)}</select></label>`}
          <span class="grow"></span>
          <span class="tot"><b class="num">${GB(total)}</b><small>${GB(inv.disk.free)} free</small></span>
          <button class="btn primary" disabled=${ui.busy.has("download") || (target === "chat" && !inv.helper) || total + 20e9 > inv.disk.free}
            onClick=${start}><${I} n="download" />Download</button>
        </div>`}
      </div>`
    : res && (res.length ? html`<${DataList} id="found" label="Search results" items=${res} sort="-downloads" rowKey=${m => m.id} rowName=${m => m.id} cols=${[
            { id: "name", label: "Model", main: true, get: m => m.id, text: m => `${m.id} ${m.tags.join(" ")}`,
              cell: m => html`<button type="button" class="rowlink" onClick=${() => openRepo(m.id)}>
              <${Name} b=${m.id} mono data small=${html`<span translate="no">${m.tags.join(" · ")}</span>`}>
              ${m.gated && html` <span class="tag warn" title="Needs a Hugging Face login and accepted terms">gated</span>`}<//></button>` },
            { id: "downloads", label: "Downloads", num: true, get: m => m.downloads, cell: m => fmtN(m.downloads) },
            { id: "updated", label: "Updated", num: true, get: m => m.updated, cell: m => m.updated || "–" }]}
          filters=${[{ id: "gated", label: "Access", get: m => m.gated ? "gated" : "open",
            options: [["open", "Free to download"], ["gated", "Needs a login"]] }]}
          acts=${m => [{ label: "Files", text: true, run: () => openRepo(m.id) }, { label: "Model card", icon: "external-link", href: "https://huggingface.co/"
            + m.id }]} />`
      : html`<div class="quiet mx">Nothing found.</div>`)}
    ${!res && !repo
      && html`<p class="pnote">Downloads run on the server, resume after a dropped connection, and are checked against Hugging Face's checksums before they are installed. Chat models can be added to the model list in the same step.</p>`}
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
    <${Panel} id="m-tasks" span=${12} title="Downloads" icon="hourglass">
      <${TaskList} tasks=${S.tasks} ui=${ui} kinds=${["download"]} /><//>
    <${TidyPanel} />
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
    <div class="padded"><p class="pnote nopad">You are signed in as <b>${S.me?.who}</b> with the <b>
      ${S.me?.role}</b> role: ${ROLE_TEXT[S.me?.role] || ""}.</p></div><//>`;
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
    <${Rows}>
      <div><div class="nm"><b>This machine and your Tailscale account</b><small>admin · ${ROLE_TEXT.admin}</small></div></div>
      ${users.map(([login, r]) => html`<div key=${login}>
        <div class="nm"><b class="mono">${login}</b><small>${r} · ${ROLE_TEXT[r] || "unknown role"}</small></div></div>`)}
      <div><small class="muted">To add a person, share this machine with them in Tailscale, then add <code>"their@login" = "viewer"</code> under <code>[access] users</code> in the config file and restart Hikma.</small></div>
    <//>
    <div class="side-sub pad">API tokens</div>
    <${DataList} id="tokens" label="API tokens" items=${A.tokens} sort="name" rowKey=${t => t.id} rowName=${t => t.name}
      empty="No tokens yet. Make one for Home Assistant, Prometheus or a script." cols=${[
        { id: "name", label: "Name", main: true, get: t => t.name, cell: t => html`<${Name} b=${t.name} data />` },
        { id: "role", label: "Role", get: t => t.role, cell: t => html`<span class="tag" title=${ROLE_TEXT[t.role]}>${t.role}</span>` },
        { id: "made", label: "Made", num: true, hide: true, get: t => t.created, cell: t => html`<${When} t=${t.created} />` },
        { id: "used", label: "Last used", num: true, get: t => t.last_used, cell: t => t.last_used
          ? html`<${When} t=${t.last_used} />` : html`<span class="muted">never</span>` }]}
      acts=${t => [{ label: "Revoke", icon: "trash-2", danger: true, disabled: ui.busy.has("tok:" + t.id), run: () => revoke(t) }]} />
    ${made ? html`<div class="padded"><div class="tokenbox"><b>Copy the token for "${made.name}" now: it won't be shown again.</b>
        <div class="copyline"><code>${made.token}</code><button class="btn sm" onClick=${() => {
          navigator.clipboard?.writeText(made.token); ui.toast("Token copied");
        }}><${I} n="copy" />Copy</button></div>
        <small class="muted">Use it as <code>Authorization: Bearer …</code></small>
        <button class="btn sm ghost" onClick=${() => setMade(null)}>Done</button></div></div>`
      : html`<form class="padded tokenform" onSubmit=${e => { e.preventDefault(); create(); }}>
        <label class="field"><span>Name</span><input class="inp" value=${name} onInput=${e => setName(e.currentTarget.value)} placeholder="e.g. home assistant"
          maxlength="60" /></label>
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
      text: `Everything stops for about a minute${S.models && liveModel(S)
        ? `, and ${mname(liveModel(S))} has to load again` : ""}. Services come back on their own, and so does this dashboard.`, res }))))
        return setTyped(null);
    setTyped(null); await ui.act("reboot", "reboot", { confirm: "restart" });
  };
  const clean = (kind, label, text) => ui.act("clean:" + kind, "cleanup", { kind }, { title: label + "?", text, yes: "Clean up" }).then(reload);
  const row = (k, v) => html`<div class="kv"><span>${k}</span><code>${v || "–"}</code></div>`;
  return html`<div class="grid page">
    <div class="pagehead" data-span="12"><h1>System</h1><p class="muted">Updates, restarts and housekeeping, from anywhere on your tailnet.</p></div>
    <${HelperNote} ok=${sys.helper} />
    <div class="duo"><div class="col">
      <${Panel} id="s-updates" span=${6} title="System updates" icon="refresh-cw"
          acts=${html`<button class="btn sm" disabled=${!sys.helper || !!upd || ui.busy.has("upd-check")}
            onClick=${() => ui.act("upd-check", "updates-check", {}).then(reload)}>Check now</button>`}>
        <div class="padded">
          ${sys.updates?.reboot && html`<div class="alert warn inl"><${I} n="triangle-alert" />
            <span>A restart is needed to finish earlier updates.</span></div>`}
          ${upd ? html`<div class="task"><div class="t1"><${I} n="loader-circle" /><b>${upd.title}</b></div>
            <small class="mono muted">${upd.detail}</small></div>`
          : up.checked ? html`<p class="pnote nopad">
            ${up.items.length ? `${up.items.length} update${up.items.length > 1 ? "s"
            : ""} available` : "Everything is up to date"} · checked ${ago(up.checked)}</p>
            ${up.items.length > 0 && html`<${DataList} id="updates" label="System updates" items=${up.items} size=${25} sort="name" rowKey=${x => x.name}
              rowName=${x => x.name} cls="flush" cols=${[
                { id: "name", label: "Package", main: true, get: x => x.name, cell: x => html`<${Name} b=${x.name} mono data />` },
                { id: "old", label: "Now", get: x => x.old, cell: x => html`<span class="mono sm muted" translate="no">${x.old}</span>` },
                { id: "new", label: "New", get: x => x.new, cell: x => html`<span class="mono sm" translate="no">${x.new}</span>` }]} />
              <div class="jc-acts"><button class="btn primary" disabled=${ui.busy.has("upd")} onClick=${() => ui.act("upd", "updates-install", {},
                { title: `Install ${up.items.length} update${up.items.length > 1 ? "s" : ""}?`,
                  text: "Packages are upgraded, never removed. Services keep running; some updates take effect after a restart.",
                  yes: "Install" }).then(reload)}>Install updates</button></div>`}`
          : html`<p class="pnote nopad">${sys.helper ? "Not checked yet." : "Needs the one-time setup."}</p>`}
          ${(sys.tasks || []).filter(t => t.kind === "updates" && t.status !== "running").slice(0,
            1).map(t => html`<small class=${"mono " + (t.status === "failed" ? "bad-t" : "muted")}>Last: ${t.title} · ${t.detail} · ${ago(t.ended)}</small>`)}
        </div><//>
      <${Panel} id="s-power" span=${6} title="Restart" icon="power">
        <div class="padded">
          <p class="pnote nopad">Restart the whole computer. ${job ? "A ComfyUI job is running, so restart is blocked until it finishes." : dl
            ? "A download or update is running, so restart is blocked." : "Nothing is running that a restart would cut off."}</p>
          <div class="jc-acts"><button class="btn danger" disabled=${!sys.helper || job || dl || ui.busy.has("reboot")} onClick=${reboot}>
            <${I} n="power" />Restart computer…</button></div>
        </div><//>
    </div><div class="col">
      <${Panel} id="s-ver" span=${6} title="Software" icon="cpu">
        <${VersionRow} />${row("Operating system", sys.os)}${row("Kernel", sys.kernel)}${row("llama.cpp", sys.llama)}${row("ComfyUI", sys.comfyui)}
          ${row("Open WebUI image", sys.openwebui)}${row("Docker", sys.docker)}
        ${row("Root helper", sys.helper ? "installed" : "not installed")}<//>
      <${Panel} id="s-clean" span=${6} title="Free up space" icon="eraser">
        <${Rows}>
          ${[["docker", "Unused Docker images", "Old container images and build cache", "Removes images no container uses. Open WebUI and ntfy keep theirs."],
             ["journal", "System logs", sys.cleanup?.journal ? `${sys.cleanup.journal} now; trims to 1 GB` : "Trims to 1 GB", "Older log entries are deleted.",
               true],
             ["comfy-temp", "ComfyUI temp files", sys.cleanup?.["comfy-temp"] ? GB(sys.cleanup["comfy-temp"]) : "empty",
               "Preview images from past jobs are deleted. Saved outputs stay."],
             ["staging", "Partial downloads", sys.cleanup?.staging ? GB(sys.cleanup.staging) : "empty",
               "Unfinished downloads are deleted and would start from zero."]].map(([k, t, d, txt, root]) => html`<div key=${k}>
            <div class="nm"><b>${t}</b><small>${d}</small></div>
            <div class="end"><button class="btn sm" disabled=${ui.busy.has("clean:" + k) || (root && !sys.helper)}
              onClick=${() => clean(k, "Clean up " + t.toLowerCase(), txt)}>Clean</button></div></div>`)}
        <//><//>
    </div></div>
    <div class="duo"><div class="col"><${SessionsPanel} /><${AccessPanel} S=${S} ui=${ui} /><${ChatKeysPanel} S=${S} ui=${ui} /></div>
      <div class="col"><${AlertRulesPanel} ui=${ui} /><${SetupPanel} /></div></div>
    <${Services} S=${S} ui=${ui} span=${12} />
    ${typed && html`<${TypeConfirm} c=${typed} onDone=${typed.res} />`}
  </div>`;
}
