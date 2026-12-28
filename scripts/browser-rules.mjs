/* The rules of how the dashboard answers (browser-test.mjs runs it as "rules"): a message appears where you acted, a problem
   stays and says what to do, what was removed can be put back, and waiting shows only when there is some. */
export function rulesTests({ send, evaluate, until, fail, click, open, sleep, base, errors, SIZES }) {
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
  return { async rules() { await answers(); await waiting(); } };
}
