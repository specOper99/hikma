/* Hikma dashboard · pages/studio.js */
import { tr } from "../i18n.js";
import { html, useState, useEffect, useRef } from "../preact.js";
import { Modal, Panel, Seg, Stat, bar, useJSON } from "../components.js";
import { ago, api, cap, dur, GB, go, I, KIND_ICON, liveModel, loc, lsGet, lsSet, mname, modeConfirm, riskText, now, takeGoto } from "../lib.js";

/* ---------------- studio pages: chat, create, gallery, stats ---------------- */
/* message text: paragraphs and ``` code blocks, no HTML injection */
export function Rich({ text }) {
  const parts = String(text || "").split(/```/);
  return html`${parts.map((p, i) => i % 2
    ? html`<pre class="codeblk" key=${i}><code>${p.replace(/^[\w+-]*\n/, "")}</code></pre>`
    : html`<div class="prose" translate="no" dir="auto" key=${i}>${p}</div>`)}`;
}

export function ChatPage({ S, ui }) {
  const ms = S.models || [];
  const loaded = ms.filter(m => ["loaded", "sleeping"].includes(m.status));
  const [cfg, setCfgRaw] = useState(() => lsGet("hikma.chatcfg", { model: null, thinking: false, temperature: 0.7, max_tokens: 2048, system: "" }));
  const setCfg = (p) => setCfgRaw(c => { const n = { ...c, ...p }; lsSet("hikma.chatcfg", n); return n; });
  const [msgs, setMsgsRaw] = useState(() => lsGet("hikma.chat", []));
  const setMsgs = (f) => setMsgsRaw(m => { const n = typeof f === "function" ? f(m) : f; lsSet("hikma.chat", n.slice(-40)); return n; });
  const [input, setInput] = useState(""), [busy, setBusy] = useState(false), [live, setLive] = useState(null), [showSys, setShowSys] = useState(!!cfg.system);
  const ctrl = useRef(null), endRef = useRef(null);
  const model = (cfg.model && ms.find(m => m.id === cfg.model)) ? cfg.model : (loaded[0]?.id || ms[0]?.id);
  const mObj = ms.find(m => m.id === model);
  const ready = mObj && ["loaded", "sleeping"].includes(mObj.status);
  const [T, reloadT] = useJSON("speedtests", [], 0);
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [msgs.length, live?.text?.length]);

  const send = async () => {
    const text = input.trim(); if (!text || busy || !ready) return;
    const history = [...msgs, { role: "user", content: text }];
    setMsgs(history); setInput(""); setBusy(true);
    const t0 = performance.now(); let out = "", think = "", n = 0, first = null, timings = null;
    setLive({ text: "", think: "", n: 0, tps: null });
    ctrl.current = new AbortController();
    try {
      const r = await fetch("/api/chat-stream", { method: "POST", signal: ctrl.current.signal, headers: { "Content-Type": "application/json", "X-Hikma": "1" },
        body: JSON.stringify({ model, thinking: cfg.thinking, temperature: cfg.temperature, max_tokens: cfg.max_tokens,
          messages: [...(cfg.system.trim() ? [{ role: "system", content: cfg.system }] : []), ...history.map(m => ({ role: m.role, content: m.content }))] }) });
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
        setLive({ text: out, think, n, tps: secs > 0.5 ? n / secs : null });
      }
      setMsgs([...history, { role: "assistant", content: out, think, model, stats: { tps: timings?.predicted_per_second, ptps: timings?.prompt_per_second,
        tokens: timings?.predicted_n ?? n, wait: first ? (first - t0) / 1000 : null } }]);
    } catch (e) {
      if (e.name === "AbortError") setMsgs([...history, { role: "assistant", content: out + (out ? "\n\n" : "") + "[stopped]", think, model }]);
      else { ui.toast(e.message, true); setMsgs(history); setInput(text); }
    }
    setLive(null); setBusy(false);
  };
  const speed = () => ui.act("speedtest", "speedtest", { model }).then(reloadT);
  const bubble = (m, i) => html`<div class=${"msg " + m.role} key=${i}>
    ${m.think && html`<details class="think"><summary>Thinking (${m.think.length.toLocaleString(loc())} characters)</summary><div class="prose" translate="no" dir="auto">${m.think}</div></details>`}
    <${Rich} text=${m.content} />
    ${m.role === "assistant" && m.stats && html`<div class="mstats">${[mname(ms.find(x => x.id === m.model) || { id: m.model }), m.stats.tokens && `${m.stats.tokens} tokens`,
      m.stats.tps && `${m.stats.tps.toFixed(1)} tok/s`, m.stats.wait != null && `first word after ${m.stats.wait.toFixed(1)} s`].filter(Boolean).join(" · ")}
      <button class="btn sm icon ghost" title="Copy" aria-label="Copy answer" onClick=${() => { navigator.clipboard?.writeText(m.content); ui.toast("Copied"); }}><${I} n="copy" /></button></div>`}
  </div>`;
  return html`<div class="grid page chatpage">
    <div class="pagehead"><h1>Chat</h1><p class="muted">Talk to the loaded model straight from the dashboard, and measure its speed.</p></div>
    <section class="panel chatbox" data-span="12">
      <div class=${"chatbar" + (showSys ? " open" : "")}>
        <label class="field"><span>Model</span><select class="sel" value=${model} onChange=${e => setCfg({ model: e.currentTarget.value })}>
          ${ms.map(m => html`<option value=${m.id}>${mname(m)}${["loaded", "sleeping"].includes(m.status) ? "" : " (not loaded)"}</option>`)}</select></label>
        ${mObj && !ready && html`<button class="btn sm primary end-f" disabled=${ui.busy.has("model:" + model)} onClick=${() => ui.act("model:" + model, "model", { model, action: "load" },
          loaded[0] ? { title: `Load ${mname(mObj)}?`, text: `This unloads ${mname(loaded[0])}. Loading takes up to a minute.`, yes: "Load" } : null)}>Load it</button>`}
        <label class="chk end-f adv"><input type="checkbox" checked=${cfg.thinking} onChange=${() => setCfg({ thinking: !cfg.thinking })} />Think first</label>
        <label class="field sm-f adv"><span>Creativity</span><input class="inp" type="number" step="0.1" min="0" max="2" value=${cfg.temperature} onInput=${e => setCfg({ temperature: +e.currentTarget.value })} /></label>
        <label class="field sm-f adv"><span>Max length</span><select class="sel" value=${cfg.max_tokens} onChange=${e => setCfg({ max_tokens: +e.currentTarget.value })}>
          ${[512, 1024, 2048, 4096, 8192, 16384].map(n => html`<option value=${n}>${n} tokens</option>`)}</select></label>
        <span class="grow"></span>
        <button class="btn sm ghost end-f" onClick=${() => setShowSys(!showSys)}><${I} n="sliders-horizontal" />Settings</button>
        <button class="btn sm ghost end-f" disabled=${busy || !msgs.length} onClick=${() => setMsgs([])}><${I} n="plus" />New chat</button>
      </div>
      ${showSys && html`<div class="sysbox"><textarea class="inp ta" rows="3" placeholder="Instructions the model follows for this chat (a system prompt), e.g. Answer briefly, in English."
        value=${cfg.system} onInput=${e => setCfg({ system: e.currentTarget.value })}></textarea></div>`}
      <div class="convo" aria-live="polite">
        ${!S.models ? html`<div class="quiet">The chat server is stopped.
            <button class="btn sm" onClick=${() => ui.act("mode", "mode", { mode: "chat" }, modeConfirm(S, "chat") || { title: "Switch to Chat mode?",
              text: `This starts the chat server and loads ${S.settings?.default_model || "the default model"}, which takes up to a minute and a lot of memory.`, yes: "Switch" })}>Switch to Chat mode</button></div>`
          : !msgs.length && !live ? html`<div class="hello"><${I} n="message-square" s=${28} /><b>Ask ${mObj ? mname(mObj) : "the model"} anything</b>
            <small>Messages stay in this browser only. Enter sends, Shift+Enter adds a line.</small></div>` : null}
        ${msgs.map(bubble)}
        ${live && html`<div class="msg assistant live">
          ${live.think && html`<details class="think" open=${!live.text}><summary>Thinking…</summary><div class="prose" translate="no" dir="auto">${live.think}</div></details>`}
          ${live.text ? html`<${Rich} text=${live.text} />` : !live.think && html`<div class="typing"><i></i><i></i><i></i></div>`}
          <div class="mstats">${live.n} tokens${live.tps ? ` · ${live.tps.toFixed(1)} tok/s` : ""}</div></div>`}
        <div ref=${endRef}></div>
      </div>
      <form class="composer" onSubmit=${e => { e.preventDefault(); send(); }}>
        <textarea class="inp ta" rows="2" placeholder=${ready ? "Write a message…" : "Load a model to start"} disabled=${!ready} value=${input}
          onInput=${e => setInput(e.currentTarget.value)} onKeyDown=${e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } }} aria-label="Message"></textarea>
        ${busy ? html`<button type="button" class="btn danger" onClick=${() => ctrl.current?.abort()}><${I} n="square" />Stop</button>`
          : html`<button class="btn primary" disabled=${!ready || !input.trim()}><${I} n="arrow-right" />Send</button>`}
      </form>
    </section>
    <${Panel} id="c-speed" span=${12} title="Speed tests" icon="gauge" acts=${html`<button class="btn sm" disabled=${!ready || busy || ui.busy.has("speedtest")} onClick=${speed}>
        <${I} n="zap" />${ui.busy.has("speedtest") ? "Testing…" : `Test ${mObj ? mname(mObj) : ""}`}</button>`}>
      <p class="pnote">The same 300-token answer each time, so results compare across models and days. Run it while nothing else uses the GPU.</p>
      ${T && T.length ? html`<div class="table speed"><div class="tr th"><span>Model</span><span>Writing</span><span>Reading</span><span>Draft hits</span><span>When</span></div>
        ${T.slice(0, 15).map(t => html`<div class="tr" key=${t.t}><span class="nm"><b>${t.name}</b>${t.busy && html`<small>while a video job ran</small>`}</span>
          <span class="num">${bar(Math.min(100, t.gen_tps))}${t.gen_tps} tok/s</span><span class="num">${t.prompt_tps} tok/s</span><span class="num">${t.draft != null ? t.draft + "%" : "–"}</span><span class="num muted">${ago(t.t)}</span></div>`)}</div>`
        : html`<div class="quiet mx">No speed tests yet.</div>`}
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

export function CreatePage({ S, ui }) {
  const [Tp, reload] = useJSON("templates", [], 0);
  const [sel, setSel] = useState(() => takeGoto()?.template || lsGet("hikma.tpl", null));
  const [v, setV] = useState({}), [more, setMore] = useState(false), [count, setCount] = useState(1), [fixed, setFixed] = useState({});
  const up = S.comfy?.up;
  const t = Tp?.find(x => x.id === sel) || Tp?.[0];
  const [fit] = useJSON(t ? "create-fit?template=" + t.id : null, [t?.id, S.comfy?.job_id, liveModel(S)?.id], 20000);
  const tight = fit && fit.known && !fit.fits;
  useEffect(() => { if (t) { lsSet("hikma.tpl", t.id); setV({}); setFixed({}); } }, [t?.id]);
  if (!Tp) return html`<div class="pagemsg">Loading…</div>`;
  const f = t?.fields;
  const val = (k, d) => v[k] ?? d;
  const main = f?.texts.find(x => !x.negative), neg = f?.texts.filter(x => x.negative) || [], other = f?.texts.filter(x => x !== main && !x.negative) || [];
  const submit = () => {
    const texts = {}, numbers = {}, images = {}, seeds = {};
    for (const x of f.texts) if (v[x.key] != null) texts[x.key] = v[x.key];
    for (const x of f.numbers) if (v[x.key] != null && v[x.key] !== "") numbers[x.key] = v[x.key];
    for (const x of f.images) if (v[x.key] != null) images[x.key] = v[x.key];
    for (const x of f.seeds) seeds[x.key] = fixed[x.key] != null && fixed[x.key] !== "" ? +fixed[x.key] : "random";
    ui.act("create", "create", { template: t.id, texts, numbers, images, seeds, count, force: !!tight },
      tight ? { title: "Not enough free memory", text: fit.text, yes: "Queue anyway", danger: true } : null);
  };
  const tplAct = (body, confirm) => ui.act("tpl:" + t.id, "template", { id: t.id, ...body }, confirm).then(reload);
  const jobs = S.comfy_jobs?.jobs || [];
  return html`<div class="grid page">
    <div class="pagehead"><h1>Create</h1><p class="muted">Make images and videos from your saved workflows, from any device.</p></div>
    ${!up && html`<div class="alert warn" data-span="12"><${I} n="triangle-alert" /><span>ComfyUI is stopped, so new jobs can't start.</span>
      <button class="btn sm" onClick=${() => ui.act("svc:comfyui", "service", { name: "comfyui", action: "start" })}>Start ComfyUI</button>
      <button class="btn sm" onClick=${() => ui.act("mode", "mode", { mode: "video" }, modeConfirm(S, "video"))}>Video mode</button></div>`}
    <div class="tplrow" data-span="12" role="tablist" aria-label="Templates">${Tp.map(x => html`<button role="tab" aria-selected=${String(x.id === t?.id)} class="tpl" key=${x.id} onClick=${() => setSel(x.id)}>
      <${I} n=${KIND_ICON[x.kind] || "image"} /><span><b>${x.name}</b><small>${x.models[0] || ""}</small></span>${x.favorite && html`<${I} n="star" />`}</button>`)}</div>
    ${t && html`<section class="panel" data-span="12">
      <div class="ph"><h2><${I} n=${KIND_ICON[t.kind] || "image"} />${t.name}</h2><div class="acts">
        <button class="btn sm icon ghost" title=${t.favorite ? "Unpin" : "Pin to the front"} aria-label="Favourite" onClick=${() => tplAct({ favorite: !t.favorite })}><${I} n=${t.favorite ? "pin-off" : "pin"} /></button>
        <button class="btn sm icon ghost" title="Rename" aria-label="Rename template" onClick=${() => { const n = prompt(tr("Template name"), t.name); if (n) tplAct({ name: n }); }}><${I} n="pencil" /></button>
        <button class="btn sm icon ghost danger" title="Delete template" aria-label="Delete template" onClick=${() => tplAct({ delete: true }, { title: "Delete this template?", text: t.name + ". Your images and videos are not touched.", yes: "Delete", danger: true })}><${I} n="trash-2" /></button></div></div>
      <p class="pnote">${[t.models.join(", "), t.loras.length ? "LoRA: " + t.loras.join(", ") : null, t.source ? "from " + t.source : null].filter(Boolean).join(" · ")}</p>
      ${tight && html`<div class="alert warn memwarn"><${I} n="triangle-alert" /><span>${fit.text}</span>
        ${liveModel(S) && html`<button class="btn sm" onClick=${() => ui.act("mode", "mode", { mode: "video" }, modeConfirm(S, "video"))}>Video mode</button>`}</div>`}
      ${t.kind === "video" && riskText(S) && html`<p class="pnote warn-t">${riskText(S)} A long job may be cut off.</p>`}
      <div class="createform">
        ${main && html`<label class="field"><span>${main.label}</span><textarea class="inp ta big" rows="5" value=${val(main.key, main.value)} onInput=${e => setV({ ...v, [main.key]: e.currentTarget.value })}></textarea></label>`}
        ${f.images.map(x => html`<${ImageField} key=${x.key} f=${x} ui=${ui} up=${up} value=${v[x.key]} onChange=${n => setV(o => ({ ...o, [x.key]: n }))} />`)}
        ${f.numbers.length > 0 && html`<div class="numgrid">${f.numbers.map(x => html`<label class="field" key=${x.key} title=${x.nodes.join(", ")}><span>${x.label}</span>
          <input class="inp" type="number" step=${x.int ? 1 : "any"} value=${val(x.key, x.value)} onInput=${e => setV({ ...v, [x.key]: e.currentTarget.value })} /></label>`)}
          ${f.seeds.map(x => html`<label class="field" key=${x.key} title=${x.label}><span>Seed${f.seeds.length > 1 ? " · " + x.label.slice(0, 18) : ""}</span>
            <input class="inp" type="number" placeholder="random" value=${fixed[x.key] ?? ""} onInput=${e => setFixed({ ...fixed, [x.key]: e.currentTarget.value })} /></label>`)}</div>`}
        ${(neg.length > 0 || other.length > 0) && html`<button class="btn sm ghost morebtn" onClick=${() => setMore(!more)}><${I} n=${more ? "chevron-down" : "chevron-right"} />
          ${[neg.length && "what to avoid", other.length && `${other.length} more text field${other.length > 1 ? "s" : ""}`].filter(Boolean).join(" and ")}</button>`}
        ${more && [...neg, ...other].map(x => html`<label class="field" key=${x.key}><span>${x.negative ? "Avoid · " : ""}${x.label}</span>
          <textarea class="inp ta" rows="3" value=${val(x.key, x.value)} onInput=${e => setV({ ...v, [x.key]: e.currentTarget.value })}></textarea></label>`)}
        <div class="gobar"><label class="field sm-f"><span>Jobs to queue</span><select class="sel" value=${count} onChange=${e => setCount(+e.currentTarget.value)}>${[1, 2, 3, 4, 6, 8].map(n => html`<option value=${n}>${n}</option>`)}</select></label>
          <span class="muted sm">${f.seeds.length ? "Each one gets a new random seed unless you set one." : ""}${t.mem ? html` <span title="The most memory ComfyUI held during past runs of this template">${`Past runs used up to ${Math.round(t.mem.peak / 2 ** 30)} GiB of memory.`}</span>` : ""}</span><span class="grow"></span>
          ${Object.keys(v).length > 0 && html`<button class="btn ghost" onClick=${() => setV({})}>Reset</button>`}
          <button class="btn primary" disabled=${!up || ui.busy.has("create")} onClick=${submit}><${I} n="play" />${ui.busy.has("create") ? "Queuing…" : count > 1 ? `Make ${count}` : "Make it"}</button></div>
      </div></section>`}
    ${jobs.length > 0 && html`<${Panel} id="cr-q" span=${12} title="In progress" icon="loader-circle">
      <div class="rows">${jobs.map(j => html`<div key=${j.id}><span class="led ${j.state === "running" ? "warn blink" : ""}"></span><div class="nm"><b>${j.models[0] || "Workflow"}</b><small>${j.prompt || ""}</small></div>
        ${j.state === "running" && S.comfy.progress ? html`<span class="num">${Math.round(S.comfy.progress.step / S.comfy.progress.total * 100)}%</span>` : html`<span class="tag">${j.state}</span>`}</div>`)}</div><//>`}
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
export function Card({ it, onOpen, selecting, selected, onSelect }) {
  const [bad, setBad] = useState(false);
  return html`<button class=${"card" + (selected ? " sel" : "")} onClick=${selecting ? onSelect : onOpen} title=${it.prompt || it.rel} aria-label=${(selecting ? "Select " : "Open ") + it.rel}>
    <div class="cimg">${(it.type === "image" || it.type === "video") && !bad
      ? html`<img loading="lazy" src=${"/api/thumb?f=" + encodeURIComponent(it.rel) + "&m=" + it.mtime} alt="" onError=${() => setBad(true)} />`
      : html`<${I} n=${KIND_ICON[it.type] || "file-text"} s=${30} />`}
      ${it.type === "video" && html`<span class="badge"><${I} n="play" />${it.duration ? it.duration.toFixed(1) + " s" : ""}</span>`}
      ${selecting && html`<span class="tick"><${I} n=${selected ? "circle-check" : "circle"} /></span>`}</div>
    <div class="cmeta"><b>${it.prompt ? it.prompt : it.rel.split("/").pop()}</b><small>${[it.models[0], it.w ? `${it.w}×${it.h}` : null, ago(it.mtime)].filter(Boolean).join(" · ")}</small></div>
  </button>`;
}

export function Viewer({ it, ui, onClose, onChanged }) {
  const src = "/api/output?f=" + encodeURIComponent(it.rel);
  const asTemplate = async () => { const d = await api("template", { file: it.rel }); if (d.ok) { ui.toast(d.message); onClose(); go("create"); } else ui.toast(d.error, true); };
  const del = () => ui.act("del:" + it.rel, "output-delete", { files: [it.rel] }, { title: "Move to the trash?", text: it.rel + " goes to the server's Trash, where it can be restored.", yes: "Move to trash", danger: true })
    .then(() => { onClose(); onChanged && onChanged(); });
  return html`<${Modal} cls="media viewer" onClose=${onClose} label=${it.rel}>
    <div class="vwrap">
      <div class="stage">${it.type === "image" ? html`<img src=${src} alt=${it.prompt || it.rel} />` : it.type === "video" ? html`<video src=${src} controls autoplay loop playsinline></video>`
        : html`<div class="noprev"><${I} n="box" s=${40} /><p>3D model (.glb). Download it to open in Blender or a 3D viewer.</p></div>`}</div>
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

export function GalleryPage({ ui }) {
  const [type, setType] = useState("all"), [q, setQ] = useState(""), [qq, setQQ] = useState(""), [lim, setLim] = useState(60);
  const [selecting, setSelecting] = useState(false), [sel, setSel] = useState(new Set());
  const path = "gallery?" + new URLSearchParams({ type, q: qq, limit: lim });
  const [G, reload] = useJSON(path, [path], 30000);
  useEffect(() => { const t = setTimeout(() => setQQ(q), 300); return () => clearTimeout(t); }, [q]);
  const del = () => ui.act("bulkdel", "output-delete", { files: [...sel] }, { title: `Move ${sel.size} file${sel.size > 1 ? "s" : ""} to the trash?`,
    text: "They go to the server's Trash, where they can be restored.", yes: "Move to trash", danger: true }).then(() => { setSel(new Set()); setSelecting(false); reload(); });
  return html`<div class="grid page">
    <div class="pagehead"><h1>Gallery</h1><p class="muted">${G ? `${G.count} file${G.count === 1 ? "" : "s"} · ${GB(G.bytes)} in ~/Pictures/AI` : "Everything ComfyUI has made."}</p></div>
    <section class="panel" data-span="12">
      <div class="filters">
        <${Seg} label="Type" value=${type} onChange=${setType} options=${[["all", "All"], ["image", `Images${G ? " " + G.counts.image : ""}`], ["video", `Videos${G ? " " + G.counts.video : ""}`], ["3d", "3D"]]} />
        <div class="inp-i grow"><${I} n="search" /><input class="inp" placeholder="Search prompts, models, file names" value=${q} onInput=${e => setQ(e.currentTarget.value)} aria-label="Search the gallery" /></div>
        ${selecting ? html`<button class="btn danger" disabled=${!sel.size} onClick=${del}><${I} n="trash-2" />Delete ${sel.size || ""}</button><button class="btn ghost" onClick=${() => { setSelecting(false); setSel(new Set()); }}>Done</button>`
          : html`<button class="btn ghost" onClick=${() => setSelecting(true)}><${I} n="circle-check" />Select</button>`}
      </div>
      ${!G ? html`<div class="quiet mx">Loading…</div>` : G.items.length ? html`<div class="cards">${G.items.map(it => html`<${Card} key=${it.rel} it=${it} selecting=${selecting} selected=${sel.has(it.rel)}
          onSelect=${() => setSel(s => { const n = new Set(s); n.has(it.rel) ? n.delete(it.rel) : n.add(it.rel); return n; })} onOpen=${() => ui.setMedia2({ ...it, _reload: reload })} />`)}</div>
        ${G.count > G.items.length && html`<div class="padded"><button class="btn" onClick=${() => setLim(lim + 60)}>Show more (${G.count - G.items.length} left)</button></div>`}`
        : html`<div class="quiet mx">${qq || type !== "all" ? "Nothing matches." : "Nothing made yet."}</div>`}
    </section>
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

export function StatsPage({ ui }) {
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
        ${D.models.length ? html`<div class="table mstat"><div class="tr th"><span>Model</span><span>Requests</span><span>Written</span><span>Speed</span></div>
          ${D.models.map(m => html`<div class="tr" key=${m.model}><span class="nm"><b>${m.name}</b><small class="mono">${m.model} · ${fmtTok(m.in)} read</small></span>
            <span class="num">${m.req.toLocaleString(loc())}</span><span class="num">${fmtTok(m.out)}</span><span class="num">${m.tps ? m.tps + " tok/s" : "–"}</span></div>`)}</div>`
          : html`<div class="quiet mx">No chat requests in this range.</div>`}<//>
    </div><div class="col">
      <${Panel} id="st-kinds" span=${6} title="Images & videos" icon="film">
        ${D.kinds.length ? html`<div class="rows">${D.kinds.map(k => html`<div key=${k.kind}><${I} n=${KIND_ICON[k.kind] || "image"} /><div class="nm"><b>${cap(k.kind)}</b>
          <small>${k.n} made · ${Math.round(k.secs / 60)} min${k.n ? ` · about ${dur(k.secs / k.n)} each` : ""}${k.failed ? ` · ${k.failed} failed` : ""}</small></div></div>`)}</div>`
          : html`<div class="quiet mx">No jobs in this range.</div>`}<//>
      <${Panel} id="st-price" span=${6} title="Electricity price" icon="zap">
        <div class="padded"><div class="days"><input class="inp num-in" type="number" step="0.01" min="0" placeholder="0.00" value=${price} onInput=${e => setPrice(e.currentTarget.value)} aria-label="Price per kWh" />
          <span class="muted sm">per kWh, in your currency</span><span class="grow"></span>
          <button class="btn sm" onClick=${() => ui.act("price", "energy-price", { price: price === "" ? null : +price }).then(reload)}>Save</button></div>
          <small class="muted">Counts the chip's own power reading (CPU and GPU together); the whole computer, with SSD and fan, uses a little more.</small></div><//>
    </div></div>
  </div>`;
}
