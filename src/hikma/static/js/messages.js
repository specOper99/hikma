/* Hikma dashboard · messages.js: what the dashboard answers, shown where you acted.

   say(text | answer, bad) puts a message at the bottom of the dialog or panel whose button was pressed last. If that is
   no longer on the page (a dialog that closed), it goes to the panel behind it, else to the strip at the foot of the page.
   A success leaves by itself, later if it offers Undo, and never while the pointer or the focus is on it. A problem stays
   until it is closed: it says what failed, what to do next, and links to the page where that is done. */
import { html, useEffect, useRef, useState } from "./preact.js";
import { I, PAGES, api, now, pageOf } from "./lib.js";

const STAY = 8000, STAY_UNDO = 20000, MOST = 3;
let items = [], pressed = [], button = null;
const places = new Map(), heard = new Set();  // the places on the page now; who draws messages
const tell = () => { for (const f of heard) f({}); };
const seat = (m) => m.at.find(id => places.has(id)) || "page";

/* where the last press was, the innermost place first. A question ("Are you sure?") is not a place: its answer closes it. */
export function follow(e) {
  if (e.type === "keydown" && !["Enter", " "].includes(e.key)) return;
  const at = [];
  for (let el = e.target.closest?.("[data-says]"); el; el = el.parentElement?.closest("[data-says]")) at.push(el.dataset.says);
  if (e.target.closest?.("dialog.asks, .says")) return;
  if (e.target.closest?.("dialog.palette")) { pressed = []; button = null; return; }  // the search of actions belongs to no part of the page
  button = e.target.closest?.("button");
  /* what a dialog says when it has closed belongs to the panel it was opened from */
  pressed = e.target.closest?.("dialog") ? [...at, ...pressed.filter(x => !at.includes(x))] : at;
}
export const here = () => ({ at: pressed, button });

export function drop(id) { items = items.filter(m => m.id !== id); tell(); }
export function say(what, bad, place = here()) {
  const d = typeof what === "object" && what ? what : { ok: !bad, message: what, error: what };
  const m = { id: Math.random(), bad: bad ?? !d.ok, text: String((d.ok ? d.message : d.error) ?? (d.ok ? "Done" : "Failed")), hint: d.ok ? "" : d.hint,
    page: d.ok ? null : d.page, undo: d.undo, wait: d.wait, at: place.at, t: Date.now() };
  /* at one place: one success at a time, the same problem once, and never a wall of them */
  const same = (x) => seat(x) === seat(m);
  items = items.filter(x => !same(x) || (m.bad ? x.text !== m.text && !x.wait : x.bad || x.undo && !m.wait));
  items = [...items.filter(x => !same(x)), ...items.filter(same).slice(1 - MOST), m];
  tell();
  return m.id;
}
/* another page: what was said on the one before is behind you, except what can still be undone */
export function pageTurned() { items = items.filter(m => m.undo || Date.now() - m.t < 1500); tell(); }

/* Something that takes long says so: the button pressed spins after a second, and after three the message counts along.
   `text` is what is being done ("Loading Qalam 32B"). Returns a function that ends it. */
export function busyHere(text, place = here()) {
  let line = null;
  const b = place.button;
  const spin = setTimeout(() => b?.setAttribute("aria-busy", "true"), 1000);
  const count = setTimeout(() => { line = say({ ok: true, message: text || "Working on it", wait: now() - 3 }, false, place); }, 3000);
  return () => { clearTimeout(spin); clearTimeout(count); b?.removeAttribute("aria-busy"); if (line) drop(line); };
}

async function undo(m) {
  drop(m.id);
  const place = { at: m.at }, done = busyHere("", place);
  const d = await api("undo", { id: m.undo }).catch(() => LOST);
  done();
  say(d, undefined, place);
  dispatchEvent(new Event("hikma-changed"));  // every list on the page asks again
}
export const LOST = { ok: false, error: "Could not reach the server.", hint: "Check that this device is online and Hikma runs, then try again." };

function Message({ m }) {
  const rest = useRef(false);
  const [, tick] = useState(0);
  useEffect(() => {
    if (m.wait) { const t = setInterval(() => tick(x => x + 1), 1000); return () => clearInterval(t); }
    if (m.bad) return;
    let left = m.undo ? STAY_UNDO : STAY;
    const t = setInterval(() => { if (!rest.current && !document.hidden && (left -= 500) <= 0) drop(m.id); }, 500);
    return () => clearInterval(t);
  }, []);
  const hold = (v) => () => { rest.current = v; };
  const to = m.page && m.page !== pageOf(location.hash) && PAGES.find(p => p[0] === m.page);
  return html`<div class=${"say " + (m.bad ? "bad" : m.wait ? "wait" : "ok")} role=${m.bad ? "alert" : "status"} onPointerEnter=${hold(true)}
    onPointerLeave=${hold(false)} onFocusIn=${hold(true)} onFocusOut=${hold(false)}>
    ${m.wait ? html`<span class="spin" aria-hidden="true"></span>` : html`<${I} n=${m.bad ? "triangle-alert" : "circle-check"} />`}
    <div class="say-b"><div class="say-t"><p>${m.text}</p>${m.hint && html`<p class="muted">${m.hint}</p>`}</div>
    ${m.wait && html`<span class="num muted" aria-hidden="true">${`${Math.round(now() - m.wait)} s`}</span>`}
    ${to && html`<a class="btn sm" href=${"#" + to[0]} onClick=${() => drop(m.id)}><${I} n=${to[2]} />${to[1]}</a>`}
    ${m.undo && html`<button class="btn sm" onClick=${() => undo(m)}><${I} n="undo-2" />Undo</button>`}</div>
    ${!m.wait && html`<button class="btn sm icon ghost" aria-label="Close this message" onClick=${() => drop(m.id)}><${I} n="x" /></button>`}</div>`;
}

/* the messages of one place: put <Says at="…" /> last in it, and data-says="…" on it */
export function Says({ at }) {
  const [, draw] = useState(null);
  useEffect(() => {
    heard.add(draw); if (at !== "page") places.set(at, (places.get(at) || 0) + 1);
    tell();
    return () => {
      heard.delete(draw);
      if (at !== "page") { places.get(at) > 1 ? places.set(at, places.get(at) - 1) : places.delete(at); }
      setTimeout(tell, 0);
    };
  }, [at]);
  const mine = items.filter(m => seat(m) === at);
  return mine.length ? html`<div class="says">${mine.map(m => html`<${Message} key=${m.id} m=${m} />`)}</div>` : null;
}

/* While something is on its way: nothing for a second, then a spinner, then how long it has been. A failure can be tried again. */
export function Wait({ err, again, text, cls = "pagemsg" }) {
  const [s, setS] = useState(0);
  useEffect(() => { const t = setInterval(() => setS(x => x + 1), 1000); return () => clearInterval(t); }, []);
  if (err) return html`<div class=${cls + " waits"} role="alert"><p><b>Could not load this.</b> <span>${err}</span></p>
    ${again && html`<button class="btn sm" onClick=${again}><${I} n="rotate-cw" />Try again</button>`}</div>`;
  return html`<div class=${cls + " waits"} role="status">${s >= 1 && html`<span class="spin" aria-hidden="true"></span><span>${text || "Loading…"}</span>`}
    ${s >= 3 && html`<span class="num" aria-hidden="true">${`${s} s`}</span>`}${s >= 10 && html`<p>This takes longer than usual.</p>`}</div>`;
}

/* A component whose code is fetched when it is first drawn: later(how to import it, "Name"). ahead() fetches all of
   them while the browser has nothing to do, so a page opens at once and is as old as the rest of what is loaded. */
const parts = [];
export function later(get, name) {
  let C = null;
  parts.push(() => get().then(m => { C = m[name]; }));
  const load = parts.at(-1);
  return function Later(props) {
    const [err, setErr] = useState(null), [, draw] = useState(0);
    const again = () => { setErr(null); load().then(() => draw(x => x + 1), e => setErr(e.message)); };
    useEffect(() => { if (!C) again(); }, []);
    return C ? html`<${C} ...${props} />` : html`<${Wait} err=${err} again=${again} />`;
  };
}
export const ahead = () => (globalThis.requestIdleCallback || setTimeout)(() => parts.forEach(p => p().catch(() => {})));
