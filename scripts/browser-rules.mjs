/* The rules of how the dashboard answers (browser-test.mjs runs it as "rules"): a message appears where you acted, a problem
   stays and says what to do, what was removed can be put back, and waiting shows only when there is some. */
export function rulesTests({ send, evaluate, until, fail, click, type, open, sleep, base, errors, SIZES, PAGES }) {
  const press = (label, scope = `document.querySelector("main")`) => evaluate(`(() => {
    const b = [...(${scope})?.querySelectorAll("button") || []].find(b => b.offsetParent && !b.disabled && ((b.ariaLabel || "") + " " + b.title + " " + b.innerText).includes(${JSON.stringify(label)}));
    b?.scrollIntoView({ block: "center" }); b?.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true })); b?.click(); return !!b; })()`);
  const said = `(document.querySelector(".say.ok, .say.bad")?.innerText || "")`;
  /* answers of the server, as this test wants them: slow, refused, or the real ones */
  const server = (path, how) => evaluate(`(() => { const real = window.__real ||= window.fetch;
    window.fetch = ${how ? `async (u, o) => { if (!String(u).includes("/api/${path}")) return real(u, o); ${how} }` : "real"}; })()`);
  const goTo = async (page) => { await evaluate(`location.hash = "#${page}"`); await until(`!!document.querySelector("main .panel") && !document.querySelector("main .waits")`, page); };

  async function answers() {
    const where = "answers";
    await open({ lang: "en", scheme: "dark" }, SIZES[0]);
    errors.length = 0;

    await goTo("tools");
    const runs = `document.querySelectorAll("main [data-list=runs] tr.run:not(.under)").length`, before = await evaluate(runs);
    await press("Remove: Picture to 3D model");
    await until(`${runs} === ${before - 1}`, "the run off the list, without a question");
    if (!await evaluate(`!!document.querySelector(".say")?.closest(".panel")?.querySelector("[data-list=runs]")`)) fail(where, "the answer is not in the panel whose button was pressed");
    const box = await evaluate(`(() => { const r = document.querySelector(".say").getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })()`);
    if (!box) fail(where, "the answer is outside what can be seen");
    await press("Undo", "document");
    await until(`${runs} === ${before}`, "the run back on the list after Undo");

    /* a problem: what failed, what to do next, a way there, and it stays */
    await server("tool-forget", `return new Response(JSON.stringify({ ok: false, error: "ComfyUI is not running", code: "not_running", hint: "Start ComfyUI.", page: "system" }), { status: 400 });`);
    await press("Remove: Picture to 3D model");
    await until(`document.querySelector(".say.bad")?.innerText.includes("Start ComfyUI.")`, "the problem with its next step");
    if (await evaluate(`document.querySelector(".say.bad").getAttribute("role")`) !== "alert") fail(where, "a problem is not read out");
    await press("Remove: Picture to 3D model"); await sleep(400);
    if (await evaluate(`document.querySelectorAll(".say.bad").length`) !== 1) fail(where, "the same problem is shown twice");
    await sleep(9000);  // longer than a success stays
    if (!await evaluate(`!!document.querySelector(".say.bad")`)) fail(where, "a problem left by itself");
    if (await evaluate(`document.querySelectorAll(".toast").length`)) fail(where, "a problem was shown as a toast");
    await evaluate(`document.querySelector(".say.bad a").click()`);
    await until(`location.hash === "#system" && !document.querySelector(".say.bad")`, "the page that fixes it, and the message gone");

    /* the server is not reached */
    await goTo("tools");
    await server("tool-forget", `throw new TypeError("no network");`);
    await press("Remove: Picture to 3D model");
    await until(`${said}.includes("Could not reach the server.")`, "a lost connection said in words");
    await press("Close this message", "document");
    await until(`!document.querySelector(".say")`, "the message closed");

    /* a dialog that closes with its answer: the message is on the page behind it */
    await server("tool-forget", null);
    await goTo("gallery");
    await until(`!!document.querySelector("main .cards .card")`, "the Gallery's cards");
    await evaluate(`document.querySelector("main .cards .card")?.click()`);
    await until(`!!document.querySelector("dialog.viewer[open]")`, "a result in full");
    await press("Delete", `document.querySelector("dialog.viewer")`);
    await until(`!document.querySelector("dialog.viewer") && !!document.querySelector(".say.ok") && !document.querySelector(".say").closest("dialog")`, "the answer behind the dialog that closed");
    for (const e of errors) fail(where, e);
  }

  async function waiting() {
    const where = "waiting";
    await open({ lang: "en", scheme: "dark" }, SIZES[0]);
    const slow = (ms) => `await new Promise(r => setTimeout(r, ${ms})); return real(u, o);`;
    errors.length = 0;
    await server("schedule", slow(4500));
    await evaluate(`location.hash = "#schedule"`);
    await until(`!!document.querySelector("main .waits")`, "the wait");
    if (await evaluate(`!!document.querySelector("main .waits .spin")`)) fail(where, "a spinner in the first second");
    await until(`!!document.querySelector("main .waits .spin")`, "a spinner after a second", 2500);
    await until(`/[3-9] s/.test(document.querySelector("main .waits")?.innerText || "")`, "how long it has taken", 4000);
    await until(`!document.querySelector("main .waits")`, "the page after the wait", 6000);

    await goTo("tools");
    await server("tool-forget", slow(4600));
    await press("Remove: Picture to 3D model"); await sleep(400);
    const spins = `!!document.querySelector("main [data-list=runs] button[aria-busy=true]")`;
    if (await evaluate(spins)) fail(where, "a button spins at once");
    await until(spins, "the button pressed spinning after a second", 2500);
    await until(`!!document.querySelector(".say.wait .spin")`, "a line that counts after three seconds", 4000);
    await until(`!!document.querySelector(".say.ok") && !document.querySelector(".say.wait, [aria-busy=true]")`, "the answer in its place", 5000);

    await server("stats", `return new Response(JSON.stringify({ error: "the log could not be read" }), { status: 500 });`);
    await evaluate(`location.hash = "#stats"`);
    await until(`(document.querySelector("main .waits")?.innerText || "").includes("the log could not be read")`, "a page that could not be loaded saying why");
    await server("stats", null);
    await press("Try again");
    await until(`!document.querySelector("main .waits")`, "the page after Try again");
    errors.length = 0;
  }
  async function keyboard() {
    const where = "keyboard";
    await open({ lang: "en", scheme: "dark" }, SIZES[0]);
    errors.length = 0;
    const hit = (key, more = {}) => evaluate(`(() => { dispatchEvent(new KeyboardEvent("keydown",
      JSON.parse(decodeURIComponent("${encodeURIComponent(JSON.stringify({ key, bubbles: true, ...more }))}")))); return true; })()`);
    await hit("g"); await hit("s");
    await until(`location.hash.startsWith("#schedule") && !!document.querySelector("main [aria-keyshortcuts=n]")`, "the Schedule page after g s");
    await hit("?");
    await until(`!!document.querySelector("dialog[open] .keys")`, "the list of shortcuts");
    const list = await evaluate(`document.querySelector("dialog[open]").innerText`);
    for (const word of ["On this page", "Add", "Go to a page", "Models"]) if (!list.includes(word)) fail(where, `the list of shortcuts lacks "${word}"`);
    await press("Close", `document.querySelector("dialog[open]")`);
    await until(`!document.querySelector("dialog[open]")`, "the list closed");
    await hit("n");
    await until(`!document.querySelector("main [aria-keyshortcuts=n]")`, "a new scheduled action after n");
    await goTo("models");
    await hit("f");
    if (await evaluate(`document.activeElement?.type`) !== "search") fail(where, "f does not go to the search of the list");
    await evaluate(`document.activeElement.blur()`);
    await hit("k", { ctrlKey: true });
    await until(`!!document.querySelector("dialog.palette[open]")`, "the search of actions after Ctrl K");
    await type("dialog.palette input", "theme");
    await until(`document.querySelector("dialog.palette").innerText.includes("Switch theme")`, "Switch theme among the actions");

    /* off: no single key does anything, Ctrl K does */
    await open({ lang: "en", scheme: "dark", keys: false, ownTheme: true }, SIZES[0]);
    await hit("g"); await hit("m"); await hit("?"); await sleep(300);
    if (await evaluate(`location.hash === "#models" || !!document.querySelector("dialog[open]")`)) fail(where, "a single key works although they are off");
    if (await evaluate(`!!document.querySelector("main [aria-keyshortcuts]")`)) fail(where, "a shortcut is announced although they are off");
    await hit("k", { ctrlKey: true });
    await until(`!!document.querySelector("dialog.palette[open]")`, "the search of actions with single keys off");
    for (const e of errors) fail(where, e);
  }

  /* the owner's words for a tool, in Arabic: on its page and on the strip, and never through the language file */
  async function ownWords() {
    await open({ lang: "ar", scheme: "dark" }, SIZES[0]);
    errors.length = 0;
    await goTo("tools");
    await until(`document.querySelector("main .toolgrid, main .tpl")?.closest("main").innerText.includes("من فكرة إلى فيلم")`, "the tools under their Arabic names");
    await until(`document.querySelector("main .runbar")?.innerText.includes("من تسجيل إلى محضر")`, "the running tool under its Arabic name");
    if (await evaluate(`[...document.querySelectorAll("main .tpl b")].some(b => /[A-Za-z]{4}/.test(b.textContent))`)) fail("own words", "a tool kept its English name");
    for (const e of errors) fail("own words", e);
  }

  async function overview() {
    const where = "overview";
    await open({ lang: "en", scheme: "dark" }, SIZES[0]);
    errors.length = 0;
    await until(`!!document.querySelector("#p-attention .hbar .bad")`, "the bar of checks");
    await evaluate(`document.querySelector("#p-attention .hbar .bad").click()`);
    await until(`location.hash.startsWith("#health") && document.querySelectorAll("main [data-list=checks] tbody tr").length === 2`, "the checks of that group that need a look, and no others");
    await goTo("overview");
    await until(`[...document.querySelectorAll("#p-attention .tile")].some(t => t.innerText.includes("failed today"))`, "the tile for failed jobs");
    await evaluate(`[...document.querySelectorAll("#p-attention .tile")].find(t => t.innerText.includes("failed today")).click()`);
    await until(`location.hash.startsWith("#activity") && [...document.querySelectorAll("main .fchip[aria-pressed=true]")].length === 2`, "the activity log with the filter set");
    if (!await evaluate(`!!document.querySelector("main .runbar a[href='#now']")`)) fail(where, "no strip with what runs on another page");
    await evaluate(`document.querySelector("main .runbar a").click()`);
    await until(`location.hash === "#now" && !document.querySelector("main .runbar")`, "the Now page from the strip");

    /* a row of a table stays a row, also while its tool runs: a style meant for something else must not reach it */
    await goTo("tools");
    await until(`!!document.querySelector("main .dl tbody tr")`, "the runs of the tools");
    const torn = await evaluate(`[...document.querySelectorAll("main .dl:not(.stack) tr")].filter(r => getComputedStyle(r).display !== "table-row").map(r => r.className)`);
    if (torn.length) fail(where, `rows of a table lost their columns: ${torn.join(", ")}`);

    await open({ lang: "en", scheme: "dark", view: "simple", ownTheme: true }, SIZES[0]);
    const pages = `[...document.querySelectorAll(".sidenav a")].map(a => a.getAttribute("href")).join(" ")`;
    if (await evaluate(pages) !== "#overview #chat #create #gallery #tools") fail(where, `the simple menu holds ${await evaluate(pages)}`);
    if (await evaluate(`!!document.querySelector("#p-storage, #p-help, #p-network")`)) fail(where, "the simple Overview shows parts of the full one");
    await click("Show all pages");
    await until(`document.querySelectorAll(".sidenav a").length > 12`, "all pages after Show all pages");
    for (const e of errors) fail(where, e);
  }

  /* on a phone everything to press is at least 44 pixels high and wide, and what one types in is 16 pixels, or the page would zoom */
  const SMALL = `(() => { const out = new Set();
    for (const e of document.querySelectorAll("button, a[href], input, select, summary, textarea")) {
      if (!e.checkVisibility({ visibilityProperty: true, opacityProperty: true }) || e.disabled) continue;
      if (e.matches("a") && getComputedStyle(e).display === "inline") continue;  // a link in a sentence
      const box = e.closest("label") || e, r = box.getBoundingClientRect(), after = getComputedStyle(box, "::before");
      const grow = after.content !== "none" && after.position === "absolute" ? [parseFloat(after.width), parseFloat(after.height)] : [0, 0];
      const w = Math.max(r.width, grow[0]), h = Math.max(r.height, grow[1]);
      if (r.width && (w < 43.5 || h < 43.5)) out.add(Math.round(w) + "x" + Math.round(h) + " " + e.tagName.toLowerCase() + "." + [...e.classList].slice(0, 4).join(".") + " in ." + (e.parentElement.className || e.parentElement.tagName));
      if (e.matches("input:not([type=checkbox], [type=radio], [type=range], [type=color]), select, textarea") && parseFloat(getComputedStyle(e).fontSize) < 16) out.add("text of " + getComputedStyle(e).fontSize + " in " + e.tagName.toLowerCase() + "." + e.className);
    }
    return [...out].slice(0, 12); })()`;
  async function phone() {
    await open({ lang: "en", scheme: "dark" }, SIZES[1]);
    for (const page of PAGES) {
      await evaluate(`location.hash = "#${page}"`);
      await until(`!!document.querySelector("main .panel") && !document.querySelector("main .waits")`, page); await sleep(250);
      for (const x of await evaluate(SMALL)) fail(`phone ${page}`, x);
    }
    await evaluate(`document.querySelector('[aria-label="Customize dashboard"]').click()`); await sleep(300);
    for (const x of await evaluate(SMALL)) fail("phone customize", x);
  }
  return { rules: () => answers().then(waiting), pages: async () => { await keyboard(); await overview(); await ownWords(); await phone(); } };
}
