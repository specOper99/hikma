/* A language nobody speaks (browser-test.mjs runs it as "longer"): every phrase that the language files know, with accents, a
   third longer and between brackets. "Stop" becomes [Stóóp]. Text without brackets was never offered for translation, and
   text whose closing bracket cannot be seen does not fit. Real languages are longer than English by about that much, so what
   passes here has room for the next one too. The file is made in this test and takes the place of the French or Arabic one. */
import { readdirSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const LONG = { a: "áá", e: "éé", i: "íí", o: "óó", u: "úú", A: "ÁÁ", E: "ÉÉ", I: "ÍÍ", O: "ÓÓ", U: "ÚÚ" };
export const longer = (s) => "[" + s.split(/(\{\w+\})/).map((x, i) => i % 2 ? x : x.replace(/[aeiou]/gi, c => LONG[c])).join("") + "]";

/* Every phrase of every language file, so that one missing in a single file is no gap here */
async function phrases(dir) {
  const all = {};
  for (const f of readdirSync(dir).filter(f => f.endsWith(".js"))) for (const k of Object.keys((await import(pathToFileURL(resolve(dir, f)))).default)) all[k] = longer(k);
  return "export default " + JSON.stringify(all) + ";";
}

/* Runs in the page: text that was not translated, and text that cannot be seen whole. */
const LOOK = `(() => { const out = [], seen = (e) => e.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true });
  const where = (e) => { const p = e.closest(".panel, dialog, nav, header, aside"); return e.tagName.toLowerCase() + (e.className && e.className.baseVal === undefined ? "." + String(e.className).trim().split(/\\s+/).slice(0, 2).join(".") : "") + (p ? " in " + (p.id || p.className || p.tagName).toString().split(" ")[0] : ""); };
  const w = document.createTreeWalker(document.body, 4);
  for (let n = w.nextNode(); n; n = w.nextNode()) {
    const e = n.parentElement, t = n.data.trim();
    if (!t || !seen(e) || e.closest("script, style, pre, code, textarea, kbd, .sr, .stack thead, [translate=no]")) continue;
    if (/[A-Za-z]{3}/.test(t) && !/[\\[\\]]/.test(t) && !NAMES.test(t) && !ONE_WORD.test(t) && !DATE.test(t)) out.push("not translated: " + JSON.stringify(t.slice(0, 70)) + " (" + where(e) + ")");
    if (!t.includes("]") || e.closest(".sr, .stack thead")) continue;
    const r = document.createRange(); r.selectNodeContents(n);
    const box = r.getBoundingClientRect(); if (!box.width) continue;
    let clipped = false;
    for (let p = e; p && p !== document.body; p = p.parentElement) {
      const c = getComputedStyle(p), q = p.getBoundingClientRect(), hides = (v) => v === "hidden" || v === "clip";
      if (hides(c.overflowX) && (box.right > q.right + 1.5 || box.left < q.left - 1.5) || hides(c.overflowY) && box.bottom > q.bottom + 3) {
        clipped = true; if (!(p.title || e.title || e.closest("[title]"))) out.push("cut off: " + JSON.stringify(t.slice(0, 70)) + " (" + where(e) + ", by " + where(p) + ")"); break; }
      if (/auto|scroll/.test(c.overflowX)) { clipped = true; break; }
      if (p.matches("button, a, .btn, .chip, .tag") && (box.right > q.right + 1.5 || box.left < q.left - 1.5 || box.bottom > q.bottom + 3)) { out.push("runs out of its box: " + JSON.stringify(t.slice(0, 70)) + " (" + where(p) + ")"); break; }
    }
    if (!clipped && (box.right > innerWidth + 1.5 || box.left < -1.5)) out.push("runs off the screen: " + JSON.stringify(t.slice(0, 70)) + " (" + where(e) + ")");
  }
  return [...new Set(out)]; })()`;
/* what is the same in every language: one word with a digit, a dot, a slash or the like in it (a file, a model, an address), names and
   units, and dates, which the browser writes */
const ONE_WORD = /^[^\s]*[\d_./@:\\-][^\s]*$/, DATE = /^(?:\p{L}{2,9}\.?,? )?\d{1,2}(?: \p{L}{3,9}\.?|:\d\d)(?:[ ,]+(?:à )?[\d:]+)*$/u;
const NAMES = /^(?:[\W\d]*(?:GiB|MiB|KiB|kWh|RPM|tok\/s|MB\/s|Hikma|GPU|CPU|PID|GHz|Docker|ffmpeg|NVMe SSD|SATA SSD|hikma [a-z-]+|[a-z-]+ = [a-z]+|NPU|RAM|USB|API|ComfyUI|Open WebUI|Tailscale|Hugging Face|GitHub|ntfy|llama\.cpp)[\W\d]*)+$/;

/* The dialogs, where the longest sentences are: Customize, Actions, all pages, and a question before something is stopped.
   What opens each is a fixed selector without quotes: it goes into the page's code as it is. */
const DIALOGS = [["Customize", "header .btn.icon.ghost"], ["Actions", ".cmdk"], ["More", ".navmore"], ["a question", "#p-services .btn.danger"]];

export function longerTests({ send, evaluate, until, fail, open, visit, SIZES, PAGES, onEvent }) {
  return async function longerWords(dir) {
    const file = Buffer.from(await phrases(dir)).toString("base64"), found = new Map();
    onEvent("Fetch.requestPaused", (p) => send("Fetch.fulfillRequest", { requestId: p.requestId, responseCode: 200, body: file,
      responseHeaders: [{ name: "Content-Type", value: "text/javascript; charset=utf-8" }, { name: "Cache-Control", value: "no-store" }] }));
    await send("Fetch.enable", { patterns: [{ urlPattern: "*/i18n/fr.js*" }, { urlPattern: "*/i18n/ar.js*" }] });
    const look = LOOK.replace("NAMES.test", `${NAMES}.test`).replace("ONE_WORD.test", `${ONE_WORD}.test`).replace("DATE.test", `${DATE}.test`);
    const views = [["fr", SIZES[0]], ["fr", SIZES[1]], ["ar", SIZES[1]]], some = process.env.HIKMA_VIEWS;  // HIKMA_VIEWS=0 or 1,2: some of them
    let visits = 0;
    for (const [lang, size] of views.filter((_, i) => !some || some.includes(i))) {
      const note = async (at) => {
        for (const f of await evaluate(look)) found.set(f, [...(found.get(f) || []), `${at} ${size.name}${lang === "ar" ? " right-to-left" : ""}`]);
      };
      await open({ lang, scheme: "dark" }, size);
      await until(`document.querySelector("nav, aside").innerText.includes("[")`, "the made-up language");
      for (const page of PAGES) { await visit(page, `longer ${lang} ${size.name} ${page}`); visits++; await note(page); }
      await visit("overview", `longer ${lang} ${size.name} dialogs`);
      for (const [name, opener] of DIALOGS) {
        if (!await evaluate(`(() => { const b = document.querySelector("${opener}"); if (!b?.checkVisibility()) return false; b.click(); return true; })()`)) continue;
        await until(`document.querySelector("dialog[open]")`, `${name} in the made-up language`);
        await note(name);
        await evaluate(`document.querySelector("dialog[open]").dispatchEvent(new Event("cancel", { cancelable: true })), document.querySelector("dialog[open]")?.close()`);
        await until(`!document.querySelector("dialog[open]")`, `${name} closes`);
      }
    }
    await send("Fetch.disable");
    for (const [f, at] of found) fail(at.slice(0, 2).join(", ") + (at.length > 2 ? ` and ${at.length - 2} more` : ""), f);
    return visits;
  };
}
