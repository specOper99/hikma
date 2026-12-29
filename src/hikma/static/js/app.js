/* Hikma dashboard · app.js */
import { html, render, useState, useEffect, useRef, useMemo, useCallback } from "./preact.js";
import { buildActions } from "./actions.js";
import { initLang, lang, setOwn } from "./i18n.js";
import { Confirm, Guard, Logs, Mark, Media, Modal, have, layout } from "./components.js";
import { I, PAGES, api, cap, loadPrefs, modeConfirm, single, now, pageOf, pagesFor, panelsFor, savePrefs, theme } from "./lib.js";
import { Activity, Alerts, Attention, Console, Help, Jobs, Models, Network, Now, Services, Storage, Trends, activityLine } from "./overview.js";
import { LOST, Says, ahead, busyHere, follow, here, later, say, pageTurned } from "./messages.js";
import { Palette, Sheet } from "./palette.js";
import { CutOff } from "./pages/power.js";
import { Bell, GO_KEYS, Running, Shortcuts, pageKeys, pressKey } from "./shell.js";

/* the code of a page is fetched when it is first opened, or before that while nothing else goes on */
const admin = () => import("./pages/admin.js"), health = () => import("./pages/health.js"), ops = () => import("./pages/ops.js");
const PAGE_VIEWS = { models: later(admin, "ModelsPage"), system: later(admin, "SystemPage"), processes: later(ops, "ProcessesPage"),
  hardware: later(ops, "HardwarePage"), logs: later(ops, "LogsPage"), schedule: later(ops, "SchedulePage"), health: later(health, "HealthPage"),
  activity: later(health, "ActivityPage"), chat: later(() => import("./pages/chat.js"), "ChatPage"),
  create: later(() => import("./pages/create.js"), "CreatePage"), gallery: later(() => import("./pages/gallery.js"), "GalleryPage"),
  stats: later(() => import("./pages/stats.js"), "StatsPage"), tools: later(() => import("./pages/tools.js"), "ToolsPage"),
  now: later(() => import("./pages/now.js"), "NowPage") };
const Viewer = later(() => import("./pages/gallery.js"), "Viewer"), TranslateReview = later(() => import("./pages/translate.js"), "TranslateReview");

/* ---------------- app ---------------- */
export function App() {
  const [S, setS] = useState(null), [H, setH] = useState(null), [ok, setOk] = useState(0), [, tick] = useState(0);
  const [prefs, setPrefs] = useState(loadPrefs), [busy, setBusy] = useState(new Set());
  const [toasts, setToasts] = useState([]), [ask, setAsk] = useState(null), [logs, setLogs] = useState(null), [media, setMedia] = useState(null);
  const [palette, setPalette] = useState(false), [sheet, setSheet] = useState(false), [stamp, setStamp] = useState(0);
  const [media2, setMedia2] = useState(null), [keysHelp, setKeysHelp] = useState(false), [more, setMore] = useState(false),
    [review, setReview] = useState(false);
  const lastEvent = useRef(null), prefsRef = useRef(prefs);
  const viewOf = () => pageOf(location.hash);
  const [view, setView] = useState(viewOf);
  useEffect(() => {
    let was = viewOf();
    const f = () => { const v = viewOf(); setView(v); if (v !== was) { scrollTo(0, 0); pageTurned(); } was = v; };
    addEventListener("hashchange", f); return () => removeEventListener("hashchange", f);
  }, []);
  useEffect(() => {
    setTimeout(() => document.querySelector('.sidenav [aria-current="page"]')?.scrollIntoView({ block: "nearest", inline: "nearest" }), 50);
  }, [view, !!S]);
  /* the names of the owner's tools in the chosen language, from the settings */
  const tools = S?.tools?.n;
  useEffect(() => { if (tools && lang() !== "en") api("tool-words?lang=" + lang()).then(r => setOwn(r)).catch(() => {}); }, [tools]);
  prefsRef.current = prefs; single.on = prefs.keys !== false;

  /* toasts are only for what happened elsewhere; what you did yourself is answered where you did it (messages.js) */
  const toast = useCallback((msg, err) => {
    const id = Math.random();
    setToasts(t => [...t, { id, msg, err }]);
    setTimeout(() => setToasts(t => t.filter(x => x.id !== id)), 8000);
  }, []);
  const refresh = useCallback(async () => {
    try {
      const first = globalThis.hikmaFirst; globalThis.hikmaFirst = null;  // asked for by first.js
      if (first) {
        const s = await first.status, g = first.glance && await Promise.race([first.glance.catch(() => null), new Promise(f => setTimeout(f, 500))]);
        if (g) have("glance", g);
        setS(s);
      } else { const r = await fetch("/api/status", { cache: "no-store" }); if (!r.ok) throw 0; setS(await r.json()); }
      setOk(Date.now());
    } catch (e) { tick(x => x + 1); }
  }, []);
  const refreshHistory = useCallback(async () => {
    try { setH((await api("history?range=" + prefsRef.current.range)).data); } catch (e) {}
  }, []);
  /* The theme goes with the login: a change here is sent to the server a moment later, and one made on another device
     arrives with the status (me.theme_at says when it was saved). A device with a theme of its own does neither. */
  const themeAt = useRef(theme.fromPage()?.at || 0), sending = useRef(null), changes = useRef(0);  // changes: made here, counted
  const sendTheme = useCallback(() => {
    clearTimeout(sending.current);
    const mine = sending.current = setTimeout(async () => {
      try {
        const d = await api("prefs", { theme: theme.only(prefsRef.current) });
        if (d.at) themeAt.current = d.at;
      } catch (e) { /* it stays in this browser, and the next change tries again */ }
      if (sending.current === mine) sending.current = null;  // unless another change waits already
    }, 400);
  }, []);
  const setPref = useCallback((patch) => {
    const n = { ...prefsRef.current, ...patch };
    prefsRef.current = n; savePrefs(n); setPrefs(n);
    if (!Object.keys(theme.only(patch)).length) return;
    changes.current++;
    if (!n.ownTheme) sendTheme();
  }, []);
  const takeTheme = useCallback(async () => {
    const before = changes.current, d = await api("prefs").catch(() => null);
    if (changes.current !== before) return true;  // changed here while the answer was on its way: this change is the newer one
    if (!d || !d.theme) return false;
    themeAt.current = d.at;
    const n = { ...prefsRef.current, ...theme.DEFAULTS, ...theme.only(d.theme) };
    prefsRef.current = n; savePrefs(n); setPrefs(n);
    return true;
  }, []);
  useEffect(() => { if (S?.me?.theme_at > themeAt.current && !prefsRef.current.ownTheme && !sending.current) takeTheme(); }, [S]);

  const look = JSON.stringify(theme.only(prefs));
  useEffect(() => { theme.apply(prefs); setStamp(s => s + 1); dispatchEvent(new Event("hikma-theme")); }, [look]);
  useEffect(() => { refreshHistory(); }, [prefs.range]);
  useEffect(() => {
    const device = ["(prefers-color-scheme: dark)", "(prefers-contrast: more)"].map(q => matchMedia(q));
    const f = () => { theme.apply(prefsRef.current); setStamp(s => s + 1); dispatchEvent(new Event("hikma-theme")); };
    device.forEach(mq => mq.addEventListener("change", f));
    refresh();
    const a = setInterval(() => { if (!document.hidden) refresh(); }, 4000);
    const b = setInterval(() => { if (!document.hidden) refreshHistory(); }, 20000);
    const vis = () => { if (!document.hidden) { refresh(); refreshHistory(); } };
    document.addEventListener("visibilitychange", vis);
    const keys = (e) => {
      const typing = /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName || "");
      const search = () => { e.preventDefault(); setPalette(true); };
      if (e.key === "k" && (e.ctrlKey || e.metaKey)) return search();
      if (!single.on || typing || e.ctrlKey || e.metaKey || e.altKey || document.querySelector("dialog[open]")) return;
      if (e.key === "/") return search();
      if (e.key === "?") { e.preventDefault(); setKeysHelp(true); return; }
      if (e.key === "g") { keys.g = Date.now(); return; }
      if (keys.g && Date.now() - keys.g < 1500 && GO_KEYS[e.key]) { e.preventDefault(); location.hash = "#" + GO_KEYS[e.key]; }
      else if (!e.repeat) {
        const b = pageKeys()[e.key];
        if (b) { e.preventDefault(); pressKey(b); }
      }
      keys.g = 0;
    };
    addEventListener("keydown", keys);
    for (const what of ["pointerdown", "keydown", "click"]) addEventListener(what, follow, true);
    addEventListener("hikma-changed", refresh);
    return () => {
      clearInterval(a); clearInterval(b); document.removeEventListener("visibilitychange", vis);
      removeEventListener("keydown", keys); device.forEach(mq => mq.removeEventListener("change", f));
    };
  }, []);

  // toasts and desktop notifications for jobs that ended; a problem has its line at the top of every page and in the notifications
  useEffect(() => {
    if (!S) return;
    const evs = S.events || [], newest = evs[0]?.t ?? 0;
    if (lastEvent.current != null) for (const e of evs.filter(e => e.t > lastEvent.current).reverse()) {
      if (!["job_done", "job_failed", "alert"].includes(e.kind)) continue;
      if (e.kind !== "alert") toast(e.text, e.kind !== "job_done");
      if (prefsRef.current.notify && "Notification" in window && Notification.permission === "granted")
        new Notification("Hikma", { body: e.text, icon: "/icon.svg", tag: "hikma-" + e.t });
    }
    lastEvent.current = Math.max(lastEvent.current ?? 0, newest);
  }, [S]);

  const act = useCallback(async (key, path, body, confirmSpec) => {
    const place = here();  // before a question is asked: its dialog is not where you acted
    if (confirmSpec) {
      const go = await new Promise(res => setAsk({ ...confirmSpec, res }));
      if (!go) return;
      if (go === "alt") body = { ...(body || {}), ...confirmSpec.alt.body };  // the dialog's second button: the same action, done the other way
    }
    const working = (on) => setBusy(b => { const n = new Set(b); on ? n.add(key) : n.delete(key); return n; });
    const send = async (more) => {
      working(true);
      const done = busyHere(confirmSpec?.busy, place), d = await api(path, { ...body, ...more }).catch(() => LOST);
      done(); working(false);
      return d;
    };
    const anyway = (title, text, yes) => new Promise(res => setAsk({ title, text, yes, danger: true, res }));
    let d = await send();
    if (!d.ok && path === "model" && body.action === "load" && /force/.test(d.error || "")) {
      const why = d.error.replace(/\s*Use --force.*$/, "");
      if (!await anyway("Not enough free memory", why + " Loading anyway can freeze the computer.", "Load anyway")) return refresh();
      d = await send({ force: true });
    }
    if (!d.ok && (d.booked || d.in_use)) {  // somebody has the GPU, or the chat model is answering: ask, then do it "anyway"
      const why = (d.error || "").replace(/\s*(Wait[^.]*|Only its holder ends that), or add --over.*$/, "");
      if (!await anyway(d.booked ? "The GPU is booked" : "The chat model is answering", why, "Do it anyway")) return refresh();
      d = await send({ over: true });
    }
    say(d, undefined, place);
    refresh();
  }, []);
  /* Video mode keeps the chat model when video jobs fit beside it: say which it will be, and offer the other */
  const videoMode = async () => {
    const p = await api("mode-plan").catch(() => null);
    // no plan (an error, or a dashboard from before this question): ask as before, it may unload
    if (!p || typeof p.unload !== "boolean") return act("mode", "mode", { mode: "video" }, modeConfirm(S, "video"));
    if (!p.model) return act("mode", "mode", { mode: "video" });
    return act("mode", "mode", { mode: "video" }, p.unload
      ? { title: "Switch to Video mode?", text: p.text, more: "The next chat message loads a model again (about 30 s).", yes: "Switch" }
      : { title: "Switch to Video mode?", text: p.text, yes: "Keep it loaded", alt: { label: "Unload anyway", body: { unload: true } } });
  };
  const ui = { view: prefs.view, videoMode, act, busy, setMedia2, ask: (c) => new Promise(res => setAsk({ ...c, res })), say, setPref, setMedia, setPalette, setSheet,
    setReview, openLogs: setLogs,
    togglePin: (id) => setPref({ pins: prefsRef.current.pins.includes(id) ? prefsRef.current.pins.filter(x => x !== id) : [...prefsRef.current.pins, id] }),
    ownTheme: async (on) => { setPref({ ownTheme: on }); if (!on && !await takeTheme()) sendTheme(); },
    toggleScheme: () => setPref({ scheme: document.documentElement.dataset.scheme === "dark" ? "light" : "dark" }) };

  const actions = useMemo(() => S ? buildActions(S, ui) : [], [S, busy, prefs.view]);
  const fresh = Date.now() - ok < 12000;

  if (!S) return html`<div id="boot">${ok === 0 && Date.now() - performance.timeOrigin > 8000 ? "Can't reach the server." : "Connecting…"}</div>`;
  const panels = { attention: Attention, console: Console, now: Now, trends: Trends, jobs: Jobs, models: Models, services: Services, activity: Activity, network: Network,
    alerts: Alerts, storage: Storage, help: Help };
  return html`
    <header class="top"><div class="top-in">
      <div class="brand"><${Mark} /><div>
        <b>Hikma${S.me && S.me.role !== "admin" ? html` <span class="rolechip" title=${"Signed in as " + S.me.who}>${S.me.role}</span>` : ""}</b>
        <small>${activityLine(S) || [S.mode ? cap(S.mode) + " mode" : "Mixed", S.host].filter(Boolean).join(" · ")}</small></div></div>
      <nav class="pins" aria-label="Pinned actions">
        ${prefs.pins.map(id => actions.find(a => a.id === id)).filter(Boolean).map(a => html`<button class="pin ${a.on ? "on" : ""}" key=${a.id}
          disabled=${a.disabled}
            title=${a.title} onClick=${a.run}><${I} n=${a.icon} />${a.short ? a.title : a.title.replace(/ mode$/, "")}</button>`)}
      </nav>
      <button class="cmdk" onClick=${() => setPalette(true)} aria-label="Actions"
        aria-keyshortcuts=${prefs.keys === false ? "Control+K" : "/"}><${I} n="search" /><span class="lab">Actions</span>
        <kbd aria-hidden="true">${prefs.keys === false ? "Ctrl K" : "/"}</kbd></button>
      <button class="btn icon ghost" aria-label="Customize dashboard" title="Customize" onClick=${() => setSheet(true)}><${I} n="sliders-horizontal" /></button>
      <${Bell} S=${S} />
      <span class="live" role="status"><span class="led ${fresh ? "ok" : "bad"}"></span><span class="lab">${fresh ? "live" : "offline"}</span></span>
    </div></header>
    <nav class=${"sidenav" + (prefs.navSmall ? " small" : "")} aria-label="Pages">
      ${pagesFor(S, prefs.view).map(([v, t, ic, grp], i, list) => {
        const badge = v === "models" && (S.tasks || []).some(x => x.status === "running" && x.kind === "download") ? "dot"
          : v === "system" && (S.tasks || []).some(x => x.status === "running" && x.kind === "updates") ? "dot"
          : v === "tools" && (S.tools?.running || []).length ? "dot" : null;
        const head = i > 0 && list[i - 1][3] !== grp ? html`<div class="navgrp" key=${"g" + grp}>${grp}</div>` : null;
        return html`${head}<a href=${"#" + v} key=${v} class=${grp === "Use" ? "primary" : ""} title=${t} aria-current=${view === v ? "page" : null}>
          <${I} n=${ic} /><span>${t}</span>${badge && html`<i class="dot"></i>`}</a>`;
      })}
      <button class="navmore" aria-label="More pages" aria-haspopup="dialog" aria-current=${PAGES.find(p => p[0] === view)?.[3] !== "Use" ? "page" : null}
        onClick=${() => setMore(true)}>
        <${I} n="layout-dashboard" /><span>More</span>${(S.tasks || []).some(x => x.status === "running") && html`<i class="dot"></i>`}</button>
      <span class="grow"></span>
      ${prefs.view === "simple" && html`<button class="navsize" onClick=${() => setPref({ view: "full" })} title="Show all pages"
        aria-label=${prefs.navSmall ? "Show all pages" : null}><${I} n="layout-grid" /><span>Show all pages</span></button>`}
      <button class="navsize" onClick=${() => setPref({ navSmall: !prefs.navSmall })} aria-label=${prefs.navSmall ? "Show page names" : null}
        title=${prefs.navSmall ? "Show page names" : "Hide page names"}>
        <${I} n=${prefs.navSmall ? "chevron-right" : "arrow-left"} /><span>Collapse</span></button>
    </nav>
    <main class=${prefs.navSmall ? "nav-small" : ""}>
      ${(S.alerts || []).length > 0 && html`<div class="alerts" aria-live="polite">
        ${S.alerts.map(a => html`<div class="alert ${a.level}" key=${a.key || a.text}>
        <${I} n="triangle-alert" /><span>${a.text}</span>
        ${a.key && html`<button class="btn sm ghost" title="No phone alerts for this for 4 hours"
          onClick=${() => act("mute", "mute", { key: a.key, hours: 4 })}><${I} n="bell-off" />Mute 4 h</button>`}
        ${a.action === "video" && html`<button class="btn sm"
          onClick=${() => act("mode", "mode", { mode: "video", unload: true }, modeConfirm(S, "video"))}>Unload the chat model</button>`}
        ${a.service && html`<button class="btn sm" onClick=${() => setLogs(a.service)}>Logs</button>`}</div>`)}</div>`}
      <${Running} S=${S} view=${view} />
      <${CutOff} S=${S} ui=${ui} />
      ${S.demo && html`<div class="alerts"><div class="alert" role="note"><${I} n="info" />
        <span>${S.static ? "This is the demo in your browser: the machine, its models and its jobs are made up, and buttons only answer with a message."
        : "This is the demo: the machine, its models and its jobs are made up, and the buttons change nothing real."}</span></div></div>`}
      ${PAGE_VIEWS[view]
        ? html`<${Guard} key=${view} name=${PAGES.find(p => p[0] === view)[1]}><${PAGE_VIEWS[view]} S=${S} ui=${ui} /><//>` : html`<h1 class="sr">Overview</h1>
          <div class="grid">${layout(panelsFor(prefs)).map(block => {
        const one = (p) => {
          const C = panels[p.id];
          return html`<${Guard} key=${p.id} name=${p.id}><${C} S=${S} H=${H} ui=${ui} prefs=${prefs} span=${p.span} stamp=${stamp} /><//>`;
        };
        return block.duo ? html`<div class="duo" key=${block.key}>
          ${[0, 1].map(c => html`<div class="col">${block.duo.filter((_, i) => i % 2 === c).map(one)}</div>`)}</div>` : one(block);
      })}</div>`}
    </main>
    <div class="toasts"><${Says} at="page" />
      ${toasts.map(t => html`<div class="toast ${t.err ? "err" : ""}" role="status" key=${t.id}><${I} n=${t.err ? "triangle-alert" : "check"} />
      <span>${t.msg}</span></div>`)}</div>
    ${palette && html`<${Palette} actions=${actions} prefs=${prefs} ui=${ui} onClose=${() => setPalette(false)} />`}
    ${sheet && html`<${Sheet} prefs=${prefs} ui=${ui} actions=${actions} onClose=${() => setSheet(false)} />`}
    ${logs && html`<${Logs} name=${logs} services=${S.services} onClose=${() => setLogs(null)} />`}
    ${review && html`<${TranslateReview} ui=${ui} onClose=${() => setReview(false)} />`}
    ${media && html`<${Media} o=${media} onClose=${() => setMedia(null)} />`}
    ${media2 && html`<${Viewer} it=${media2} ui=${ui} onClose=${() => setMedia2(null)} onChanged=${media2._reload} />`}
    ${keysHelp && html`<${Shortcuts} S=${S} ui=${ui} prefs=${prefs} onClose=${() => setKeysHelp(false)} />`}
    ${more && html`<${Modal} cls="sheet more" onClose=${() => setMore(false)} label="All pages">
      <div class="ph"><h2>All pages</h2><div class="acts"><button class="btn sm icon ghost" aria-label="Close" onClick=${() => setMore(false)}>
        <${I} n="x" /></button></div></div>
      ${(prefs.view === "simple" ? ["Use"] : ["Use", "Manage", "Watch"]).map(g => html`<div class="moregrp" key=${g}><div class="navgrp">${g}</div><div class="moregrid">
        ${pagesFor(S, prefs.view).filter(p => p[3] === g).map(([v, t, ic]) => html`<a href=${"#" + v} key=${v} aria-current=${view === v ? "page" : null}
          onClick=${() => setMore(false)}><${I} n=${ic} s=${20} /><span>${t}</span></a>`)}</div></div>`)}
      ${prefs.view === "simple" && html`<div class="moregrp"><button class="btn" onClick=${() => setPref({ view: "full" })}>
        <${I} n="layout-grid" />Show all pages</button></div>`}
    <//>`}
    ${ask && html`<${Confirm} c=${ask} onDone=${(v) => { ask.res(v); setAsk(null); }} />`}
  `;
}

await initLang(loadPrefs().lang);
render(html`<${App} />`, document.getElementById("app"));
setTimeout(ahead, 1500);
