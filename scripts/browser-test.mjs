#!/usr/bin/env node
/* Opens every page of the dashboard in a real browser, against the demo (made-up data), and fails on any
   script error, failed request, sideways scrolling or empty page. English and Arabic, desktop and phone.
   It also presses the main buttons: chat, model settings, Create, and a mode switch.

     node scripts/browser-test.mjs                 run the checks
     node scripts/browser-test.mjs --only lists    one part: pages, languages, buttons, tools, answers, chains, lists, access, theme, large, rules, shell, narrow or longer (each on ports of its own, so they can run together)
     node scripts/browser-test.mjs --only access   can everyone use every page? With AXE=<path of axe.min.js> also axe's checks (CI has them)
     node scripts/browser-test.mjs --shots <dir>   also save the README screenshots there
     node scripts/browser-test.mjs --site <url>    check a built browser demo (scripts/build-demo-site.py) at that address

   Needs only Node 22+, Python and Chrome or Chromium (set CHROME to its path if it is not found).
   Nothing is installed: the browser is driven over its DevTools socket. */
import { spawn, spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { longerTests } from "./browser-longer.mjs";
import { rulesTests } from "./browser-rules.mjs";
import { quoted, themeTests } from "./browser-theme.mjs";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const shotsDir = args.includes("--shots") ? args[args.indexOf("--shots") + 1] : null;
const site = args.includes("--site") ? args[args.indexOf("--site") + 1].replace(/\/$/, "") : null;  // a static demo: no server of ours
const only = args.includes("--only") ? args[args.indexOf("--only") + 1] : null, PARTS = ["pages", "languages", "buttons", "tools", "answers", "chains", "lists", "access", "theme", "large", "rules", "shell", "narrow", "longer"], part = (p) => !only || only === p;
if (only && !PARTS.includes(only)) { console.error(`--only takes one of: ${PARTS.join(", ")}`); process.exit(2); }
const step = only ? PARTS.indexOf(only) * 100 + 100 : 0;
const PORT = +(process.env.HIKMA_DEMO_PORT || 8097 + step), CDP = +(process.env.HIKMA_CDP_PORT || 9334 + step);
const base = site || `http://127.0.0.1:${PORT}`;
const PAGES = ["overview", "chat", "create", "gallery", "tools", "now", "models", "schedule", "system", "health", "stats", "processes", "hardware", "logs", "activity", "setup", "access"];
const SIZES = [{ name: "desktop", w: 1280, h: 800, mobile: false }, { name: "phone", w: 390, h: 800, mobile: true }];
const RTL = ["ar", "ckb", "ur"];
/* English and Arabic get every page at both sizes; the other languages get every page at phone size, where long words overflow first */
const OTHER = readdirSync(join(root, "src/hikma/static/js/i18n")).filter(f => f.endsWith(".js")).map(f => f.replace(".js", "")).filter(l => l !== "ar");
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const chromePath = process.env.CHROME || ["google-chrome", "chromium", "chromium-browser"].find(c => spawnSync("which", [c]).status === 0);
if (!chromePath) { console.error("Chrome or Chromium was not found. Set CHROME to its path."); process.exit(2); }

const profile = mkdtempSync(join(tmpdir(), "hikma-browser-"));
const demo = site ? null : spawn(join(root, "bin/hikma"), ["demo", "--port", String(PORT)], { stdio: ["ignore", "ignore", "inherit"] });
const chrome = spawn(chromePath, ["--headless=new", `--remote-debugging-port=${CDP}`, `--user-data-dir=${profile}`, "--hide-scrollbars", "--no-first-run",
  "--disable-gpu", "--enable-unsafe-swiftshader", ...(process.env.CI ? ["--no-sandbox"] : []), "about:blank"], { stdio: "ignore" });

let ws, id = 0;
const waiting = new Map(), errors = [], failures = [], events = new Map();
const send = (method, params = {}) => new Promise((res, rej) => { waiting.set(++id, [res, rej]); ws.send(JSON.stringify({ id, method, params })); });
const evaluate = async (expression) => {
  const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result?.value;
};
const until = async (expression, what, ms = 8000) => {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(150)) if (await evaluate(expression)) return true;
  failures.push(`timed out waiting for: ${what}`);
  return false;
};
const fail = (where, what) => failures.push(`${where}: ${what}`);
/* click the first visible button (or tab) whose text or label contains the words */
const click = async (words, scope = "document") => {
  const found = `(() => { const all = [...((${scope})?.querySelectorAll("button, [role=tab]") || [])];
  return all.find(b => b.offsetParent !== null && !b.disabled && ((b.innerText || "") + " " + (b.getAttribute("aria-label") || "")).includes(${quoted(words)})); })()`;
  /* a dialog or a list opened by the step before may not be on the page yet, and a dialog is there a moment before it opens */
  if (scope !== "document" && !await until(`!!${found}`, `the "${words}" button`, 5000)) return false;
  return evaluate(`(() => { const b = ${found}; if (b) b.click(); return !!b; })()`);
};
const type = (selector, text) => evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return false;
  Object.getOwnPropertyDescriptor(el.constructor.prototype, "value").set.call(el, ${JSON.stringify(text)});
  el.dispatchEvent(new Event("input", { bubbles: true })); return true; })()`);
const status = async () => (await fetch(base + "/api/status")).json();

async function open(prefs, size) {
  await send("Emulation.setDeviceMetricsOverride", { width: size.w, height: size.h, deviceScaleFactor: size.mobile ? 2 : 1.5, mobile: size.mobile });
  await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  if (site) {  // the first page starts the service worker and then opens the dashboard by itself
    await send("Page.navigate", { url: base + "/index.html" });
    await until(`location.pathname.endsWith("/app.html") && !!document.querySelector("main .panel")`, "the browser demo to start", 20000);
    await evaluate(`localStorage.setItem("hikma.prefs", ${JSON.stringify(JSON.stringify(prefs))})`);
    await send("Page.navigate", { url: base + "/app.html?" + Date.now() + "#overview" });
  } else {
    await send("Page.navigate", { url: base + "/api/help" });
    await sleep(300);
    await evaluate(`localStorage.setItem("hikma.prefs", ${JSON.stringify(JSON.stringify(prefs))})`);
    await send("Page.navigate", { url: base + "/#overview" });
  }
  await until(`!!document.querySelector("main .panel")`, "the Overview page");
}

async function visit(page, where) {
  errors.length = 0;
  await evaluate(`location.hash = "#${page}"`);
  await until(`(() => { const m = document.querySelector("main"); return m && m.innerText.trim().length > 30 && !m.querySelector(".pagemsg"); })()`, `${where}: content`);
  await sleep(500);
  const seen = await evaluate(`({ over: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    hidden: [...document.querySelectorAll("main .panel, main .dl")].filter(e => e.offsetParent && ["hidden", "clip"].includes(getComputedStyle(e).overflowX) && e.scrollWidth > e.clientWidth + 1)
      .map(e => (e.querySelector("h2, h3") || e).innerText.trim().slice(0, 40).replace(/\\s+/g, " ") + " by " + (e.scrollWidth - e.clientWidth) + "px"),
    heading: (document.querySelector("main h1, main h2") || {}).innerText || "", bad: [...document.querySelectorAll("main .bad-t")].map(e => e.innerText).join(" | ") })`);
  if (seen.over > 1) fail(where, `the page scrolls sideways by ${seen.over}px`);
  if (seen.hidden.length) fail(where, `a panel cuts off what is in it: ${seen.hidden.join(", ")}`);
  if (!seen.heading.trim()) fail(where, "no heading");
  if (seen.bad) fail(where, `an error is shown: ${seen.bad.slice(0, 160)}`);
  for (const e of errors) fail(where, e);
}

async function pressTheButtons() {
  const where = "buttons";
  await open({ lang: "en", scheme: "dark" }, SIZES[0]);
  errors.length = 0;

  await evaluate(`location.hash = "#chat"`);
  await until(`!!document.querySelector("main textarea.ta:not([disabled])")`, "the chat box");
  await type("main textarea.ta:not([disabled])", "Hello");
  await evaluate(`document.querySelector("main textarea.ta:not([disabled])").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }))`);
  await until(`document.querySelector("main").innerText.includes("no model behind this answer")`, "the chat reply", 15000);
  if (await evaluate(`document.querySelector("main .msg.user .prose").getAttribute("translate")`) !== "no") fail(where, "what a person typed is not marked as text to leave untranslated");
  await until(`[...document.querySelectorAll("main .msg button")].some(b => b.innerText.includes("Ask another model"))`, "the finished answer", 15000);
  if (!await click("Ask another model")) fail(where, "no Ask another model button under the answer");
  await until(`!!document.querySelector("main .askother select")`, "the list of other models");
  await evaluate(`(() => { const s = document.querySelector("main .askother select"); if (!s) return; s.value = s.options[1].value; s.dispatchEvent(new Event("change", { bubbles: true })); })()`);
  await until(`document.querySelectorAll("main .alts .ans").length === 2`, "the second model's answer beside the first", 20000);
  if (!await click("New chat")) fail(where, "no New chat button");
  await until(`[...document.querySelectorAll("main button")].some(b => b.innerText.includes("Saved chats (1)"))`, "the finished chat among the saved chats");
  await click("Saved chats");
  await until(`!!document.querySelector("main .chatlist .pick")`, "the list of saved chats");
  await evaluate(`document.querySelector("main .chatlist .pick").click()`);
  await until(`document.querySelectorAll("main .alts .ans").length === 2`, "the saved chat opened again");

  await evaluate(`location.hash = "#models"`);
  await until(`!!document.querySelector("#p-m-chat [data-list=models] tbody tr")`, "the model list");
  if (!await click("Settings: Cedar")) fail(where, "no Settings button on a model");
  await until(`!!document.querySelector("dialog[open] textarea, dialog[open] select")`, "the model settings dialog");
  const dialog = await evaluate(`document.querySelector("dialog[open]").innerText`);
  for (const word of ["Context length", "Thinking", "LoRA", "Chat template"]) if (!dialog.includes(word)) fail(where, `the settings dialog lacks "${word}"`);
  await click("Cancel", `document.querySelector("dialog[open]")`);

  await evaluate(`location.hash = "#create"`);
  await until(`!!document.querySelector("main .createform")`, "the Create form");
  if (!await click("Make it")) fail(where, "no Make it button");
  for (let i = 0; i < 40 && !(await status()).comfy.running; i++) await sleep(150);
  if (!(await status()).comfy.running) fail(where, "Create did not start a job");
  await until(`document.querySelector("main").innerText.includes("In progress")`, "the job on the Create page");

  if (!await click("Later")) fail(where, "no Later button on Create");
  await until(`!!document.querySelector("main .laterbar input[type=time]")`, "the time to start at");
  await type("main .laterbar input[type=time]", "07:30");
  await click("Hold until then");
  await until(`!!document.querySelector("#p-cr-held [data-list=held] tbody tr")`, "the held job in the waiting list");
  await click("Cancel", `document.querySelector("#p-cr-held")`);
  await until(`!document.querySelector("#p-cr-held")`, "the waiting list empty again after Cancel");

  await click("Upscale video");  /* a template that needs more memory than is free next to the chat model */
  await until(`!!document.querySelector("main .memwarn")`, "the memory warning on Create");

  for (const e of errors) fail(where, e);
}

async function useTheTools() {
  const where = "tools";
  await open({ lang: "en", scheme: "dark" }, SIZES[0]);
  errors.length = 0;

  /* a tool of the owner's: fill in its form, start it, stop it, carry on, and see what it made */
  const film = (state) => `[...document.querySelectorAll("main [data-list=runs] tr.run.${state}:not(.under)")].find(t => t.querySelector("b").innerText === "Idea to film")`;
  await evaluate(`location.hash = "#tools"`);
  await until(`!!document.querySelector("main .createform textarea")`, "the form of a tool");
  if (await evaluate(`!document.querySelector("main .gobar .btn.primary").disabled`)) fail(where, "a tool can be started with a needed field empty");
  await type("main .createform textarea", "A fox crosses a frozen lake");
  if (!await click("Start")) fail(where, "no Start button on Tools");
  await until(`!!${film("running")}`, "the started tool among the runs");
  if (await evaluate(`${film("running")}.querySelector(".runsaid").getAttribute("translate")`) !== "no") fail(where, "what a person typed into a tool is not marked as text to leave untranslated");
  await click("Stop", film("running"));
  await click("Stop", `document.querySelector("dialog[open]")`);
  await until(`!!${film("cancelled")}`, "the stopped run");
  if (!await click("Carry on", film("cancelled"))) fail(where, "no Carry on button on a stopped run");
  await until(`[...document.querySelectorAll("main [data-list=runs] tr.run.done:not(.under)")].filter(t => t.querySelector("b").innerText === "Idea to film").length === 2`, "the tool finished after carrying on", 40000);
  if (!await evaluate(`!!${film("done")}.nextElementSibling?.querySelector(".chip.link")`)) fail(where, "a finished run shows no result");
  await click("Log", film("done"));
  await until(`(document.querySelector("dialog[open] pre") || {}).innerText?.includes("Job folder")`, "the log of a run");
  await click("Close", `document.querySelector("dialog[open]")`);

  /* many tools: grouped by the kind of work, and found by a word of what they do */
  await until(`document.querySelectorAll("main .toolpick .toolhead").length >= 4 && document.querySelectorAll("main .toolpick [role=tab]").length === 7`, "the tools grouped by kind");
  await type("main .toolpick input", "layer");
  await until(`[...document.querySelectorAll("main .toolpick [role=tab]")].map(t => t.innerText.trim()).join() === "Picture to layers"`, "one tool found by a word");
  await type("main .toolpick input", "");
  await until(`document.querySelectorAll("main .toolpick [role=tab]").length === 7`, "every tool again");
  /* a form that asks for little typing: a saved voice from a list, a tone from buttons, the rest under More options */
  await click("Text to voice");
  await until(`!!document.querySelector("main .createform .altf")`, "the switch between the ways to choose a voice");
  if (await evaluate(`!!document.querySelector("main .createform .opts")`)) fail(where, "a field behind a switch shows before it is chosen");
  if (await evaluate(`document.querySelector("main details.fmore").open`)) fail(where, "More options is open before anyone opens it");
  await click("Saved", `document.querySelector("main .altf")`);
  await until(`document.querySelectorAll("main .altf .opt").length === 3 && !!document.querySelector("main .altf .opt button[aria-label]")`, "the saved voices as cards that can be listened to");
  await evaluate(`document.querySelectorAll("main .altf .opt")[1].click()`);
  await evaluate(`[...document.querySelectorAll("main .pks .pk")].find(b => b.innerText.trim() === "calm").click()`);
  await until(`!!document.querySelector("main .altf .opt[aria-checked=true]") && document.querySelectorAll("main .pks .pk[aria-pressed=true]").length === 1`, "a voice and a tone chosen without typing");
  await type("main .createform textarea", "Good morning");
  await click("Start");
  await until(`[...document.querySelectorAll("main [data-list=runs] tr.run:not(.under)")].some(t => t.querySelector("b").innerText === "Text to voice" && t.innerText.includes("Idris") && t.innerText.includes("calm"))`, "the run with the chosen voice and tone");
  await until(`[...document.querySelectorAll("main [data-list=runs] tr.run.done:not(.under)")].some(t => t.querySelector("b").innerText === "Text to voice")`, "the voice tool finished", 40000);  /* one GPU tool at a time */
  await click("Idea to film");
  await until(`!document.querySelector("main .createform .altf")`, "the first tool's form again");

  for (const e of errors) fail(where, e);
}

/* A tool that has a question, and what its answer does */
async function answerATool() {
  const where = "tools";
  await open({ lang: "en", scheme: "dark" }, SIZES[0]);
  errors.length = 0;
  await evaluate(`location.hash = "#tools"`);
  await until(`!!document.querySelector("main .createform textarea")`, "the form of a tool");
  /* a tool that asks before it goes on: mark a picture, change its words, have it made again, then approve */
  const ask = `document.querySelector("main [data-list=runs] .ask")`;
  await type("main .createform textarea", "A keeper finds a letter in a bottle");
  await evaluate(`document.querySelector('main .createform input[aria-label="Let me approve the pictures first"]').click()`);
  await click("Start");
  await until(`${ask}?.querySelectorAll(".ask-it img").length === 3`, "the question of a tool with its three pictures", 20000);
  if (!await evaluate(`${ask}.querySelectorAll(".ask-acts .btn")[1].disabled`)) fail(where, "a choice for marked items can be pressed with nothing marked");
  await evaluate(`${ask}.querySelectorAll(".ask-it")[1].querySelector(".btn").click()`);
  await until(`!!${ask}.querySelector(".ask-it.on textarea")`, "the text of a marked item to change");
  await evaluate(`(() => { const el = ${ask}.querySelector(".ask-it.on textarea");
    Object.getOwnPropertyDescriptor(el.constructor.prototype, "value").set.call(el, "The keeper reads the letter by lamplight"); el.dispatchEvent(new Event("input", { bubbles: true })); })()`);
  await click("Make the marked pictures again", ask);
  await until(`!${ask} && document.querySelector("main [data-list=runs]").innerText.includes("Making the marked pictures again")`, "the tool working on the answer");
  await until(`(${ask}?.innerText || "").includes("The keeper reads the letter by lamplight")`, "the question asked again with the changed words", 15000);
  await evaluate(`location.hash = "#now"`);
  await until(`!!document.querySelector("main .nowlist .asknote")`, "the waiting tool on the Now page");
  await evaluate(`location.hash = "#tools"`);
  await click("Make the clips", ask);
  await until(`[...document.querySelectorAll("main [data-list=runs] tr.run.done:not(.under)")].filter(t => t.querySelector("b").innerText === "Idea to film").length === 2`, "the tool finished after its question was answered", 40000);
  await evaluate(`document.querySelector('main .createform input[aria-label="Let me approve the pictures first"]')?.click()`);
  await click("Recording to minutes");
  await until(`!!document.querySelector("main .createform .drop")`, "the file field of a tool");
  await click("From the Gallery");
  await until(`!!document.querySelector("main .filealt select") || document.querySelector("main .filealt").innerText.includes("Nothing in the Gallery")`, "the Gallery's files for a tool");

  for (const e of errors) fail(where, e);
}

/* Tools one after another, a tool of one's own, and the Now page */
async function chainTools() {
  const where = "tools";
  await open({ lang: "en", scheme: "dark" }, SIZES[0]);
  errors.length = 0;
  await evaluate(`location.hash = "#tools"`);
  await until(`!!document.querySelector("main .createform textarea")`, "the form of a tool");
  /* one tool after another, added to the queue; then taken off it */
  await click("Idea to film");
  await type("main .createform textarea", "A kite over the sea");
  if (!await click("Then…")) fail(where, "no Then… button on a filled-in tool");
  await until(`!!document.querySelector("main .chainbar")`, "the steps of a chain");
  await click("Recording to minutes");
  await click("The result of the step before");
  await until(`document.querySelector("main .drop").innerText.includes("The result of the step before")`, "a file field that takes the step before");
  if (!await click("Add to queue")) fail(where, "a chain cannot be added to the queue");
  await until(`!!document.querySelector("main [data-list=runs] tr.run.queued:not(.under)")`, "a waiting run among the runs");
  await click("Take off the queue", `document.querySelector("main [data-list=runs] tr.run.queued:not(.under)")`);
  await until(`!document.querySelector("main [data-list=runs] tr.run.queued:not(.under)")`, "the waiting run taken off the queue");
  await click("Add a tool");
  await until(`!!document.querySelector("dialog.tooled .createform")`, "the form that adds a tool");
  await click("Add a field", `document.querySelector("dialog[open]")`);
  await until(`!!document.querySelector("dialog.tooled .fldrow")`, "a field in the form that adds a tool");
  await click("Cancel", `document.querySelector("dialog[open]")`);

  /* the Now page: what runs and what it cost; booking the GPU and what a booking does to a button elsewhere */
  await evaluate(`location.hash = "#now"`);
  await until(`!!document.querySelector("main .booking") && !!document.querySelector("main [data-list=done] tbody tr")`, "the Now page");
  if (!await evaluate(`!!document.querySelector("main .nowlist .jobcard")`)) fail(where, "the Now page shows nothing running while a tool runs");
  await click("Book the GPU");
  await type("main .bk-form input.inp", "speed tests");
  await click("Book", `document.querySelector("main .bk-form")`);
  await until(`document.querySelector("main .booking").innerText.includes("End the booking")`, "the booking on the Now page");
  if (!(await status()).gpu.claim) fail(where, "booking the GPU did not reach the status");
  await click("End the booking");
  await until(`document.querySelector("main .booking").innerText.includes("Book the GPU")`, "the booking ended");
  await evaluate(`document.querySelector("main .ph .tog input").click()`);
  await until(`document.querySelector("main .ph .tog input").checked`, "live preview turned on");
  await evaluate(`document.querySelector("main .ph .tog input").click()`);

  for (const e of errors) fail(where, e);
}

async function pressMoreButtons() {
  const where = "more buttons";
  await open({ lang: "en", scheme: "dark" }, SIZES[0]);
  errors.length = 0;

  /* Video mode says what it will do with the chat model before it does it */
  await evaluate(`location.hash = "#overview"`);
  await until(`document.querySelectorAll("main button.mode").length > 1`, "the mode buttons");
  await evaluate(`document.querySelectorAll("main button.mode")[1].click()`);
  await until(`(document.querySelector(".confirm")?.innerText || "").includes("the largest video job measured here")`, "what Video mode would do with the chat model");
  await evaluate(`document.querySelector(".confirm .cancel").click()`);
  await until(`!document.querySelector(".confirm")`, "the Video mode question closed");
  /* a dashboard that cannot say its plan (an older one, or an error) must still ask before it unloads anything */
  await evaluate(`(() => { const real = window.fetch; window.__real = real; window.__sent = 0;
    window.fetch = (u, o) => String(u).includes("mode-plan") ? Promise.resolve(new Response('{"error": "not found"}', { status: 404 }))
      : o && o.method === "POST" ? (window.__sent++, Promise.resolve(new Response('{"ok": false, "error": "held back"}', { status: 400 }))) : real(u, o); })()`);
  await evaluate(`document.querySelectorAll("main button.mode")[1].click()`);
  await until(`(document.querySelector(".confirm")?.innerText || "").includes("so ComfyUI gets the memory")`, "the question before unloading when there is no plan");
  if (await evaluate(`window.__sent`)) fail(where, "Video mode acted before asking when the dashboard gave no plan");
  await evaluate(`document.querySelector(".confirm .cancel").click(); window.fetch = window.__real`);
  await until(`!document.querySelector(".confirm")`, "that question closed");

  /* the Gallery: two pictures, one over the other */
  await evaluate(`location.hash = "#gallery"`);
  await until(`document.querySelectorAll("main .cards > *").length > 2`, "the Gallery's cards");
  await click("Select");
  await evaluate(`(() => { const c = [...document.querySelectorAll("main .cards > *")].filter(x => !x.querySelector(".badge"));
    for (const x of c.slice(0, 2)) x.click(); })()`);
  if (!await click("Compare")) fail(where, "two pictures cannot be compared");
  await until(`!!document.querySelector("dialog.compare .cmp-stage .cmp-range")`, "the compare view");
  await click("Side by side", `document.querySelector("dialog[open]")`);
  await until(`document.querySelectorAll("dialog.compare .cmp-side figure").length === 2`, "the two pictures side by side");
  await click("Close", `document.querySelector("dialog[open]")`);
  await click("Done");

  /* a 3D model opens in a viewer that draws it, and can be turned, lit from a light backdrop and put back */
  const webgl = await evaluate(`(() => { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); })()`);
  const webgl2 = await evaluate(`!!document.createElement("canvas").getContext("webgl2")`);
  const pixels = () => evaluate(`(() => { const c = document.querySelector("dialog.viewer .m3d canvas"), gl = c.getContext("webgl2") || c.getContext("webgl");
    c.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft" }));  // asks for a draw; ours runs right after it, before the frame is shown
    return new Promise(res => requestAnimationFrame(() => { const at = (x, y) => { const p = new Uint8Array(4); gl.readPixels(x, y, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, p); return [...p]; };
      res({ corner: at(2, c.height - 3), middle: at(c.width >> 1, c.height >> 1) }); })); })()`);
  for (const [file, says] of [["vase", "triangles"], ["bracket", "60 × 40 × 50"], ["pomegranate", "7,900 points"]]) {
    await evaluate(`[...document.querySelectorAll("main .cards > *")].find(c => c.innerText.includes("${file}")).click()`);
    if (!webgl) {  // this Chrome has no WebGL at all: the viewer must say so in words
      await until(`(document.querySelector("dialog.viewer .m3d-wait")?.innerText || "").includes("cannot draw 3D models")`, "the viewer saying that this browser cannot draw");
    } else if (file === "pomegranate" && !webgl2) {  // splats need the newer WebGL
      await until(`(document.querySelector("dialog.viewer .m3d-wait")?.innerText || "").includes("cannot draw splat files")`, "the viewer saying that this browser cannot draw splats");
    } else if (await until(`(document.querySelector("dialog.viewer .m3d-bar2")?.innerText || "").includes("${says}")`, `the 3D viewer showing the ${file} (${says})`)) {
      const dark = await pixels();
      if (String(dark.corner) === String(dark.middle)) fail(where, `the ${file} was not drawn: the middle of the viewer is as empty as its corner`);
      if (dark.corner[0] > 60) fail(where, "the 3D viewer's backdrop is not dark to begin with");
      await click("Light background", `document.querySelector("dialog.viewer")`);
      await sleep(150);
      if ((await pixels()).corner[0] < 200) fail(where, "the 3D viewer's backdrop did not turn light");
      if (!await click("Reset view", `document.querySelector("dialog.viewer")`)) fail(where, "the 3D viewer has no Reset view button");
      if (file === "bracket") {  // a part to print: is it a closed solid, and how far is it between two points of it
        await until(`(document.querySelector("dialog.viewer .m3d-info")?.innerText || "").includes("Closed solid")`, "the bracket found to be a closed solid");
        if (!await evaluate(`document.querySelector("dialog.viewer .m3d-info").innerText.includes("25.5")`)) fail(where, "the bracket's volume is not 25.5 cm³");
        await click("Measure", `document.querySelector("dialog.viewer")`);
        await until(`(document.querySelector("dialog.viewer .m3d-hint")?.innerText || "").includes("Click two points")`, "the measuring hint");
        await evaluate(`(() => { const c = document.querySelector("dialog.viewer .m3d canvas"), b = c.getBoundingClientRect();
          for (const dx of [-12, 14]) for (const type of ["pointerdown", "pointerup"])
            c.dispatchEvent(new PointerEvent(type, { pointerId: 7, button: 0, clientX: b.left + b.width / 2 + dx, clientY: b.top + b.height / 2, bubbles: true })); })()`);
        await until(`/Distance:\\s*\\d/.test(document.querySelector("dialog.viewer .m3d-hint")?.innerText || "")`, "a distance between two points of the bracket");
        await until(`document.querySelector("dialog.viewer .m3d-over line").style.display !== "none"`, "the line between the two measured points");
      }
      if (file === "pomegranate" && await evaluate(`!!document.querySelector("dialog.viewer .m3d-acts").innerText.includes("Measure")`)) fail(where, "a splat file offers measuring, which needs a surface");
      if (file === "pomegranate") {  // a splat file that stands on its head is turned over, and the browser remembers it
        const pressed = `[...document.querySelectorAll("dialog.viewer .m3d-acts .btn")].find(b => b.innerText.trim() === "Turn over")?.getAttribute("aria-pressed")`;
        if (await evaluate(pressed) !== "false") fail(where, "a splat file has no Turn over button, or it starts pressed");
        await click("Turn over", `document.querySelector("dialog.viewer")`);
        await until(`${pressed} === "true" && localStorage.getItem("hikma.splatsOver") === "true"`, "the splats turned over and remembered");
        const turned = await pixels();
        if (String(turned.corner) === String(turned.middle)) fail(where, "the pomegranate was not drawn after it was turned over");
        await click("Turn over", `document.querySelector("dialog.viewer")`);
        await until(`${pressed} === "false" && localStorage.getItem("hikma.splatsOver") === "false"`, "the splats put back as they were");
      }
      if (file !== "pomegranate" && await evaluate(`!!document.querySelector("dialog.viewer .m3d-acts").innerText.includes("Turn over")`)) fail(where, "a mesh offers Turn over, which is for splat files");
    }
    await click("Close", `document.querySelector("dialog.viewer")`);
    await until(`!document.querySelector("dialog.viewer")`, "the 3D viewer closed");
  }

  /* newer models: a finding's files open under "Get models", and a finding can be hidden */
  await evaluate(`location.hash = "#models"`);
  await until(`document.querySelectorAll("#p-m-newer .chip.link").length > 2`, "the Newer models panel");
  await evaluate(`[...document.querySelectorAll("#p-m-newer .chip.link")].find(b => b.innerText.includes("Cedar-2")).click()`);
  await until(`(document.querySelector("#p-m-get .repo-h")?.innerText || "").includes("Cedar-2-27B-Instruct-GGUF")`, "a newer model's files under Get models");
  await evaluate(`document.querySelector('#p-m-newer [aria-label^="Hide: inkwell"]').click()`);
  await until(`(document.querySelector("#p-m-newer .newer-foot")?.innerText || "").includes("1 hidden by you")`, "a hidden finding counted in the panel's last lines");
  await fetch(base + "/api/model-updates-hide", { method: "POST", headers: { "X-Hikma": "1" }, body: JSON.stringify({ key: "look:inkwell/Inkwell-2", on: false }) });

  /* side by side: pick an answer, add a prompt of one's own, and run two models with their names hidden */
  const sbs = (name, body) => fetch(base + "/api/" + name, { method: "POST", headers: { "X-Hikma": "1" }, body: JSON.stringify(body) });
  const panel = `document.querySelector("#p-m-beside")`;
  await until(`${panel}?.querySelectorAll(".sbs-run .sbs-row").length === 3`, "the Side by side panel with its run");
  await evaluate(`${panel}.querySelectorAll(".sbs-row")[2].querySelector(".sbs-a .btn").click()`);
  await until(`${panel}.innerText.includes("preferred in 1 of 3") && !${panel}.innerText.includes("still to pick")`, "a pick counted in the run's summary");
  await evaluate(`${panel}.querySelector(".sbs-prompts").open = true`);
  await click("Add a prompt", panel);
  await until(`${panel}.querySelectorAll(".sbs-p textarea").length === 6`, "a new prompt box");
  await evaluate(`(() => { const el = [...${panel}.querySelectorAll(".sbs-p textarea")].pop();
    Object.getOwnPropertyDescriptor(el.constructor.prototype, "value").set.call(el, "What is a context window?"); el.dispatchEvent(new Event("input", { bubbles: true })); })()`);
  await click("Save", panel);
  await until(`${panel}.querySelector(".sbs-prompts summary").innerText.includes("(6)") && !!${panel}.querySelector(".sbs-prompts").innerText.includes("Back to the examples")`, "the saved prompt");
  await evaluate(`${panel}.querySelector(".sbs-form .chk input").click()`);
  await click("Run", `${panel}.querySelector(".sbs-form")`);
  await click("Run", `document.querySelector("dialog[open]")`);
  await until(`${panel}.querySelectorAll("[data-list=beside] tbody tr:not(.under)").length === 2 && ${panel}.querySelectorAll(".sbs-run").length === 1`, "the new run, open, above the older one");
  const blind = await evaluate(`[...${panel}.querySelector(".sbs-run").querySelectorAll(".sbs-facts, .sbs-row")].map(e => e.innerText).join(" ")`);  // the heading names both models; nothing under it may
  if (!blind.includes("First answer") || !blind.includes("Second answer") || /tokens\/s|Atlas|Cedar/.test(blind)) fail(where, "a blind run shows which model wrote an answer before a pick");
  await evaluate(`${panel}.querySelector(".sbs-run .sbs-row .sbs-a .btn").click()`);
  await until(`/Atlas|Cedar/.test(${panel}.querySelector(".sbs-run .sbs-row").innerText)`, "the names of a blind pair after its pick");
  const made = (await (await fetch(base + "/api/side-by-side")).json()).runs;
  await sbs("side-by-side-remove", { id: made[0].id });  // leave the demo as it was, for the screenshots
  await sbs("side-by-side-prompts", { prompts: [] });
  await sbs("side-by-side-pick", { id: made[1].id, row: 2, pick: "" });

  /* keys for the chat API: make one (shown once), limit it, switch it off, remove it; its use shows on Stats */
  const keys = `document.querySelector("#p-s-chatkeys")`, typeIn = (el, text) => evaluate(`(() => { const el = ${el};
    Object.getOwnPropertyDescriptor(el.constructor.prototype, "value").set.call(el, ${JSON.stringify(text)}); el.dispatchEvent(new Event("input", { bubbles: true })); })()`);
  await evaluate(`location.hash = "#system"`);
  await until(`${keys}?.querySelectorAll("[data-list=keys] tbody tr:not(.under)").length === 3 && ${keys}.innerText.includes("/v1")`, "the chat API keys with the address they open");
  await typeIn(`${keys}.querySelector(".tokenform input")`, "kitchen tablet");
  const pick = (el, value) => evaluate(`(() => { const el = ${el}; el.value = ${JSON.stringify(value)}; el.dispatchEvent(new Event("change", { bubbles: true })); })()`);
  if (await evaluate(`!!${keys}.querySelector(".tokenform input[type=number]")`)) fail(where, "the daily limit of a new key is a box to type in before Other is chosen");
  await pick(`${keys}.querySelector(".tokenform select")`, "own");  /* a limit of one's own, after the usual sizes */
  await until(`!!${keys}.querySelector(".tokenform input[type=number]")`, "the box for a limit of one's own");
  await typeIn(`${keys}.querySelector(".tokenform input[type=number]")`, "30000");
  await click("Make key", keys);
  await until(`${keys}.querySelector(".tokenbox code")?.innerText.startsWith("hkc_") && ${keys}.querySelectorAll("[data-list=keys] tbody tr:not(.under)").length === 4`, "the new key, shown once");
  await click("Done", keys);
  const row = `[...${keys}.querySelectorAll("[data-list=keys] tbody tr:not(.under)")].find(r => r.innerText.includes("kitchen tablet"))`;
  await until(`!${keys}.querySelector(".tokenbox") && ${row}.innerText.includes("30k")`, "the new key's row with its limit");
  if ((await evaluate(`${keys}.innerText`)).includes("hkc_")) fail(where, "a chat key is still on the page after Done");
  await click("Limit", row);
  await until(`${keys}.querySelector(".keylimit select")?.value === "own" && ${keys}.querySelector(".keylimit input").value === "30000"`, "the limit of a key as it is, ready to change");
  await pick(`${keys}.querySelector(".keylimit select")`, "0");
  await click("Save", `${keys}.querySelector(".keylimit")`);
  await until(`${row}.innerText.includes("no limit") && !${keys}.querySelector(".keylimit")`, "a key with its limit taken off");
  await evaluate(`${row}.querySelector(".switch, [role=switch], input[type=checkbox]").click()`);
  await until(`${row}.classList.contains("off")`, "a key switched off");
  await evaluate(`location.hash = "#stats"`);
  await until(`document.querySelector("#p-st-keys")?.querySelectorAll("tbody tr").length === 4 && document.querySelector("#p-st-keys").innerText.includes("kitchen tablet")`, "each key's use on the Stats page");
  await evaluate(`location.hash = "#system"`);
  await until(`${keys}?.querySelectorAll("[data-list=keys] tbody tr:not(.under)").length === 4`, "the keys again");
  await click("Remove", row);
  await click("Remove", `document.querySelector("dialog[open]")`);
  await until(`${keys}.querySelectorAll("[data-list=keys] tbody tr:not(.under)").length === 3`, "the key removed");

  await evaluate(`location.hash = "#overview"`);
  await until(`!!document.querySelector("main .panel")`, "the Overview page");
  if (!await click("Video")) fail(where, "no Video mode button");
  await sleep(400);
  await click("Switch", `(document.querySelector("dialog[open]") || document)`);
  for (let i = 0; i < 40 && (await status()).mode !== "video"; i++) await sleep(150);
  if ((await status()).mode !== "video") fail(where, "the mode did not change to video");
  await sleep(600);
  for (const e of errors) fail(where, e);
  await fetch(base + "/api/mode", { method: "POST", headers: { "X-Hikma": "1" }, body: JSON.stringify({ mode: "chat" }) });
  await fetch(base + "/api/comfy-clear", { method: "POST", headers: { "X-Hikma": "1" }, body: "{}" });
}

/* a reader corrects a phrase of the Arabic translation: it is kept, used, and can be dropped again */
async function reviewATranslation() {
  const where = "translation review";
  await open({ lang: "ar", scheme: "dark" }, SIZES[0]);
  errors.length = 0;
  await evaluate(`document.querySelector('header button:has(use[href$="#sliders-horizontal"])').click()`);
  await until(`!!document.querySelector("dialog[open] .trbtn")`, "the review button under Customize");
  await evaluate(`document.querySelector("dialog[open] .trbtn").click()`);
  await until(`document.querySelectorAll("dialog.trdlg[open] .trrow").length > 20`, "the list of phrases");
  await type("dialog.trdlg[open] .trbar input", "Overview");
  await until(`[...document.querySelectorAll("dialog.trdlg[open] .trrow .en")].some(e => e.innerText === "Overview")`, "the search result");
  const edit = (value) => evaluate(`(() => { const row = [...document.querySelectorAll("dialog.trdlg[open] .trrow")].find(r => r.querySelector(".en").innerText === "Overview");
    const el = row.querySelector("input"); Object.getOwnPropertyDescriptor(el.constructor.prototype, "value").set.call(el, ${JSON.stringify(value)});
    el.dispatchEvent(new Event("change", { bubbles: true })); })()`);
  await edit("صفحة البداية");
  await until(`(localStorage.getItem("hikma.tr.ar") || "").includes("صفحة البداية")`, "the correction saved in the browser");
  await evaluate(`document.querySelector("dialog.trdlg[open] .dh button").click()`);
  await evaluate(`location.hash = "#chat"`); await sleep(300); await evaluate(`location.hash = "#overview"`);
  await until(`document.querySelector("nav.sidenav").innerText.includes("صفحة البداية")`, "the corrected word in the menu");
  await evaluate(`localStorage.removeItem("hikma.tr.ar")`);
  for (const e of errors) fail(where, e);
}

/* Every list of the dashboard, by page. Each one must sort by every header, filter, and come back the same after a reload. */
const LISTS = { overview: ["tailnet"], models: ["models", "newer", "beside", "downloads", "files"], system: ["logins", "devices", "keys", "setup"], now: ["done"], health: ["checks", "outages"],
  stats: ["usage", "keyuse", "made"], processes: ["proc"], hardware: ["stops", "temps", "parts", "net", "boots"], logs: ["lines"], activity: ["events"], tools: ["runs"] };
/* Real models have long names. The demo's are given some, with a model that waits for a restart (a wide status): every
   name is there to read in full, the columns stay columns on an ordinary screen, and no button is out of reach. */
async function longNames() {
  const LONG = ["Muse-Glimmer-1.5-30B-A3B-Instruct-Uncensored-Heretic.i1", "medgemma-2-26B-A4B-it-Q8_K_XL-Uncensored", "Labs-Cascade-3-30B-A3B"];
  await open({ lang: "en", scheme: "dark" }, SIZES[0]);
  await evaluate(`(() => { const real = window.fetch, LONG = ${JSON.stringify(LONG)};
    window.fetch = async (u, o) => { const r = await real(u, o); if (!String(u).includes("/api/inventory")) return r;
      const d = await r.json(); d.presets.forEach((p, i) => { if (LONG[i]) p.name = LONG[i]; });
      d.presets.at(-1).status = "pending restart"; d.router_presets = d.router_presets.filter(x => x !== d.presets.at(-1).id);
      return new Response(JSON.stringify(d), { status: 200, headers: { "Content-Type": "application/json" } }); }; })()`);
  for (const [size, stacked] of [[SIZES[0], false], [{ w: 375, h: 812, mobile: true }, true]]) {
    const where = `long names at ${size.w}`;
    await send("Emulation.setDeviceMetricsOverride", { width: size.w, height: size.h, deviceScaleFactor: 1, mobile: size.mobile });
    await visit("activity", where); await visit("models", where);
    await until(`document.querySelector("[data-list=models] tbody")?.innerText.includes("${LONG[0]}")`, `${where}: the list`);
    await sleep(1200);  // the memory figures come later and make a column wider
    const got = await evaluate(`(() => { const d = document.querySelector("[data-list=models]"), box = d.querySelector(".dlw").getBoundingClientRect();
      return { stacked: d.classList.contains("stack"), cut: [...d.querySelectorAll(".lname b, .lname small, .note")].filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.innerText || e.value),
        out: [...d.querySelectorAll("button, textarea")].filter(b => { const r = b.getBoundingClientRect(); return b.checkVisibility({ visibilityProperty: true }) && b.closest(".dlw") && (r.right > box.right + 1 || r.left < box.left - 1); }).length }; })()`);
    if (got.stacked !== stacked) fail(where, stacked ? "the rows are not stacked" : "the columns do not fit, so the rows are stacked");
    if (got.cut.length) fail(where, `cut off: ${got.cut.join(", ")}`);
    if (got.out) fail(where, `${got.out} controls are out of reach`);
  }
}

async function sortEveryList() {
  await longNames();
  await open({ lang: "en", scheme: "dark" }, { w: 1440, h: 900, mobile: false });
  const of = (id) => `document.querySelector('[data-list="${id}"]')`;
  const state = (id) => evaluate(`(() => { const d = ${of(id)}; if (!d) return null; const th = [...d.querySelectorAll("thead th")];
    return { sorted: th.filter(t => t.hasAttribute("aria-sort")).map(t => t.innerText.trim() + " " + t.getAttribute("aria-sort")), count: d.querySelectorAll("tbody tr:not(.under)").length,
      on: [...d.querySelectorAll(".fchip[aria-pressed=true] span")].map(x => x.innerText) }; })()`);
  for (const [page, ids] of Object.entries(LISTS)) {
    errors.length = 0;
    await evaluate(`location.hash = "#${page}"`);
    const before = {};
    for (const id of ids) {
      const where = `list ${page}/${id}`;
      if (!await until(`!!${of(id)}?.querySelector("tbody tr")`, `${where}: rows`)) continue;
      const first = await state(id);
      if (first.sorted.length !== 1) fail(where, `${first.sorted.length} headers say how the list is sorted, not one`);
      /* press each header twice: ascending, then descending, with the rows really in that order (read from the first and last cell) */
      const wrong = await evaluate(`(async () => { const bad = [], d = ${of(id)}, wait = () => new Promise(r => setTimeout(r, 30));
        const heads = () => [...d.querySelectorAll("thead th")], cells = (i) => [...d.querySelectorAll("tbody tr:not(.under)")].map(r => r.children[i].innerText.trim());
        for (let i = 0; i < heads().length; i++) { const b = heads()[i].querySelector("button"); if (!b) continue; const name = b.innerText.trim();
          const seen = [];
          for (const want of ["ascending", "descending"]) { if (want === "ascending" && heads()[i].getAttribute("aria-sort") === want) { seen.push(cells(i)); continue; }
            heads()[i].querySelector("button").click(); await wait();
            if (heads()[i].getAttribute("aria-sort") !== want) bad.push(name + ": not " + want + " after a click");
            if (heads().filter(t => t.hasAttribute("aria-sort")).length !== 1) bad.push(name + ": more than one header is marked");
            seen.push(cells(i)); }
          const some = (c) => c.filter(x => x && x !== "–"), up = some(seen[0]), down = some(seen[1]);
          if (new Set(up).size > 1 && up.length === seen[0].length && up[0] === down[0] && up[up.length - 1] === down[down.length - 1]) bad.push(name + ": the rows stay as they are"); }
        return bad; })()`);
      for (const w of wrong) fail(where, w);
      /* a filter: as many rows as its chip says */
      const chip = await evaluate(`(async () => { const d = ${of(id)}, c = [...d.querySelectorAll(".fchip:not(:disabled)")].find(x => x.innerText.trim()); if (!c) return null;
        const n = +c.querySelector("i").innerText; c.click(); await new Promise(r => setTimeout(r, 60)); return { n, name: c.querySelector("span").innerText }; })()`);
      before[id] = await state(id);
      if (chip && before[id].count !== Math.min(chip.n, 100) && before[id].count !== Math.min(chip.n, 50)) fail(where, `the filter "${chip.name}" says ${chip.n} and shows ${before[id].count}`);
    }
    await send("Page.reload"); await sleep(400);
    for (const id of ids) {
      if (!before[id]) continue;
      if (!await until(`!!${of(id)}?.querySelector("tbody tr")`, `list ${page}/${id}: rows after a reload`)) continue;
      const after = await state(id);
      for (const k of ["sorted", "on"]) if (String(after[k]) !== String(before[id][k])) fail(`list ${page}/${id}`, `after a reload it is "${after[k]}" and was "${before[id][k]}"`);
    }
    for (const e of errors) fail(`lists on ${page}`, e);
    await evaluate(`localStorage.removeItem("hikma.lists")`);
  }

  /* search, "no matches", the way back, a second column with Ctrl, a hidden column that the View button counts, and the address as a link */
  const P = of("proc"), where = "list processes";
  await evaluate(`location.hash = "#overview"`); await send("Page.reload"); await sleep(500);
  await evaluate(`location.hash = "#processes"`);
  await until(`${P}?.querySelectorAll("tbody tr").length === 50`, "a page of fifty processes");
  await evaluate(`${P}.querySelector('button[aria-label="Next page"]').click()`);
  await until(`${P}.querySelector(".lpage .num").innerText.startsWith("2 /")`, "the second page of processes");
  await type(`[data-list=proc] input[type=search]`, "no such program");
  await until(`${P}.innerText.includes("No matches")`, "a search that finds nothing said as such");
  await click("Clear filters", P);
  await until(`${P}.querySelectorAll("tbody tr").length === 50`, "every process again");
  await evaluate(`[...${P}.querySelectorAll("thead button")].find(b => b.innerText.includes("Memory")).dispatchEvent(new MouseEvent("click", { bubbles: true, ctrlKey: true }))`);
  await until(`${P}.querySelectorAll("thead sub").length === 2`, "two numbered sort columns after Ctrl+click");
  if (await evaluate(`${P}.querySelectorAll("th[aria-sort]").length`) !== 1) fail(where, "a second sort column is marked aria-sort too");
  await evaluate(`[...${P}.querySelectorAll(".lvc:not(:disabled)")][0].click()`);
  await until(`!!${P}.querySelector('button[aria-label*="(1 hidden)"], button[aria-label*="hidden)"]')`, "the View button saying that a column is hidden");
  if (!await evaluate(`[...${P}.querySelectorAll("button")].some(b => b.innerText.includes("Reset view") && b.offsetParent)`)) await click("View", P);
  await click("Reset view", P);
  await until(`${P}.querySelectorAll("thead sub").length === 0`, "the list as it was after Reset view");
  await evaluate(`localStorage.removeItem("hikma.lists"); location.hash = "#processes?proc.sort=mem"`); await send("Page.reload"); await sleep(400);
  await until(`${P}?.querySelector("th[aria-sort=ascending]")?.innerText.includes("Memory")`, "a sort order taken from the address");

  /* the Gallery is sorted and filtered by the server */
  await evaluate(`localStorage.removeItem("hikma.lists"); location.hash = "#gallery"`);
  await until(`document.querySelectorAll("main .cards > *").length === 13`, "the Gallery's files");
  await click("Videos", `document.querySelector("main .gal")`);
  await until(`document.querySelectorAll("main .cards > *").length === 3`, "only the videos");
  await send("Page.reload"); await sleep(400);
  await until(`document.querySelectorAll("main .cards > *").length === 3 && !!document.querySelector("main .gal .fchip[aria-pressed=true]")`, "only the videos after a reload");
  await click("Clear filters", `document.querySelector("main .gal")`);
  await until(`document.querySelectorAll("main .cards > *").length === 13`, "every file again");

  /* a fault in one panel stays in that panel, says so, and is written to the activity log */
  await evaluate(`(() => { const real = window.fetch; window.__real = real;
    window.fetch = (u, o) => String(u).includes("api/crashes") ? Promise.resolve(new Response('{"reports": [{"id": 1}], "boots": 3, "count": 1}', { headers: { "Content-Type": "application/json" } })) : real(u, o); })()`);
  await evaluate(`location.hash = "#hardware"`);
  await until(`document.querySelectorAll("main .oops").length === 1`, "a broken panel saying so");
  if (await evaluate(`document.querySelectorAll("main .panel").length`) < 4) fail("fault", "one broken panel took others with it");
  const said = (await (await fetch(base + "/api/events?n=20")).json());
  if (!(said.events || said).some(e => e.kind === "error")) fail("fault", "the fault is not in the activity log");
  await evaluate(`window.fetch = window.__real; location.hash = "#overview"`); await sleep(300);
  await evaluate(`location.hash = "#hardware"`);
  await until(`!document.querySelector("main .oops") && !!${of("stops")}?.querySelector("tbody tr")`, "the panel whole again");
  errors.length = 0;
  await evaluate(`localStorage.removeItem("hikma.lists")`);
}

/* Runs in the page. Three rules of WCAG 2.2 that axe also has, so that they are checked where axe is not installed:
   the spoken name holds the words on the control (who steers by voice says what they read), what scrolls can be reached
   with the keyboard, and nothing to press is smaller than 24 pixels unless there is room around it. */
const IN_PAGE = `(() => {
  const words = (s) => s.toLowerCase().replace(/[^\\p{L}\\p{N}\\s]/gu, " ").replace(/\\s+/g, " ").trim();
  const seen = (e) => e.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }) && e.getClientRects().length > 0, out = [];
  const html = (e) => e.outerHTML.replace(/<svg.*?<\\/svg>/gs, "").slice(0, 150);
  const text = (n) => n.nodeType === 3 ? n.data : n.nodeType !== 1 || n.getAttribute("aria-hidden") === "true" || n.matches("svg, style, select, textarea") || !seen(n) ? "" : [...n.childNodes].map(text).join(" ");
  for (const e of document.querySelectorAll('button[aria-label], a[aria-label], summary[aria-label], [role="button"][aria-label], [role="tab"][aria-label], [role="menuitem"][aria-label]')) {
    const t = words(text(e));
    if (seen(e) && t.length > 1 && !words(e.getAttribute("aria-label")).includes(t)) out.push('the name does not hold the words on it ("' + t + '"): ' + html(e));
  }
  const reach = 'a[href], button:not([disabled]), input:not([disabled]), select, textarea, summary, [tabindex]:not([tabindex="-1"])';
  for (const e of document.querySelectorAll("body *")) {
    const c = getComputedStyle(e), over = (v, a, b) => /auto|scroll/.test(v) && a > b + 13;
    if (seen(e) && (over(c.overflowY, e.scrollHeight, e.clientHeight) || over(c.overflowX, e.scrollWidth, e.clientWidth)) && !e.matches(reach) && !e.querySelector(reach)) out.push("scrolls, but not with the keyboard: " + html(e));
  }
  const press = [...document.querySelectorAll("button, a[href], input, select, summary, textarea")].filter(e => seen(e) && !e.disabled).map(e => [e, e.getBoundingClientRect()]);
  for (const [e, r] of press) {
    if ((r.width >= 24 && r.height >= 24) || (e.tagName === "A" && getComputedStyle(e).display === "inline") || (e.tagName === "INPUT" && e.closest("label"))) continue;
    const x = r.x + r.width / 2, y = r.y + r.height / 2;
    const near = press.find(([o, q]) => o !== e && !o.contains(e) && !e.contains(o) && Math.hypot(Math.max(q.x - x, 0, x - q.right), Math.max(q.y - y, 0, y - q.bottom)) < 12);
    if (near) out.push("is " + Math.round(r.width) + " by " + Math.round(r.height) + " pixels, too close to another: " + html(e));
  }
  return out;
})()`;

/* What a screen reader is told: every control has a name, no two elements share an id, one main heading. With axe, also
   its rules for WCAG 2.2 AA, where anything serious or critical fails. Dark and light, because contrast is one of them. */
async function everyoneCanUseIt() {
  const axe = process.env.AXE ? readFileSync(process.env.AXE, "utf8") : null;
  const USED = new Set(["button", "link", "textbox", "searchbox", "combobox", "checkbox", "switch", "slider", "spinbutton", "tab", "radio", "menuitem", "img", "dialog"]);
  await send("Accessibility.enable");
  for (const scheme of ["dark", "light"]) {
    await open({ lang: "en", scheme }, SIZES[0]);
    for (const page of PAGES) {
      const where = `access ${scheme} ${page}`;
      await visit(page, where);
      if (scheme === "dark") {
        const { nodes } = await send("Accessibility.getFullAXTree");
        for (const n of nodes) if (!n.ignored && USED.has(n.role?.value) && !(n.name?.value || "").trim()) {
          const { object } = await send("DOM.resolveNode", { backendNodeId: n.backendDOMNodeId }).catch(() => ({}));
          const html = object && (await send("Runtime.callFunctionOn", { objectId: object.objectId, functionDeclaration: "function () { return (this.outerHTML || '').slice(0, 140); }", returnByValue: true })).result.value;
          fail(where, `a ${n.role.value} has no name: ${html || "?"}`);
        }
        for (const id of await evaluate(`(() => { const all = [...document.querySelectorAll("[id]")].map(e => e.id); return [...new Set(all.filter((x, i) => all.indexOf(x) !== i))]; })()`)) fail(where, `two elements have the id ${id}`);
        const h1 = await evaluate(`document.querySelectorAll("h1").length`);
        if (h1 !== 1) fail(where, `${h1} main headings`);
        for (const f of await evaluate(IN_PAGE)) fail(where, f);
      }
      if (axe) {
        if (!await evaluate(`!!window.axe`)) await evaluate(axe + "; true");
        const found = await evaluate(`axe.run(document, { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"], resultTypes: ["violations"] }).then(r =>
          r.violations.filter(v => ["serious", "critical"].includes(v.impact)).map(v => v.id + " (" + v.nodes.length + "): " + v.help + ". " + v.nodes.slice(0, 2).map(n => n.html.slice(0, 120)).join(" | ")))`);
        for (const f of found) fail(where, f);
      }
    }
  }
}

const SHOTS = [
  { name: "overview", hash: "overview", prefs: { lang: "en", scheme: "dark" }, size: SIZES[0] },
  { name: "overview-light", hash: "overview", prefs: { lang: "en", scheme: "light", look: "paper" }, size: SIZES[0] },
  { name: "overview-ar", hash: "overview", prefs: { lang: "ar", scheme: "dark" }, size: SIZES[0] },
  { name: "models", hash: "models", prefs: { lang: "en", scheme: "dark" }, size: SIZES[0] },
  { name: "create", hash: "create", prefs: { lang: "en", scheme: "dark" }, size: SIZES[0], press: "Upscale video" },
  { name: "tools", hash: "tools", prefs: { lang: "en", scheme: "dark" }, size: SIZES[0], press: "Idea to film" },
  { name: "power-cuts", hash: "hardware", prefs: { lang: "en", scheme: "dark" }, size: SIZES[0], clip: ["p-h-crash", "p-h-power"] },
  { name: "phone", hash: "overview", prefs: { lang: "en", scheme: "dark" }, size: SIZES[1] },
  { name: "model-3d", hash: "gallery", prefs: { lang: "en", scheme: "dark" }, size: SIZES[0], press: "vase_00001" },
  { name: "newer-models", hash: "models", prefs: { lang: "en", scheme: "dark" }, size: SIZES[0], clip: ["p-m-newer"] },
  { name: "side-by-side", hash: "models", prefs: { lang: "en", scheme: "dark" }, size: SIZES[0], clip: ["p-m-beside"] },
];

async function takeShots(dir) {
  mkdirSync(dir, { recursive: true });
  for (const s of SHOTS) {
    await open(s.prefs, s.size);
    await evaluate(`location.hash = "#${s.hash}"`);
    await sleep(2500);
    if (s.press) await click(s.press);
    await sleep(1500);
    let clip = null;
    if (s.clip) {
      clip = await evaluate(`(() => { const r = ${JSON.stringify(s.clip)}.map(i => document.getElementById(i)).filter(Boolean).map(e => e.getBoundingClientRect());
        if (!r.length) return null; const x = Math.min(...r.map(a => a.left)) - 12, y = Math.min(...r.map(a => a.top)) + scrollY - 12;
        return { x, y, width: Math.max(...r.map(a => a.right)) - x + 12, height: Math.max(...r.map(a => a.bottom)) + scrollY - y + 12, scale: 1 }; })()`);
      if (!clip) { fail("screenshots", `${s.name}: its panels were not found`); continue; }
    }
    const png = await send("Page.captureScreenshot", { format: "png", ...(clip ? { clip, captureBeyondViewport: true } : {}) });
    writeFileSync(join(dir, s.name + ".png"), Buffer.from(png.data, "base64"));
    console.log(`  saved ${s.name}.png (${Math.round(png.data.length * 0.75 / 1024)} KB)`);
  }
}

let code = 1;
try {
  let target;
  for (let i = 0; i < 225 && !target; i++) { await sleep(200);  /* 45 s: a busy machine */ try { target = (await (await fetch(`http://127.0.0.1:${CDP}/json/list`)).json()).find(t => t.type === "page"); } catch {} }
  if (!target) throw new Error("the browser did not start");
  for (let i = 0; i < 60 && !site; i++) { try { if ((await fetch(base + "/api/status")).ok) break; } catch {} await sleep(200); }
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise(r => ws.addEventListener("open", r));
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data), w = waiting.get(m.id);
    if (w) { waiting.delete(m.id); m.error ? w[1](new Error(m.error.message)) : w[0](m.result); }
    else if (events.has(m.method)) events.get(m.method)(m.params);
    else if (m.method === "Runtime.exceptionThrown") errors.push("script error: " + (m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text).split("\n")[0]);
    else if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") errors.push("console error: " + m.params.args.map(a => a.value ?? a.description ?? "").join(" ").slice(0, 200));
    else if (m.method === "Log.entryAdded" && m.params.entry.level === "error") errors.push(`${m.params.entry.text.slice(0, 160)} ${m.params.entry.url || ""}`);
  });
  if (process.env.HIKMA_SLOW) await send("Emulation.setCPUThrottlingRate", { rate: +process.env.HIKMA_SLOW });  // a slow machine, such as CI
await send("Page.enable"); await send("Runtime.enable"); await send("Log.enable");

  let visits = 0;
  const runs = [...(part("pages") ? ["en", "ar"].flatMap(lang => SIZES.map(size => [lang, size])) : []), ...(part("languages") ? OTHER.map(lang => [lang, SIZES[1]]) : [])];
  for (const [lang, size] of runs) {
    await open({ lang, scheme: "dark" }, size);
    const dir = await evaluate(`document.documentElement.dir`);
    if (dir !== (RTL.includes(lang) ? "rtl" : "ltr")) fail(`${lang} ${size.name}`, `the page direction is ${dir}`);
    for (const page of PAGES) { await visit(page, `${lang} ${size.name} ${page}`); visits++; }
    const menu = await evaluate(`document.querySelector("nav, aside").innerText`);
    if (lang !== "en" && menu.startsWith("Overview")) fail(`${lang} ${size.name}`, "the menu is still in English");
    if (RTL.includes(lang) && !/[\u0600-\u06FF]/.test(menu)) fail(`${lang} ${size.name}`, "the menu is not in Arabic script");
  }
  if (!site && part("buttons")) { await pressTheButtons(); await pressMoreButtons(); await reviewATranslation(); }  // those need the demo whose buttons work
  if (!site && part("tools")) await useTheTools();
  if (!site && part("answers")) await answerATool();
  if (!site && part("chains")) await chainTools();
  if (!site && part("lists")) await sortEveryList();
  if (!site && part("access")) await everyoneCanUseIt();
  const themes = themeTests({ send, evaluate, until, fail, click, open, visit, sleep, base, errors, SIZES, PAGES });
  if (!site && part("theme")) await themes.theme();
  if (!site && part("large")) await themes.large();
  const rules = rulesTests({ send, evaluate, until, fail, click, type, open, sleep, base, errors, SIZES, PAGES });
  if (!site && part("rules")) await rules.rules();
  if (!site && part("shell")) await rules.pages();
  /* 320 pixels wide: what a page of 1280 becomes when it is made four times larger (WCAG 1.4.10). `visit` finds sideways scrolling */
  if (!site && part("narrow")) for (const lang of (process.env.HIKMA_LANGS || "en,ar").split(",")) {
    const size = { ...SIZES[1], name: "320 pixels", w: 320, h: 640 };
    await open({ lang, scheme: "dark" }, size);
    for (const page of PAGES) { await visit(page, `${lang} ${size.name} ${page}`); visits++; }
  }
  if (!site && part("longer")) visits += await longerTests({ send, evaluate, until, fail, open, visit, SIZES, PAGES, onEvent: (name, f) => events.set(name, f) })(join(root, "src/hikma/static/js/i18n"));
  if (site) {
    await open({ lang: "en", scheme: "dark" }, SIZES[0]);
    errors.length = 0;
    await evaluate(`location.hash = "#chat"`);
    await until(`!!document.querySelector("main textarea.ta:not([disabled])")`, "the chat box");
    await type("main textarea.ta:not([disabled])", "Hello");
    await evaluate(`document.querySelector("main textarea.ta:not([disabled])").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }))`);
    await until(`document.querySelector("main").innerText.includes("no model behind this answer")`, "the chat reply in the browser demo", 15000);
    if (!(await evaluate(`document.body.innerText`)).includes("demo in your browser")) fail("site", "the page does not say that it is the browser demo");
    for (const e of errors) fail("site chat", e);
    /* the two 3D models are real files there, handed out by the service worker: the viewer draws one */
    await evaluate(`location.hash = "#gallery"`);
    await until(`document.querySelectorAll("main .cards > *").length > 2`, "the Gallery's cards in the browser demo");
    await evaluate(`[...document.querySelectorAll("main .cards > *")].find(c => c.innerText.includes("vase")).click()`);
    await until(`!!document.querySelector("dialog.viewer .m3d-bar2") || (document.querySelector("dialog.viewer .m3d-wait")?.innerText || "").includes("cannot draw")`, "the 3D viewer in the browser demo");
    for (const e of errors) fail("site 3D viewer", e);
  }
  if (shotsDir) await takeShots(shotsDir);
  if (failures.length) { console.error(`${failures.length} problem${failures.length > 1 ? "s" : ""}:`); for (const f of [...new Set(failures)]) console.error("  " + f); }
  else console.log(`${only ? only + ": " : ""}${visits ? `${visits} page views in ${only === "longer" ? "a made-up language" : (new Set(runs.map(r => r[0])).size || 2) + " languages"}, ` : ""}no errors`);
  code = failures.length ? 1 : 0;
} catch (e) {
  console.error("browser test failed to run:", e.message);
} finally {
  const gone = chrome.exitCode === null && chrome.signalCode === null ? new Promise(r => chrome.once("exit", r)) : null;
  demo?.kill();
  if (ws?.readyState === 1) send("Browser.close").catch(() => {});  // ends its helpers too, which a kill leaves writing for a moment
  else chrome.kill();
  await Promise.race([gone, sleep(5000)]);
  try { ws?.close(); } catch {}
  chrome.kill();
  // a folder that stays is no fault of a page
  try { rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 }); } catch (e) { console.error(`  left behind: ${profile} (${e.code})`); }
}
process.exit(code);
