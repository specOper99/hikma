/* Hikma dashboard · pages/chat.js: chatting with a loaded model; the conversations stay in this browser. */
import { html, useState, useEffect, useRef } from "../preact.js";
import { Box, Panel, Seg, bar, useJSON } from "../components.js";
import { DataList, Name, When } from "../list.js";
import { key, ago, api, I, loc, lsGet, lsSet, mname, modeConfirm, now } from "../lib.js";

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
    // chats another tab saved meanwhile
    const others = (lsGet("hikma.chats", null)?.list || []).filter(x => !n.list.some(y => y.id === x.id) && !GONE.has(x.id));
    n.list = [...n.list, ...others].filter(x => x.msgs.length || x.id === n.cur).sort((a, b) => b.t - a.t).slice(0, CHATS_MAX);
    const store = () => lsSet("hikma.chats", { cur: n.cur, list: n.list.map(x => ({ ...x, msgs: x.msgs.slice(-MSGS_MAX) })) });
    let ok = store();
    while (!ok && n.list.length > 1) {  // the browser's store is full: the oldest chats make room, never the open one
      const old = [...n.list].reverse().find(x => x.id !== n.cur);
      n.list = n.list.filter(x => x !== old);
      ok = store();
    }
    if (!ok) setTimeout(() => ui.say("This browser has no room left to save chats.", true), 0);
    return n;
  });
  const chat = chats.list.find(c => c.id === chats.cur) || chats.list[0];
  const msgs = chat.msgs;
  const setMsgs = (f) => setChats(c =>
    ({ ...c, list: c.list.map(x => x.id === chat.id ? { ...x, t: Date.now() / 1000, msgs: typeof f === "function" ? f(x.msgs) : f } : x) }));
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
    catch (e) { ui.say(e.message, true); }
  };
  /* what the chat server gets: text, and a picture only while it is still held in full */
  const wire = (history, to) => {
    const sees = ms.find(m => m.id === to)?.vision;  // a model that cannot see gets the words only
    return [...(cfg.system.trim() ? [{ role: "system", content: cfg.system }] : []), ...history.map(m => ({ role: m.role,
      content: sees && m.role === "user" && m.imgId && FULL.has(m.imgId) ? [{ type: "text", text: m.content },
        { type: "image_url", image_url: { url: FULL.get(m.imgId) } }] : m.content }))];
  };

  /* ask one model and show the answer as it arrives; returns the finished answer, or throws */
  const ask = async (withModel, history) => {
    const t0 = performance.now(); let out = "", think = "", n = 0, first = null, timings = null;
    setLive({ text: "", think: "", n: 0, tps: null, model: withModel });
    ctrl.current = new AbortController();
    try {
      const r = await fetch("/api/chat-stream", { method: "POST", signal: ctrl.current.signal, headers: { "Content-Type": "application/json", "X-Hikma": "1" },
        body: JSON.stringify({ model: withModel, thinking: cfg.thinking, temperature: cfg.temperature, max_tokens: cfg.max_tokens,
          messages: wire(history, withModel) }) });
      if (!r.ok || !(r.headers.get("content-type") || "").includes("event-stream")) {
        const d = await r.json().catch(() => ({})); throw new Error(d.error || "HTTP " + r.status);
      }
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
    catch (e) { ui.say(e.message, true); setMsgs(msgs); setInput(text); }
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
    } catch (e) { setLive(null); ui.say(e.message, true); }
    setBusy(false);
  };

  const speed = () => ui.act("speedtest", "speedtest", { model }).then(reloadT);
  const nameOf = (id) => mname(ms.find(x => x.id === id) || { id });
  const answer = (a, key) => html`<div class="ans" key=${key}>
    ${a.think && html`<details class="think"><summary>Thinking (${a.think.length.toLocaleString(loc())} characters)</summary>
      <div class="prose" translate="no" dir="auto">${a.think}</div></details>`}
    <${Rich} text=${a.content} />
    <div class="mstats"><span translate="no">${nameOf(a.model)}</span>${a.stats ? html` · ${[a.stats.tokens && `${a.stats.tokens} tokens`,
      a.stats.tps && `${a.stats.tps.toFixed(1)} tok/s`, a.stats.wait != null
        && `first word after ${a.stats.wait.toFixed(1)} s`].filter(Boolean).join(" · ")}` : ""}
      <button class="btn sm icon ghost" title="Copy" aria-label="Copy answer" onClick=${() => {
        navigator.clipboard?.writeText(a.content); ui.say("Copied");
      }}><${I} n="copy" /></button></div>
  </div>`;
  const bubble = (m, i) => m.role === "assistant" ? html`<div class=${"msg assistant" + (m.alts?.length ? " wide" : "")} key=${i}>
      <div class=${m.alts?.length ? "alts" : ""}>${answer(m, "a")}${(m.alts || []).map((a, k) => answer(a, k))}</div>
      ${!busy && ms.length > 1 && html`<div class="askother">${other === i
        ? html`<select class="sel" aria-label="Ask another model" onChange=${e => e.currentTarget.value && askOther(i, e.currentTarget.value)}>
            <option value="">Choose a model…</option>
            ${ms.filter(x => x.id !== m.model && !(m.alts || []).some(a => a.model === x.id)).map(x => html`<option value=${x.id} translate="no">
              ${mname(x)}</option>`)}</select>
          <small class="muted">It is loaded in place of the model that is loaded now, which takes up to a minute.</small>`
        : html`<button class="btn sm ghost" onClick=${() => setOther(i)}><${I} n="columns-2" />Ask another model</button>`}</div>`}
    </div>`
    : html`<div class="msg user" key=${i}>${m.img && html`<img class="chatpic" src=${m.img} alt="Attached picture" />`}<${Rich} text=${m.content} /></div>`;
  const open = (id) => { if (!busy) { setChats(c => ({ ...c, cur: id })); setShowList(false); } };
  const fresh = () => setChats(c => { const n = newChat(); return { cur: n.id, list: [n, ...c.list] }; });
  const drop = (id) => setChats(c => {
    GONE.add(id); const list = c.list.filter(x => x.id !== id); const keep = list.length ? list : [newChat()];
    return { cur: c.cur === id ? keep[0].id : c.cur, list: keep };
  });
  const saved = chats.list.filter(c => c.msgs.length);
  return html`<div class="grid page chatpage">
    <div class="pagehead"><h1>Chat</h1><p class="muted">Talk to the loaded model straight from the dashboard, and measure its speed.</p></div>
    <${Box} at="chat-1" cls="chatbox">
      <div class=${"chatbar" + (showSys ? " open" : "")}>
        <label class="field"><span>Model</span><select class="sel" value=${model} onChange=${e => setCfg({ model: e.currentTarget.value })}>
          ${ms.map(m => html`<option value=${m.id}>${mname(m)}${["loaded", "sleeping"].includes(m.status) ? "" : " (not loaded)"}</option>`)}</select></label>
        ${mObj && !ready && html`<button class="btn sm primary end-f" disabled=${ui.busy.has("model:" + model)}
          onClick=${() => ui.act("model:" + model, "model", { model, action: "load" },
          loaded[0] ? { title: `Load ${mname(mObj)}?`, text: `This unloads ${mname(loaded[0])}. Loading takes up to a minute.`, yes: "Load" }
            : null)}>Load it</button>`}
        <label class="chk end-f adv"><input type="checkbox" checked=${cfg.thinking} onChange=${() => setCfg({ thinking: !cfg.thinking })} />Think first</label>
        <div class="field adv"><span title="How freely the model words its answer (its temperature)">Creativity</span>
          <${Seg} value=${cfg.temperature} options=${TEMPS.some(x => x[0] === cfg.temperature) ? TEMPS : [...TEMPS, [cfg.temperature, String(cfg.temperature)]]}
            onChange=${x => setCfg({ temperature: x })} label="Creativity" /></div>
        <label class="field sm-f adv"><span>Max length</span>
          <select class="sel" value=${cfg.max_tokens} onChange=${e => setCfg({ max_tokens: +e.currentTarget.value })}>
          ${[512, 1024, 2048, 4096, 8192, 16384].map(n => html`<option value=${n}>${n} tokens</option>`)}</select></label>
        <span class="grow"></span>
        <button class="btn sm ghost end-f" onClick=${() => setShowSys(!showSys)}><${I} n="sliders-horizontal" />Settings</button>
        <button class="btn sm ghost end-f" aria-expanded=${String(showList)} disabled=${!saved.length} onClick=${() => setShowList(!showList)}>
          <${I} n="history" />${`Saved chats (${saved.length})`}</button>
        <button class="btn sm ghost end-f" aria-keyshortcuts=${key("n")} disabled=${busy || !msgs.length} onClick=${fresh}><${I} n="plus" />New chat</button>
      </div>
      ${showSys && html`<div class="sysbox">
        <textarea class="inp ta" rows="3" placeholder="Instructions the model follows for this chat (a system prompt), e.g. Answer briefly, in English."
        value=${cfg.system} onInput=${e => setCfg({ system: e.currentTarget.value })}></textarea></div>`}
      ${showList && html`<div class="chatlist">${saved.map(c => html`<div key=${c.id} class=${c.id === chat.id ? "on" : ""}>
        <button class="pick" disabled=${busy} onClick=${() => open(c.id)}>
          ${chatTitle(c) ? html`<b translate="no" dir="auto">${chatTitle(c)}</b>` : html`<b>Picture</b>`}
          <small>${ago(c.t)} · ${`${c.msgs.length} messages`}</small></button>
        <button class="btn sm icon ghost danger" title="Delete this chat" aria-label="Delete this chat" disabled=${busy} onClick=${() => drop(c.id)}>
          <${I} n="trash-2" /></button></div>`)}</div>`}
      <div class="convo" aria-live="polite">
        ${!S.models ? html`<div class="quiet">The chat server is stopped.
            <button class="btn sm" onClick=${() => ui.act("mode", "mode", { mode: "chat" }, modeConfirm(S, "chat") || { title: "Switch to Chat mode?",
              text: `This starts the chat server and loads ${S.settings?.default_model
                || "the default model"}, which takes up to a minute and a lot of memory.`, yes: "Switch" })}>Switch to Chat mode</button></div>`
          : !msgs.length && !live ? html`<div class="hello"><${I} n="message-square" s=${28} /><b>Ask ${mObj ? mname(mObj) : "the model"} anything</b>
            <small>Chats are saved in this browser only. Enter sends, Shift+Enter adds a line.</small></div>` : null}
        ${msgs.map(bubble)}
        ${live && html`<div class="msg assistant live">
          ${live.loading ? html`<div class="mstats">${`Loading ${nameOf(live.model)}…`}</div>` : html`
          ${live.think && html`<details class="think" open=${!live.text}><summary>Thinking…</summary>
            <div class="prose" translate="no" dir="auto">${live.think}</div></details>`}
          ${live.text ? html`<${Rich} text=${live.text} />` : !live.think && html`<div class="typing"><i></i><i></i><i></i></div>`}
          <div class="mstats">${live.n} tokens${live.tps ? ` · ${live.tps.toFixed(1)} tok/s` : ""}</div>`}</div>`}
        <div ref=${endRef}></div>
      </div>
      <form class="composer" onSubmit=${e => { e.preventDefault(); send(); }}
        onDragOver=${e => { if (mObj?.vision) e.preventDefault(); }} onDrop=${e => {
          if (mObj?.vision && e.dataTransfer?.files?.[0]) { e.preventDefault(); attach(e.dataTransfer.files[0]); }
        }}>
        ${pic && html`<span class="picchip"><img src=${pic.thumb} alt="Picture to send" />
          <button type="button" class="btn sm icon ghost" title="Remove the picture" aria-label="Remove the picture" onClick=${() => setPic(null)}>
          <${I} n="x" /></button></span>`}
        ${mObj?.vision && html`<button type="button" class="btn icon ghost" title="Add a picture" aria-label="Add a picture" disabled=${!ready || busy}
          onClick=${() => fileRef.current?.click()}><${I} n="image" /></button>
          <input ref=${fileRef} type="file" accept="image/*" hidden onChange=${e => { attach(e.currentTarget.files[0]); e.currentTarget.value = ""; }} />`}
        <textarea class="inp ta" rows="2" placeholder=${ready ? "Write a message…" : "Load a model to start"} disabled=${!ready} value=${input}
          onInput=${e => setInput(e.currentTarget.value)} onKeyDown=${e => {
            if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
          }}
          onPaste=${e => {
            const f = [...(e.clipboardData?.files || [])].find(x => x.type.startsWith("image/"));
            if (f && mObj?.vision) { e.preventDefault(); attach(f); }
          }} aria-label="Message"></textarea>
        ${busy ? html`<button type="button" class="btn danger" onClick=${() => ctrl.current?.abort()}><${I} n="square" />Stop</button>`
          : html`<button class="btn primary" disabled=${!ready || (!input.trim() && !pic)}><${I} n="arrow-right" />Send</button>`}
      </form>
    <//>
    <${Panel} id="c-speed" span=${12} title="Speed tests" icon="gauge"
      acts=${html`<button class="btn sm" disabled=${!ready || busy || ui.busy.has("speedtest")} onClick=${speed}>
        <${I} n="zap" />${ui.busy.has("speedtest") ? "Testing…" : `Test ${mObj ? mname(mObj) : ""}`}</button>`}>
      <p class="pnote">The same 300-token answer each time, so results compare across models and days. Run it while nothing else uses the GPU.</p>
      <${DataList} id="speed" label="Speed tests" items=${T} error=${terr} retry=${reloadT} sort="-when" size=${25} rowKey=${t => t.t} rowName=${t => t.name}
        empty="No speed tests yet." cols=${[
          { id: "name", label: "Model", main: true, get: t => t.name,
            cell: t => html`<${Name} b=${t.name} data small=${t.busy ? "while a video job ran" : null} />` },
          { id: "writing", label: "Writing", num: true, get: t => t.gen_tps, cell: t => html`${bar(Math.min(100, t.gen_tps))}${t.gen_tps} tok/s` },
          { id: "reading", label: "Reading", num: true, get: t => t.prompt_tps, cell: t => `${t.prompt_tps} tok/s` },
          { id: "draft", label: "Draft hits", num: true, hide: true, get: t => t.draft, cell: t => t.draft != null ? t.draft + "%" : "–" },
          { id: "when", label: "When", num: true, get: t => t.t, cell: t => html`<${When} t=${t.t} />` }]}
        filters=${[{ id: "model", label: "Model", get: t => t.name }]} />
    <//>
  </div>`;
}
