/* Hikma dashboard · pages/studio.js */
import { html, useState, useEffect, useRef } from "../preact.js";
import { Modal, NumberInput, Panel, Seg, Stat, bar, useJSON } from "../components.js";
import { DataList, ListBar, ListState, Name, Pager, When, serverPages, useView } from "../list.js";
import { active } from "../listcore.js";
import { Compare } from "./compare.js";
import { KeyUsagePanel } from "./keys.js";
import { Model3D } from "../viewer3d.js";
import { usualText } from "./now.js";
import { ago, api, cap, clock, dur, GB, go, I, KIND_ICON, Kind, liveModel, loc, lsGet, lsSet, mname, modeConfirm, riskText, now, takeGoto } from "../lib.js";

/* ---------------- studio pages: chat, create, gallery, stats ---------------- */
/* message text: paragraphs and ``` code blocks, no HTML injection */
export function Rich({ text }) {
  const parts = String(text || "").split(/```/);
  return html`${parts.map((p, i) => i % 2
    ? html`<pre class="codeblk" key=${i} tabindex="0"><code>${p.replace(/^[\w+-]*\n/, "")}</code></pre>`
    : html`<div class="prose" translate="no" dir="auto" key=${i}>${p}</div>`)}`;
}

/* Saved conversations live in this browser only. A picture is kept in full while the page is open (FULL), and as
   a small preview afterwards, so the saved chats stay small. */
const FULL = new Map(), GONE = new Set();  // GONE: chats deleted here, so another tab's copy does not bring them back
const CHATS_MAX = 30, MSGS_MAX = 60;
const newChat = () => ({ id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), t: Date.now() / 1000, msgs: [] });
function loadChats() {
  const d = lsGet("hikma.chats", null);
  if (d && Array.isArray(d.list) && d.list.length) return d;
  const first = { ...newChat(), msgs: lsGet("hikma.chat", []) };  // the single chat of earlier versions
  return { cur: first.id, list: [first] };
}
const chatTitle = (c) => (c.msgs.find(m => m.role === "user")?.content || "").trim().slice(0, 60);

/* a picture made small enough to send: at most `side` pixels on its longer side, as JPEG */
function shrink(file, side, quality) {
  return new Promise((res, rej) => {
    const img = new Image(), url = URL.createObjectURL(file);
    img.onload = () => {
      const k = Math.min(1, side / Math.max(img.width, img.height)), c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(img.width * k)); c.height = Math.max(1, Math.round(img.height * k));
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(url); res(c.toDataURL("image/jpeg", quality));
    };
    img.onerror = () => { URL.revokeObjectURL(url); rej(new Error("That file is not a picture this browser can read.")); };
    img.src = url;
  });
}

const TEMPS = [[0.2, "Precise"], [0.7, "Balanced"], [1.1, "Creative"]];
export function ChatPage({ S, ui }) {
  const ms = S.models || [];
  const loaded = ms.filter(m => ["loaded", "sleeping"].includes(m.status));
  const [cfg, setCfgRaw] = useState(() => lsGet("hikma.chatcfg", { model: null, thinking: false, temperature: 0.7, max_tokens: 2048, system: "" }));
  const setCfg = (p) => setCfgRaw(c => { const n = { ...c, ...p }; lsSet("hikma.chatcfg", n); return n; });
  const [chats, setChatsRaw] = useState(loadChats);
  const setChats = (f) => setChatsRaw(c => {
    const n = f(c);
    const others = (lsGet("hikma.chats", null)?.list || []).filter(x => !n.list.some(y => y.id === x.id) && !GONE.has(x.id));  // chats another tab saved meanwhile
    n.list = [...n.list, ...others].filter(x => x.msgs.length || x.id === n.cur).sort((a, b) => b.t - a.t).slice(0, CHATS_MAX);
    const store = () => lsSet("hikma.chats", { cur: n.cur, list: n.list.map(x => ({ ...x, msgs: x.msgs.slice(-MSGS_MAX) })) });
    let ok = store();
    while (!ok && n.list.length > 1) {  // the browser's store is full: the oldest chats make room, never the open one
      const old = [...n.list].reverse().find(x => x.id !== n.cur);
      n.list = n.list.filter(x => x !== old);
      ok = store();
    }
    if (!ok) setTimeout(() => ui.toast("This browser has no room left to save chats.", true), 0);
    return n;
  });
  const chat = chats.list.find(c => c.id === chats.cur) || chats.list[0];
  const msgs = chat.msgs;
  const setMsgs = (f) => setChats(c => ({ ...c, list: c.list.map(x => x.id === chat.id ? { ...x, t: Date.now() / 1000, msgs: typeof f === "function" ? f(x.msgs) : f } : x) }));
  const [input, setInput] = useState(""), [busy, setBusy] = useState(false), [live, setLive] = useState(null), [showSys, setShowSys] = useState(!!cfg.system);
  const [pic, setPic] = useState(null), [showList, setShowList] = useState(false), [other, setOther] = useState(null);
  const ctrl = useRef(null), endRef = useRef(null), fileRef = useRef(null);
  const model = (cfg.model && ms.find(m => m.id === cfg.model)) ? cfg.model : (loaded[0]?.id || ms[0]?.id);
  const mObj = ms.find(m => m.id === model);
  const ready = mObj && ["loaded", "sleeping"].includes(mObj.status);
  const [T, reloadT, terr] = useJSON("speedtests", [], 0);
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [msgs.length, live?.text?.length, chat.id]);
  useEffect(() => { if (!mObj?.vision) setPic(null); }, [model]);  // a picture chosen for a model that can see does not follow to one that cannot

  const attach = async (file) => {
    if (!file) return;
    try { const id = Date.now().toString(36); FULL.set(id, await shrink(file, 1536, 0.85)); setPic({ id, thumb: await shrink(file, 220, 0.7) }); }
    catch (e) { ui.toast(e.message, true); }
  };
  /* what the chat server gets: text, and a picture only while it is still held in full */
  const wire = (history, to) => {
    const sees = ms.find(m => m.id === to)?.vision;  // a model that cannot see gets the words only
    return [...(cfg.system.trim() ? [{ role: "system", content: cfg.system }] : []), ...history.map(m => ({ role: m.role,
      content: sees && m.role === "user" && m.imgId && FULL.has(m.imgId) ? [{ type: "text", text: m.content }, { type: "image_url", image_url: { url: FULL.get(m.imgId) } }] : m.content }))];
  };

  /* ask one model and show the answer as it arrives; returns the finished answer, or throws */
  const ask = async (withModel, history) => {
    const t0 = performance.now(); let out = "", think = "", n = 0, first = null, timings = null;
    setLive({ text: "", think: "", n: 0, tps: null, model: withModel });
    ctrl.current = new AbortController();
    try {
      const r = await fetch("/api/chat-stream", { method: "POST", signal: ctrl.current.signal, headers: { "Content-Type": "application/json", "X-Hikma": "1" },
        body: JSON.stringify({ model: withModel, thinking: cfg.thinking, temperature: cfg.temperature, max_tokens: cfg.max_tokens, messages: wire(history, withModel) }) });
      if (!r.ok || !(r.headers.get("content-type") || "").includes("event-stream")) { const d = await r.json().catch(() => ({})); throw new Error(d.error || "HTTP " + r.status); }
      const rd = r.body.getReader(), dec = new TextDecoder(); let buf = "";
      for (;;) {
        const { value, done } = await rd.read(); if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n")) >= 0) {
          const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
          if (!line.startsWith("data:")) continue;
          const data = line.slice(5).trim(); if (data === "[DONE]") continue;
          try {
            const j = JSON.parse(data), d = j.choices?.[0]?.delta || {};
            if (d.content) { out += d.content; n++; first ??= performance.now(); }
            if (d.reasoning_content) { think += d.reasoning_content; n++; first ??= performance.now(); }
            if (j.timings) timings = j.timings;
          } catch (e) {}
        }
        const secs = first ? (performance.now() - first) / 1000 : 0;
        setLive({ text: out, think, n, tps: secs > 0.5 ? n / secs : null, model: withModel });
      }
      return { content: out, think, model: withModel, stats: { tps: timings?.predicted_per_second, ptps: timings?.prompt_per_second,
        tokens: timings?.predicted_n ?? n, wait: first ? (first - t0) / 1000 : null } };
    } catch (e) {
      if (e.name === "AbortError") return { content: out + (out ? "\n\n" : "") + "[stopped]", think, model: withModel };
      throw e;
    } finally { setLive(null); }
  };

  const send = async () => {
    const text = input.trim(); if ((!text && !pic) || busy || !ready) return;
    const history = [...msgs, { role: "user", content: text, ...(pic ? { imgId: pic.id, img: pic.thumb } : {}) }];
    setMsgs(history); setInput(""); setPic(null); setBusy(true);
    try { const a = await ask(model, history); setMsgs([...history, { role: "assistant", ...a }]); }
    catch (e) { ui.toast(e.message, true); setMsgs(msgs); setInput(text); }
    setBusy(false);
  };

  /* the same question to another model: the server holds one model at a time, so that one is loaded first */
  const askOther = async (i, id) => {
    setOther(null);
    const m2 = ms.find(m => m.id === id); if (!m2 || busy) return;
    setBusy(true);
    try {
      if (!["loaded", "sleeping"].includes(m2.status)) {
        setLive({ text: "", think: "", n: 0, tps: null, model: id, loading: true });
        const r = await api("model", { model: id, action: "load" });
        if (r && r.ok === false) throw new Error(r.error || "The model could not be loaded.");
        let ok = false;
        for (let k = 0; k < 90 && !ok; k++) {
          await new Promise(res => setTimeout(res, 2000));
          const st = await api("status");
          ok = (st.models || []).some(m => m.id === id && m.status === "loaded");
        }
        if (!ok) throw new Error("The model did not finish loading.");
      }
      const a = await ask(id, msgs.slice(0, i));
      setMsgs(cur => cur.map((m, k) => k === i ? { ...m, alts: [...(m.alts || []), a] } : m));
    } catch (e) { setLive(null); ui.toast(e.message, true); }
    setBusy(false);
  };

  const speed = () => ui.act("speedtest", "speedtest", { model }).then(reloadT);
  const nameOf = (id) => mname(ms.find(x => x.id === id) || { id });
  const answer = (a, key) => html`<div class="ans" key=${key}>
    ${a.think && html`<details class="think"><summary>Thinking (${a.think.length.toLocaleString(loc())} characters)</summary><div class="prose" translate="no" dir="auto">${a.think}</div></details>`}
    <${Rich} text=${a.content} />
    <div class="mstats"><span translate="no">${nameOf(a.model)}</span>${a.stats ? html` · ${[a.stats.tokens && `${a.stats.tokens} tokens`,
      a.stats.tps && `${a.stats.tps.toFixed(1)} tok/s`, a.stats.wait != null && `first word after ${a.stats.wait.toFixed(1)} s`].filter(Boolean).join(" · ")}` : ""}
      <button class="btn sm icon ghost" title="Copy" aria-label="Copy answer" onClick=${() => { navigator.clipboard?.writeText(a.content); ui.toast("Copied"); }}><${I} n="copy" /></button></div>
  </div>`;
  const bubble = (m, i) => m.role === "assistant" ? html`<div class=${"msg assistant" + (m.alts?.length ? " wide" : "")} key=${i}>
      <div class=${m.alts?.length ? "alts" : ""}>${answer(m, "a")}${(m.alts || []).map((a, k) => answer(a, k))}</div>
      ${!busy && ms.length > 1 && html`<div class="askother">${other === i
        ? html`<select class="sel" aria-label="Ask another model" onChange=${e => e.currentTarget.value && askOther(i, e.currentTarget.value)}>
            <option value="">Choose a model…</option>
            ${ms.filter(x => x.id !== m.model && !(m.alts || []).some(a => a.model === x.id)).map(x => html`<option value=${x.id} translate="no">${mname(x)}</option>`)}</select>
          <small class="muted">It is loaded in place of the model that is loaded now, which takes up to a minute.</small>`
        : html`<button class="btn sm ghost" onClick=${() => setOther(i)}><${I} n="columns-2" />Ask another model</button>`}</div>`}
    </div>`
    : html`<div class="msg user" key=${i}>${m.img && html`<img class="chatpic" src=${m.img} alt="Attached picture" />`}<${Rich} text=${m.content} /></div>`;
  const open = (id) => { if (!busy) { setChats(c => ({ ...c, cur: id })); setShowList(false); } };
  const fresh = () => setChats(c => { const n = newChat(); return { cur: n.id, list: [n, ...c.list] }; });
  const drop = (id) => setChats(c => { GONE.add(id); const list = c.list.filter(x => x.id !== id); const keep = list.length ? list : [newChat()]; return { cur: c.cur === id ? keep[0].id : c.cur, list: keep }; });
  const saved = chats.list.filter(c => c.msgs.length);
  return html`<div class="grid page chatpage">
    <div class="pagehead"><h1>Chat</h1><p class="muted">Talk to the loaded model straight from the dashboard, and measure its speed.</p></div>
    <section class="panel chatbox" data-span="12">
      <div class=${"chatbar" + (showSys ? " open" : "")}>
        <label class="field"><span>Model</span><select class="sel" value=${model} onChange=${e => setCfg({ model: e.currentTarget.value })}>
          ${ms.map(m => html`<option value=${m.id}>${mname(m)}${["loaded", "sleeping"].includes(m.status) ? "" : " (not loaded)"}</option>`)}</select></label>
        ${mObj && !ready && html`<button class="btn sm primary end-f" disabled=${ui.busy.has("model:" + model)} onClick=${() => ui.act("model:" + model, "model", { model, action: "load" },
          loaded[0] ? { title: `Load ${mname(mObj)}?`, text: `This unloads ${mname(loaded[0])}. Loading takes up to a minute.`, yes: "Load" } : null)}>Load it</button>`}
        <label class="chk end-f adv"><input type="checkbox" checked=${cfg.thinking} onChange=${() => setCfg({ thinking: !cfg.thinking })} />Think first</label>
        <div class="field adv"><span title="How freely the model words its answer (its temperature)">Creativity</span>
          <${Seg} value=${cfg.temperature} options=${TEMPS.some(x => x[0] === cfg.temperature) ? TEMPS : [...TEMPS, [cfg.temperature, String(cfg.temperature)]]} onChange=${x => setCfg({ temperature: x })} label="Creativity" /></div>
        <label class="field sm-f adv"><span>Max length</span><select class="sel" value=${cfg.max_tokens} onChange=${e => setCfg({ max_tokens: +e.currentTarget.value })}>
          ${[512, 1024, 2048, 4096, 8192, 16384].map(n => html`<option value=${n}>${n} tokens</option>`)}</select></label>
        <span class="grow"></span>
        <button class="btn sm ghost end-f" onClick=${() => setShowSys(!showSys)}><${I} n="sliders-horizontal" />Settings</button>
        <button class="btn sm ghost end-f" aria-expanded=${String(showList)} disabled=${!saved.length} onClick=${() => setShowList(!showList)}><${I} n="history" />${`Saved chats (${saved.length})`}</button>
        <button class="btn sm ghost end-f" disabled=${busy || !msgs.length} onClick=${fresh}><${I} n="plus" />New chat</button>
      </div>
      ${showSys && html`<div class="sysbox"><textarea class="inp ta" rows="3" placeholder="Instructions the model follows for this chat (a system prompt), e.g. Answer briefly, in English."
        value=${cfg.system} onInput=${e => setCfg({ system: e.currentTarget.value })}></textarea></div>`}
      ${showList && html`<div class="chatlist">${saved.map(c => html`<div key=${c.id} class=${c.id === chat.id ? "on" : ""}>
        <button class="pick" disabled=${busy} onClick=${() => open(c.id)}>${chatTitle(c) ? html`<b translate="no" dir="auto">${chatTitle(c)}</b>` : html`<b>Picture</b>`}<small>${ago(c.t)} · ${`${c.msgs.length} messages`}</small></button>
        <button class="btn sm icon ghost danger" title="Delete this chat" aria-label="Delete this chat" disabled=${busy} onClick=${() => drop(c.id)}><${I} n="trash-2" /></button></div>`)}</div>`}
      <div class="convo" aria-live="polite">
        ${!S.models ? html`<div class="quiet">The chat server is stopped.
            <button class="btn sm" onClick=${() => ui.act("mode", "mode", { mode: "chat" }, modeConfirm(S, "chat") || { title: "Switch to Chat mode?",
              text: `This starts the chat server and loads ${S.settings?.default_model || "the default model"}, which takes up to a minute and a lot of memory.`, yes: "Switch" })}>Switch to Chat mode</button></div>`
          : !msgs.length && !live ? html`<div class="hello"><${I} n="message-square" s=${28} /><b>Ask ${mObj ? mname(mObj) : "the model"} anything</b>
            <small>Chats are saved in this browser only. Enter sends, Shift+Enter adds a line.</small></div>` : null}
        ${msgs.map(bubble)}
        ${live && html`<div class="msg assistant live">
          ${live.loading ? html`<div class="mstats">${`Loading ${nameOf(live.model)}…`}</div>` : html`
          ${live.think && html`<details class="think" open=${!live.text}><summary>Thinking…</summary><div class="prose" translate="no" dir="auto">${live.think}</div></details>`}
          ${live.text ? html`<${Rich} text=${live.text} />` : !live.think && html`<div class="typing"><i></i><i></i><i></i></div>`}
          <div class="mstats">${live.n} tokens${live.tps ? ` · ${live.tps.toFixed(1)} tok/s` : ""}</div>`}</div>`}
        <div ref=${endRef}></div>
      </div>
      <form class="composer" onSubmit=${e => { e.preventDefault(); send(); }}
        onDragOver=${e => { if (mObj?.vision) e.preventDefault(); }} onDrop=${e => { if (mObj?.vision && e.dataTransfer?.files?.[0]) { e.preventDefault(); attach(e.dataTransfer.files[0]); } }}>
        ${pic && html`<span class="picchip"><img src=${pic.thumb} alt="Picture to send" /><button type="button" class="btn sm icon ghost" title="Remove the picture" aria-label="Remove the picture" onClick=${() => setPic(null)}><${I} n="x" /></button></span>`}
        ${mObj?.vision && html`<button type="button" class="btn icon ghost" title="Add a picture" aria-label="Add a picture" disabled=${!ready || busy} onClick=${() => fileRef.current?.click()}><${I} n="image" /></button>
          <input ref=${fileRef} type="file" accept="image/*" hidden onChange=${e => { attach(e.currentTarget.files[0]); e.currentTarget.value = ""; }} />`}
        <textarea class="inp ta" rows="2" placeholder=${ready ? "Write a message…" : "Load a model to start"} disabled=${!ready} value=${input}
          onInput=${e => setInput(e.currentTarget.value)} onKeyDown=${e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } }}
          onPaste=${e => { const f = [...(e.clipboardData?.files || [])].find(x => x.type.startsWith("image/")); if (f && mObj?.vision) { e.preventDefault(); attach(f); } }} aria-label="Message"></textarea>
        ${busy ? html`<button type="button" class="btn danger" onClick=${() => ctrl.current?.abort()}><${I} n="square" />Stop</button>`
          : html`<button class="btn primary" disabled=${!ready || (!input.trim() && !pic)}><${I} n="arrow-right" />Send</button>`}
      </form>
    </section>
    <${Panel} id="c-speed" span=${12} title="Speed tests" icon="gauge" acts=${html`<button class="btn sm" disabled=${!ready || busy || ui.busy.has("speedtest")} onClick=${speed}>
        <${I} n="zap" />${ui.busy.has("speedtest") ? "Testing…" : `Test ${mObj ? mname(mObj) : ""}`}</button>`}>
      <p class="pnote">The same 300-token answer each time, so results compare across models and days. Run it while nothing else uses the GPU.</p>
      <${DataList} id="speed" label="Speed tests" items=${T} error=${terr} retry=${reloadT} sort="-when" size=${25} rowKey=${t => t.t} rowName=${t => t.name} empty="No speed tests yet." cols=${[
          { id: "name", label: "Model", main: true, get: t => t.name, cell: t => html`<${Name} b=${t.name} data small=${t.busy ? "while a video job ran" : null} />` },
          { id: "writing", label: "Writing", num: true, get: t => t.gen_tps, cell: t => html`${bar(Math.min(100, t.gen_tps))}${t.gen_tps} tok/s` },
          { id: "reading", label: "Reading", num: true, get: t => t.prompt_tps, cell: t => `${t.prompt_tps} tok/s` },
          { id: "draft", label: "Draft hits", num: true, hide: true, get: t => t.draft, cell: t => t.draft != null ? t.draft + "%" : "–" },
          { id: "when", label: "When", num: true, get: t => t.t, cell: t => html`<${When} t=${t.t} />` }]}
        filters=${[{ id: "model", label: "Model", get: t => t.name }]} />
    <//>
  </div>`;
}

/* ---- create ---- */
export function ImageField({ f, value, onChange, ui, up }) {
  const [prev, setPrev] = useState(null), [busy, setBusy] = useState(false);
  const pick = async (file) => {
    if (!file) return;
    if (!/^image\/(png|jpe?g|webp)$/.test(file.type)) return ui.toast("Use a PNG, JPEG or WebP image", true);
    if (file.size > 25 * 2 ** 20) return ui.toast("Images up to 25 MB", true);
    setBusy(true); setPrev(URL.createObjectURL(file));
    const data = await new Promise(res => { const r = new FileReader(); r.onload = () => res(String(r.result).split(",")[1]); r.readAsDataURL(file); });
    const d = await api("comfy-upload", { name: file.name, data });
    setBusy(false);
    d.ok ? onChange(d.message) : ui.toast(d.error, true);
  };
  return html`<div class="field"><span>${f.label}</span>
    <label class=${"drop" + (up ? "" : " off")} onDragOver=${e => e.preventDefault()} onDrop=${e => { e.preventDefault(); pick(e.dataTransfer.files[0]); }}>
      ${prev ? html`<img src=${prev} alt="" />` : html`<${I} n="image" s=${22} />`}
      <span>${busy ? "Uploading…" : value && value !== f.value ? value : prev ? "" : `Drop an image or tap to choose${f.value ? ` (now: ${f.value})` : ""}`}</span>
      <input type="file" accept="image/png,image/jpeg,image/webp" class="hidden-file" disabled=${!up} onChange=${e => pick(e.currentTarget.files[0])} /></label></div>`;
}

/* numbers of a workflow that have a natural range: offered as buttons or a slider, not a box to type in */
const KNOWN = { "Batch size": { min: 1, max: 16, step: 1, look: "stepper" }, "Steps": { min: 1, max: 150, step: 1, look: "stepper" }, "Denoise": { min: 0, max: 1, step: 0.05, look: "slider" } };
const SHAPES = [["Wide", 16, 9], ["Tall", 9, 16], ["Square", 1, 1], ["Photo", 3, 2], ["Portrait", 2, 3]];
export function CreatePage({ S, ui }) {
  const [Tp, reload] = useJSON("templates", [], 0);
  const [sel, setSel] = useState(() => takeGoto()?.template || lsGet("hikma.tpl", null));
  const [v, setV] = useState({}), [more, setMore] = useState(false), [count, setCount] = useState(1), [fixed, setFixed] = useState({});
  const up = S.comfy?.up;
  const t = Tp?.find(x => x.id === sel) || Tp?.[0];
  const [H, reloadH] = useJSON("held", [], 30000);
  const [later, setLater] = useState(false), [at, setAt] = useState("");
  const [fit] = useJSON(t ? "create-fit?template=" + t.id : null, [t?.id, S.comfy?.job_id, liveModel(S)?.id], 20000);
  const tight = fit && fit.known && !fit.fits;
  useEffect(() => { if (t) { lsSet("hikma.tpl", t.id); setV({}); setFixed({}); } }, [t?.id]);
  if (!Tp) return html`<div class="pagemsg">Loading…</div>`;
  const f = t?.fields;
  const val = (k, d) => v[k] ?? d;
  const main = f?.texts.find(x => !x.negative), neg = f?.texts.filter(x => x.negative) || [], other = f?.texts.filter(x => x !== main && !x.negative) || [];
  const calm = S.power_risk?.safe != null ? String(S.power_risk.safe).padStart(2, "0") + ":00" : "";
  const submit = (holdUntil) => {
    const texts = {}, numbers = {}, images = {}, seeds = {};
    for (const x of f.texts) if (v[x.key] != null) texts[x.key] = v[x.key];
    for (const x of f.numbers) if (v[x.key] != null && v[x.key] !== "") numbers[x.key] = v[x.key];
    for (const x of f.images) if (v[x.key] != null) images[x.key] = v[x.key];
    for (const x of f.seeds) seeds[x.key] = fixed[x.key] != null && fixed[x.key] !== "" ? +fixed[x.key] : "random";
    if (holdUntil) return ui.act("create", "create-later", { template: t.id, texts, numbers, images, seeds, count, at: holdUntil }).then(() => { setLater(false); reloadH(); });
    ui.act("create", "create", { template: t.id, texts, numbers, images, seeds, count, force: !!tight },
      tight ? { title: "Not enough free memory", text: fit.text, yes: "Queue anyway", danger: true } : null);
  };
  const tplAct = (body, confirm) => ui.act("tpl:" + t.id, "template", { id: t.id, ...body }, confirm).then(reload);
  /* a width and a height become shapes of about the size the workflow was saved with; frames with a frame rate become seconds */
  const one = (label) => { const xs = (f?.numbers || []).filter(x => x.label === label); return xs.length === 1 ? xs[0] : null; };
  const W = one("Width"), Hn = one("Height"), Ln = one("Length (frames)"), Fp = one("Frames per second");
  const area = W && Hn ? W.value * Hn.value : 0, grid = (n) => Math.max(64, Math.round(n / 32) * 32);
  const shape = area > 0 && SHAPES.map(([name, a, b]) => { const w = grid(Math.sqrt(area * a / b)); return [name, w, grid(w * b / a)]; });
  const fps = Fp ? +val(Fp.key, Fp.value) || 24 : 0;
  const length = Ln && fps > 0 && [2, 3, 5, 8, 10].map(sec => [sec, Math.round(fps * sec / 8) * 8 + 1]);
  const jobs = S.comfy_jobs?.jobs || [];
  return html`<div class="grid page">
    <div class="pagehead"><h1>Create</h1><p class="muted">Make images and videos from your saved workflows, from any device.</p></div>
    ${!up && html`<div class="alert warn" data-span="12"><${I} n="triangle-alert" /><span>ComfyUI is stopped, so new jobs can't start.</span>
      <button class="btn sm" onClick=${() => ui.act("svc:comfyui", "service", { name: "comfyui", action: "start" })}>Start ComfyUI</button>
      <button class="btn sm" onClick=${ui.videoMode}>Video mode</button></div>`}
    <div class="tplrow" data-span="12" role="tablist" aria-label="Templates">${Tp.map(x => html`<button role="tab" aria-selected=${String(x.id === t?.id)} class="tpl" key=${x.id} onClick=${() => setSel(x.id)}>
      <${Kind} k=${x.kind} /><span><b>${x.name}</b><small>${x.models[0] || ""}</small></span>${x.favorite && html`<${I} n="star" />`}</button>`)}</div>
    ${t && html`<section class="panel" data-span="12">
      <div class="ph"><h2><${I} n=${KIND_ICON[t.kind] || "image"} />${t.name}</h2><div class="acts">
        <button class="btn sm icon ghost" title=${t.favorite ? "Unpin" : "Pin to the front"} aria-label="Favourite" onClick=${() => tplAct({ favorite: !t.favorite })}><${I} n=${t.favorite ? "pin-off" : "pin"} /></button>
        <button class="btn sm icon ghost" title="Rename" aria-label="Rename template" onClick=${async () => { const n = await ui.ask({ title: "Rename this template", input: { label: "Template name", value: t.name, max: 60 }, yes: "Rename" }); if (n) tplAct({ name: n }); }}><${I} n="pencil" /></button>
        <button class="btn sm icon ghost danger" title="Delete template" aria-label="Delete template" onClick=${() => tplAct({ delete: true }, { title: "Delete this template?", text: t.name + ". Your images and videos are not touched.", yes: "Delete", danger: true })}><${I} n="trash-2" /></button></div></div>
      <p class="pnote">${[t.models.join(", "), t.loras.length ? "LoRA: " + t.loras.join(", ") : null, t.source ? "from " + t.source : null].filter(Boolean).join(" · ")}</p>
      ${tight && html`<div class="alert warn memwarn"><${I} n="triangle-alert" /><span>${fit.text}</span>
        ${liveModel(S) && html`<button class="btn sm" onClick=${() => ui.act("mode", "mode", { mode: "video", unload: true }, modeConfirm(S, "video"))}>Unload the chat model</button>`}</div>`}
      ${t.kind === "video" && riskText(S) && html`<p class="pnote warn-t">${riskText(S)} A long job may be cut off.</p>`}
      <div class="createform">
        ${main && html`<label class="field"><span>${main.label}</span><textarea class="inp ta big" rows="5" value=${val(main.key, main.value)} onInput=${e => setV({ ...v, [main.key]: e.currentTarget.value })}></textarea></label>`}
        ${f.images.map(x => html`<${ImageField} key=${x.key} f=${x} ui=${ui} up=${up} value=${v[x.key]} onChange=${n => setV(o => ({ ...o, [x.key]: n }))} />`)}
        ${(shape || length) && html`<div class="frow">
          ${shape && html`<div class="field"><span class="flabel"><${I} n="ruler" />Shape</span><div class="pks" role="group" aria-label="Shape">
            ${shape.map(([name, w, h]) => html`<button type="button" class="pk" key=${name} aria-pressed=${String(+val(W.key, W.value) === w && +val(Hn.key, Hn.value) === h)} title=${`${w} × ${h}`}
              onClick=${() => setV({ ...v, [W.key]: w, [Hn.key]: h })}>${name}</button>`)}<span class="muted sm num" translate="no">${`${val(W.key, W.value)} × ${val(Hn.key, Hn.value)}`}</span></div></div>`}
          ${length && html`<div class="field"><span class="flabel"><${I} n="clock" />Length</span><div class="pks" role="group" aria-label="Length">
            ${length.map(([sec, n]) => html`<button type="button" class="pk" key=${sec} aria-pressed=${String(+val(Ln.key, Ln.value) === n)} title=${`${n} frames`} onClick=${() => setV({ ...v, [Ln.key]: n })}>${`${sec} s`}</button>`)}
            <span class="muted sm num">${`${((+val(Ln.key, Ln.value) - 1) / fps).toFixed(1)} s`}</span></div></div>`}</div>`}
        ${f.numbers.length > 0 && html`<div class="numgrid">${f.numbers.map(x => { const k = KNOWN[x.label]; return html`<label class=${"field" + (k?.look === "slider" ? " wide2" : "")} key=${x.key} title=${x.nodes.join(", ")}><span>${x.label}</span>
          ${k ? html`<${NumberInput} ...${k} label=${x.label} value=${val(x.key, x.value) === "" ? null : +val(x.key, x.value)} onChange=${n => setV({ ...v, [x.key]: n ?? "" })} />`
            : html`<input class="inp" type="number" step=${x.int ? 1 : "any"} value=${val(x.key, x.value)} onInput=${e => setV({ ...v, [x.key]: e.currentTarget.value })} />`}</label>`; })}
          ${f.seeds.map(x => html`<label class="field" key=${x.key} title=${x.label}><span>Seed${f.seeds.length > 1 ? " · " + x.label.slice(0, 18) : ""}</span>
            <input class="inp" type="number" placeholder="random" value=${fixed[x.key] ?? ""} onInput=${e => setFixed({ ...fixed, [x.key]: e.currentTarget.value })} /></label>`)}</div>`}
        ${(neg.length > 0 || other.length > 0) && html`<button class="btn sm ghost morebtn" onClick=${() => setMore(!more)}><${I} n=${more ? "chevron-down" : "chevron-right"} />
          ${[neg.length && "what to avoid", other.length && `${other.length} more text field${other.length > 1 ? "s" : ""}`].filter(Boolean).join(" and ")}</button>`}
        ${more && [...neg, ...other].map(x => html`<label class="field" key=${x.key}><span>${x.negative ? "Avoid · " : ""}${x.label}</span>
          <textarea class="inp ta" rows="3" value=${val(x.key, x.value)} onInput=${e => setV({ ...v, [x.key]: e.currentTarget.value })}></textarea></label>`)}
        <div class="gobar"><label class="field sm-f"><span>Jobs to queue</span><select class="sel" value=${count} onChange=${e => setCount(+e.currentTarget.value)}>${[1, 2, 3, 4, 6, 8].map(n => html`<option value=${n}>${n}</option>`)}</select></label>
          <span class="muted sm">${f.seeds.length ? "Each one gets a new random seed unless you set one." : ""}${t.mem ? html` <span title="The most memory ComfyUI held during past runs of this template">${`Past runs used up to ${Math.round(t.mem.peak / 2 ** 30)} GiB of memory.`}</span>` : ""}${usualText(t.usual) ? ` ${usualText(t.usual)}.` : ""}</span><span class="grow"></span>
          ${Object.keys(v).length > 0 && html`<button class="btn ghost" onClick=${() => setV({})}>Reset</button>`}
          <button class="btn ghost" aria-expanded=${String(later)} onClick=${() => { setLater(!later); if (!at) setAt(calm || "07:00"); }}><${I} n="clock" />Later</button>
          <button class="btn primary" disabled=${!up || ui.busy.has("create")} onClick=${() => submit()}><${I} n="play" />${ui.busy.has("create") ? "Queuing…" : count > 1 ? `Make ${count}` : "Make it"}</button></div>
        ${later && html`<div class="gobar laterbar"><span class="muted sm">${calm ? `The power often goes around this hour. ${calm} is the next calm hour.` : "Hikma keeps the job and queues it when the clock shows this time, also after a restart."}</span><span class="grow"></span>
          <label class="field sm-f"><span>Start at</span><input class="inp" type="time" value=${at} onInput=${e => setAt(e.currentTarget.value)} /></label>
          <button class="btn" disabled=${!/^\d\d:\d\d$/.test(at) || ui.busy.has("create")} onClick=${() => submit(at)}><${I} n="hourglass" />Hold until then</button></div>`}
      </div></section>`}
    ${H && H.length > 0 && html`<${Panel} id="cr-held" span=${12} title="Waiting for their time" icon="hourglass">
      <${DataList} id="held" label="Waiting for their time" items=${H} sort="time" rowKey=${h => h.id} rowName=${h => h.title} cols=${[
          { id: "name", label: "What", main: true, get: h => h.title, cell: h => html`<${Name} b=${h.title} data />` },
          { id: "count", label: "Jobs", num: true, get: h => h.count },
          { id: "time", label: "Starts", num: true, get: h => h.due, cell: h => `at ${clock(h.due)}` }]}
        acts=${h => [{ label: "Cancel", text: true, disabled: ui.busy.has("held:" + h.id), run: () => ui.act("held:" + h.id, "held-cancel", { id: h.id }).then(reloadH) }]} /><//>`}
    ${jobs.length > 0 && html`<${Panel} id="cr-q" span=${12} title="In progress" icon="loader-circle">
      <${DataList} id="queue" label="In progress" items=${jobs.map((j, i) => ({ ...j, n: i }))} sort="order" rowKey=${j => j.id} rowName=${j => j.models[0] || "Workflow"} cols=${[
          { id: "name", label: "What", main: true, get: j => j.models[0] || "Workflow", text: j => `${j.models[0] || ""} ${j.prompt || ""}`, cell: j => html`<${Name} pre=${html`<span class="led ${j.state === "running" ? "warn blink" : ""}"></span>`} b=${j.models[0] || "Workflow"} small=${j.prompt && html`<span translate="no" dir="auto">${j.prompt}</span>`} title=${j.prompt} />` },
          { id: "order", label: "Order", num: true, get: j => j.n, text: () => "", cell: j => j.n + 1 },
          { id: "status", label: "Status", get: j => j.state, cell: j => j.state === "running" && S.comfy.progress ? html`<span class="num">${Math.round(S.comfy.progress.step / S.comfy.progress.total * 100)}%</span>` : html`<span class="tag">${j.state}</span>` }]}
        filters=${[{ id: "status", label: "Status", get: j => j.state }]} /><//>`}
    <${Recent} ui=${ui} />
  </div>`;
}

export function Recent({ ui }) {
  const [G] = useJSON("gallery?limit=8", [], 15000);
  if (!G || !G.items.length) return null;
  return html`<${Panel} id="cr-recent" span=${12} title="Latest results" icon="image" acts=${html`<a class="btn sm ghost" href="#gallery">Gallery <${I} n="arrow-right" /></a>`}>
    <div class="cards small">${G.items.map(it => html`<${Card} key=${it.rel} it=${it} onOpen=${() => ui.setMedia2(it)} />`)}</div><//>`;
}

/* ---- gallery ---- */
export function Card({ it, onOpen, selecting, selected, onSelect, v }) {
  const [bad, setBad] = useState(false);
  useEffect(() => { if (v) setBad(false); }, [v]);  // its picture was made just now
  return html`<button class=${"card" + (selected ? " sel" : "")} onClick=${selecting ? onSelect : onOpen} title=${it.prompt || it.rel} aria-pressed=${selecting ? String(!!selected) : null}>
    <div class="cimg">${(it.type === "image" || it.type === "video" || it.type === "3d") && !bad
      ? html`<img loading="lazy" src=${"/api/thumb?f=" + encodeURIComponent(it.rel) + "&m=" + it.mtime + (v ? "&v=" + v : "")} alt="" onError=${() => setBad(true)} />`
      : html`<${I} n=${KIND_ICON[it.type] || "file-text"} s=${30} />`}
      ${it.type === "video" && html`<span class="badge"><${I} n="play" />${it.duration ? it.duration.toFixed(1) + " s" : ""}</span>`}
      ${it.type === "3d" && html`<span class="badge"><${I} n="box" />3D</span>`}
      ${selecting && html`<span class="tick"><${I} n=${selected ? "circle-check" : "circle"} /></span>`}</div>
    <div class="cmeta"><b>${it.prompt ? it.prompt : it.rel.split("/").pop()}</b><small>${[it.models[0], it.w ? `${it.w}×${it.h}` : null, ago(it.mtime)].filter(Boolean).join(" · ")}</small></div>
  </button>`;
}

export function Viewer({ it, ui, onClose, onChanged }) {
  const src = "/api/output?f=" + encodeURIComponent(it.rel);
  const asTemplate = async () => { const d = await api("template", { file: it.rel }); if (d.ok) { ui.toast(d.message); onClose(); go("create"); } else ui.toast(d.error, true); };
  const del = () => ui.act("del:" + it.rel, "output-delete", { files: [it.rel] }, { title: "Move to the trash?", text: it.rel + " goes to the server's Trash, where it can be restored.", yes: "Move to trash", danger: true })
    .then(() => { onClose(); onChanged && onChanged(); });
  /* the first look at a 3D model leaves its picture for the Gallery card, if the card has none yet; a model that was
     turned over leaves its new picture in place of the old one */
  const keep = async (picture, again = false) => {
    const has = !again && await fetch("/api/thumb?f=" + encodeURIComponent(it.rel) + "&m=" + it.mtime).then(r => r.ok, () => true);
    if (has) return;
    const d = await api("model-picture", { file: it.rel, picture, again }).catch(() => null);
    if (d?.ok && it._pictured) it._pictured();
  };
  return html`<${Modal} cls="media viewer" onClose=${onClose} label=${it.rel}>
    <div class="vwrap">
      <div class=${"stage" + (it.type === "3d" ? " s3d" : "")}>${it.type === "image" ? html`<img src=${src} alt=${it.prompt || it.rel} />` : it.type === "video" ? html`<video src=${src} controls autoplay loop playsinline></video>`
        : it.type === "audio" ? html`<audio src=${src} controls autoplay></audio>`
        : it.type === "3d" ? html`<${Model3D} src=${src} name=${it.rel} size=${it.size} onPicture=${keep} />`
        : html`<div class="noprev"><${I} n=${KIND_ICON[it.type] || "file-text"} s=${40} /><p>This file has no preview here. Download it to open it.</p></div>`}</div>
      <aside class="vside">
        <div class="vh"><b class="mono">${it.rel}</b><button class="btn icon ghost" aria-label="Close" onClick=${onClose}><${I} n="x" /></button></div>
        <div class="kvs">
          ${[["Made", new Date(it.mtime * 1000).toLocaleString(loc())], ["Size", `${GB(it.size)}${it.w ? ` · ${it.w}×${it.h}` : ""}${it.duration ? ` · ${it.duration.toFixed(1)} s` : ""}`],
             ["Model", it.models.join(", ")], ["LoRA", it.loras.join(", ")], ["Seed", it.seed], ["Steps", it.steps]].filter(r => r[1] !== null && r[1] !== undefined && r[1] !== "")
            .map(([k, x]) => html`<div key=${k}><span>${k}</span><code>${x}</code></div>`)}</div>
        ${it.prompt && html`<div class="vprompt"><span>Prompt</span><p>${it.prompt}</p>
          <button class="btn sm ghost" onClick=${() => { navigator.clipboard?.writeText(it.prompt); ui.toast("Prompt copied"); }}><${I} n="copy" />Copy</button></div>`}
        <div class="vacts">
          <a class="btn sm" href=${src} download=${it.rel.split("/").pop()}><${I} n="download" />Download</a>
          ${it.has_workflow && html`<button class="btn sm" onClick=${asTemplate}><${I} n="repeat" />Make more like this</button>`}
          <button class="btn sm danger" onClick=${del}><${I} n="trash-2" />Delete</button></div>
      </aside></div>
  <//>`;
}

const GCOLS = [["time", "Date"], ["name", "Name"], ["size", "Size"], ["length", "Length"]].map(([id, label]) => ({ id, label, get: () => null }));
const AGES = [["day", "Last day"], ["week", "Last week"], ["month", "Last month"], ["year", "Last year"]];
export function GalleryPage({ ui }) {
  /* the server sorts, filters and cuts to a page, because there can be thousands: the list's bar only sets the view */
  const shape = { cols: GCOLS, sort: "-time", size: 50, filters: [{ id: "type" }, { id: "model" }, { id: "when" }] };
  const [view, change, base] = useView("gallery", shape), [page, setPage] = useState(0), [qq, setQQ] = useState(view.q);
  const [selecting, setSelecting] = useState(false), [sel, setSel] = useState(new Set()), [cmp, setCmp] = useState(null), [pics, setPics] = useState({});
  const f = (id) => (view.f[id] || []), [by, down] = view.sort[0];
  const path = "gallery?" + new URLSearchParams({ type: f("type").join(","), model: f("model").map(encodeURIComponent).join(","), when: f("when").join(","), q: qq, sort: by, order: down ? "down" : "up", offset: page * view.size, limit: view.size });
  const [G, reload, err] = useJSON(path, [path], 30000);
  const move = (x) => { setPage(0); change(x); };
  const filters = [
    { id: "type", label: "Type", choices: [["image", "Images"], ["video", "Videos"], ["3d", "3D"], ["audio", "Sound"]].map(([k, t]) => [k, t, G?.counts[k] || 0]) },
    { id: "model", label: "Made by", few: 0, choices: (G?.models || []).map(([m, n]) => [m, m, n]) },
    { id: "when", label: "When", few: 0, choices: AGES.map(([k, t]) => [k, t, G?.ages?.[k] || 0]) }];
  const p = G ? serverPages(G.count, page, view.size) : null;
  useEffect(() => { if (p && page > p.page) setPage(p.page); }, [p?.pages]);
  useEffect(() => { const t = setTimeout(() => setQQ(view.q), 300); return () => clearTimeout(t); }, [view.q]);
  const del = () => ui.act("bulkdel", "output-delete", { files: [...sel] }, { title: `Move ${sel.size} file${sel.size > 1 ? "s" : ""} to the trash?`,
    text: "They go to the server's Trash, where they can be restored.", yes: "Move to trash", danger: true }).then(() => { setSel(new Set()); setSelecting(false); reload(); });
  const picked = (G?.items || []).filter(it => sel.has(it.rel));
  const two = sel.size === 2 && picked.length === 2 && picked[0].type === picked[1].type && ["image", "video"].includes(picked[0].type) ? [...picked].sort((x, y) => x.mtime - y.mtime) : null;
  return html`<div class="grid page">
    <div class="pagehead"><h1>Gallery</h1><p class="muted">${G ? `${G.count} file${G.count === 1 ? "" : "s"} · ${GB(G.bytes)} in ~/Pictures/AI` : "Everything ComfyUI has made."}</p></div>
    <section class="panel" data-span="12">
      <div class="dl gal">
        <${ListBar} label="Gallery" rows=${[]} cols=${GCOLS} filters=${filters} view=${view} change=${move} base=${base} always cards>
          ${selecting ? html`<button type="button" class="btn sm" disabled=${!two} title="Choose two pictures or two videos to see them one over the other" onClick=${() => setCmp(two)}><${I} n="columns-2" />Compare</button>
            <button type="button" class="btn sm danger" disabled=${!sel.size} onClick=${del}><${I} n="trash-2" />Delete ${sel.size || ""}</button><button type="button" class="btn sm ghost" onClick=${() => { setSelecting(false); setSel(new Set()); }}>Done</button>`
            : html`<button type="button" class="btn sm ghost" onClick=${() => setSelecting(true)}><${I} n="circle-check" />Select</button>`}<//>
        ${ListState({ items: G && (G.all ?? G.count) ? G.items.length || active(view) ? [1] : [] : G ? [] : null, shown: G?.items.length, error: err, retry: reload, view, change: move, empty: "Nothing made yet." })
          || html`<div class="cards">${G.items.map(it => html`<${Card} key=${it.rel} it=${it} selecting=${selecting} selected=${sel.has(it.rel)}
            onSelect=${() => setSel(s => { const n = new Set(s); n.has(it.rel) ? n.delete(it.rel) : n.add(it.rel); return n; })} v=${pics[it.rel]} onOpen=${() => ui.setMedia2({ ...it, _reload: reload, _pictured: () => setPics(p => ({ ...p, [it.rel]: Date.now() })) })} />`)}</div>`}
        ${p && html`<${Pager} p=${p} total=${G.count} view=${view} change=${move} setPage=${setPage} label="Gallery" />`}</div>
    </section>
    ${cmp && html`<${Compare} items=${cmp} onClose=${() => setCmp(null)} />`}
  </div>`;
}

/* ---- stats ---- */
export function Bars({ rows, k, fmt, label }) {
  const max = Math.max(1, ...rows.map(r => r[k]));
  const total = rows.reduce((a, r) => a + r[k], 0);
  return html`<div class="bars-wrap"><div class="bars-h"><span>${label}</span><b class="num">${fmt(total)}</b></div>
    <div class="bars" role="img" aria-label=${`${label} per day, ${fmt(total)} in total`}>${rows.map(r => html`<div class="bcol" key=${r.day} title=${`${new Date(r.day + "T12:00").toLocaleDateString(loc(), { weekday: "short", month: "short", day: "numeric" })}: ${fmt(r[k])}`}>
      <i style=${{ height: r[k] ? Math.max(3, r[k] / max * 100) + "%" : "0" }}></i></div>`)}</div>
    <div class="ax"><span>${new Date(rows[0].day + "T12:00").toLocaleDateString(loc(), { month: "short", day: "numeric" })}</span><span>today</span></div></div>`;
}

export function StatsPage({ S, ui }) {
  const [days, setDays] = useState(30);
  const [D, reload] = useJSON("stats?days=" + days, [days], 60000);
  const [price, setPrice] = useState("");
  useEffect(() => { if (D) setPrice(D.energy_price ?? ""); }, [D?.energy_price]);
  if (!D) return html`<div class="pagemsg">Loading…</div>`;
  const sum = (k) => D.days.reduce((a, r) => a + r[k], 0);
  const kwh = sum("kwh"), tok = sum("tokens_out");
  const fmtTok = (n) => n >= 1e6 ? (n / 1e6).toFixed(2) + "M" : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(Math.round(n));
  return html`<div class="grid page">
    <div class="pagehead"><h1>Stats</h1><p class="muted">How much the server is used. ${D.first_day ? `Counting since ${new Date(D.first_day + "T12:00").toLocaleDateString(loc(), { dateStyle: "medium" })}.` : "Counting starts with the first request or job."}</p></div>
    <div class="filters bare" data-span="12"><${Seg} label="Range" value=${days} onChange=${setDays} options=${[[7, "7 days"], [30, "30 days"], [90, "90 days"]]} /></div>
    <div class="stats" data-span="12">
      <${Stat} k="Tokens written" v=${fmtTok(tok)} sub=${`${fmtTok(sum("tokens_in"))} read · ${sum("requests").toLocaleString(loc())} requests`} />
      <${Stat} k="Images & videos" v=${sum("jobs")} sub=${`${Math.round(sum("job_minutes"))} min of GPU time${sum("failed") ? ` · ${sum("failed")} failed` : ""}`} />
      <${Stat} k="Chip energy" v=${kwh.toFixed(kwh < 10 ? 2 : 1) + " kWh"} sub=${D.energy_price ? `≈ ${(kwh * D.energy_price).toFixed(2)} at ${D.energy_price}/kWh` : "set a price below to see the cost"} />
      <${Stat} k="Busiest model" v=${D.models[0] ? D.models[0].name.split("-").slice(0, 2).join("-") : "–"} sub=${D.models[0] ? `${fmtTok(D.models[0].out)} tokens written` : ""} />
    </div>
    <section class="panel" data-span="12"><div class="ph"><h2><${I} n="activity" />Per day</h2></div>
      <div class="barsgrid">
        <${Bars} rows=${D.days} k="tokens_out" fmt=${fmtTok} label="Tokens written" />
        <${Bars} rows=${D.days} k="requests" fmt=${n => Math.round(n).toLocaleString(loc())} label="Chat requests" />
        <${Bars} rows=${D.days} k="jobs" fmt=${n => String(Math.round(n))} label="Images & videos made" />
        <${Bars} rows=${D.days} k="kwh" fmt=${n => n.toFixed(2) + " kWh"} label="Chip energy (CPU + GPU)" />
      </div></section>
    <div class="duo"><div class="col">
      <${Panel} id="st-models" span=${6} title="Chat models" icon="message-square">
        <${DataList} id="usage" label="Chat models" items=${D.models} sort="-out" rowKey=${m => m.model} rowName=${m => m.name} empty="No chat requests in this range." cols=${[
          { id: "name", label: "Model", main: true, get: m => m.name, text: m => `${m.name} ${m.model}`, cell: m => html`<${Name} b=${m.name} data small=${html`<span class="mono" translate="no">${m.model}</span>`} />` },
          { id: "requests", label: "Requests", num: true, get: m => m.req, cell: m => m.req.toLocaleString(loc()) },
          { id: "out", label: "Written", num: true, get: m => m.out, cell: m => fmtTok(m.out) },
          { id: "in", label: "Read", num: true, get: m => m.in, cell: m => fmtTok(m.in) },
          { id: "speed", label: "Speed", num: true, get: m => m.tps, cell: m => m.tps ? m.tps + " tok/s" : "–" }]} /><//>
      ${S?.me?.role === "admin" && html`<${KeyUsagePanel} days=${days} />`}
    </div><div class="col">
      <${Panel} id="st-kinds" span=${6} title="Images & videos" icon="film">
        <${DataList} id="made" label="Images & videos" items=${D.kinds} sort="-n" rowKey=${k => k.kind} rowName=${k => cap(k.kind)} empty="No jobs in this range." cols=${[
          { id: "name", label: "Kind", main: true, get: k => cap(k.kind), cell: k => html`<${Name} pre=${html`<${Kind} k=${k.kind} />`} b=${cap(k.kind)} />` },
          { id: "n", label: "Made", num: true, get: k => k.n },
          { id: "each", label: "Each", num: true, get: k => k.n ? k.secs / k.n : null, cell: k => k.n ? dur(k.secs / k.n) : "–" },
          { id: "total", label: "In all", num: true, get: k => k.secs, cell: k => dur(k.secs) },
          { id: "failed", label: "Failed", num: true, get: k => k.failed || 0, cell: k => k.failed || 0 }]} /><//>
      <${Panel} id="st-price" span=${6} title="Electricity price" icon="zap">
        <div class="padded"><div class="days"><input class="inp num-in" type="number" step="0.01" min="0" placeholder="0.00" value=${price} onInput=${e => setPrice(e.currentTarget.value)} aria-label="Price per kWh" />
          <span class="muted sm">per kWh, in your currency</span><span class="grow"></span>
          <button class="btn sm" onClick=${() => ui.act("price", "energy-price", { price: price === "" ? null : +price }).then(reload)}>Save</button></div>
          <small class="muted">Counts the chip's own power reading (CPU and GPU together); the whole computer, with SSD and fan, uses a little more.</small></div><//>
    </div></div>
  </div>`;
}
