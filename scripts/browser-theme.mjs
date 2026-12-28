/* The theme's part of the browser test (browser-test.mjs runs it as "theme" and "large"): every setting of Customize reaches
   what it should, the theme follows the login, no other theme shows first, and the largest text fits on every page. */

/* text that runs out of its own box, where nothing cuts it off: it lies over its neighbour */
const RUNS_OVER = `(() => {
  const out = new Map(), walk = document.createTreeWalker(document.querySelector("#app"), NodeFilter.SHOW_TEXT);
  for (let n; (n = walk.nextNode());) {
    const e = n.parentElement;
    if (!n.data.trim() || !e.checkVisibility({ visibilityProperty: true, opacityProperty: true }) || e.closest(".sr, svg, select, pre, .prose")) continue;
    const range = document.createRange(); range.selectNodeContents(n);
    const text = range.getBoundingClientRect(); let box = e;
    while (box.parentElement && getComputedStyle(box).display === "inline") box = box.parentElement;
    if (!text.width || getComputedStyle(box).overflowX !== "visible") continue;
    const b = box.getBoundingClientRect(), by = Math.max(text.right - b.right, b.left - text.left);
    if (by > 2) out.set(box.className || box.tagName, "“" + n.data.trim().slice(0, 30) + "” by " + Math.round(by) + "px in " + (box.className || box.tagName));
  }
  return [...out.values()].slice(0, 5); })()`;

/* text as it goes into a program: nothing in it can end the string or the script around it */
export const quoted = (text) => JSON.stringify(text).replace(/[<>\u2028\u2029]/g, c => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"));

export function themeTests({ send, evaluate, until, fail, click, open, visit, sleep, base, errors, SIZES, PAGES }) {
  const root = (code) => evaluate(`(() => { const r = document.documentElement, css = getComputedStyle(r); return ${code}; })()`);
  /* a slow machine draws later: ask again for three seconds before calling it wrong */
  const same = async (what, code, want) => {
    let got;
    for (const end = Date.now() + 3000; Date.now() < end; await sleep(100)) if (JSON.stringify(got = await root(code)) === JSON.stringify(want)) return;
    fail("theme", `${what}: ${JSON.stringify(got)}, not ${JSON.stringify(want)}`);
  };
  const sheet = async () => { if (await evaluate(`!!document.querySelector("dialog.sheet[open]")`)) return; await click("Customize"); await until(`!!document.querySelector("dialog.sheet[open] .looks")`, "the Customize panel"); };
  /* press a button of one setting: its group is named after it */
  const choose = async (group, words) => {
    await sheet();
    const done = await evaluate(`(() => { const g = [...document.querySelectorAll("dialog.sheet [role=group]")].find(g => g.getAttribute("aria-label") === ${quoted(group)});
      const b = g && [...g.querySelectorAll("button")].find(b => (b.innerText + " " + (b.getAttribute("aria-label") || "")).includes(${quoted(words)})); if (b) b.click(); return !!b; })()`);
    if (!done) fail("theme", `no button "${words}" for ${group}`);
    await sleep(200);
  };
  const saved = async () => (await (await fetch(base + "/api/prefs")).json()).theme || {};
  /* what is drawn and not styled: a chart is a canvas, so its picture has to change */
  const chart = () => evaluate(`(() => { const c = document.querySelector("main .uplot canvas"); return c ? c.toDataURL().length + ":" + c.toDataURL().slice(-400) : null; })()`);

  async function settings() {
    await open({ lang: "en", scheme: "dark" }, SIZES[0]);
    await until(`!!document.querySelector("main .uplot canvas")`, "a chart");
    errors.length = 0;
    await sheet();
    await choose("Appearance", "Light");
    await same("Light", `[r.dataset.scheme, css.colorScheme]`, ["light", "light"]);
    await same("the bar of the browser", `document.querySelector('meta[name="theme-color"]').content`, await root(`css.getPropertyValue("--bg").trim()`));
    await choose("Look", "Paper");
    await same("Paper", `[r.dataset.look, getComputedStyle(document.querySelector("dialog.sheet")).backgroundColor]`, ["paper", "rgb(255, 253, 248)"]);
    await choose("Appearance", "Dark");
    await choose("Look", "Terminal");
    await same("another look for the night", `r.dataset.look`, "terminal");
    await choose("Appearance", "Light");
    await same("the look of the day stays", `r.dataset.look`, "paper");
    await choose("Appearance", "Auto");
    if (await evaluate(`document.querySelectorAll("dialog.sheet .looks").length`) !== 2) fail("theme", "Auto does not offer a look for the day and one for the night");
    await choose("Appearance", "Dark");

    /* the accent reaches a chart, a native control and the icon; a colour nobody can read is corrected, and it says so */
    const before = await chart(), icon = await root(`document.querySelector("link[rel=icon]").href`);
    await choose("Accent colour", "#38d0e8");
    await sleep(900);
    await same("the accent", `css.getPropertyValue("--accent").trim()`, "#38d0e8");
    if (await chart() === before) fail("theme", "the charts keep the old accent");
    if (await root(`document.querySelector("link[rel=icon]").href`) === icon) fail("theme", "the icon keeps the old accent");
    await same("a native control", `getComputedStyle(document.querySelector("dialog.sheet .checks input")).accentColor`, "rgb(56, 208, 232)");
    await evaluate(`(() => { const i = document.querySelector("dialog.sheet input[type=color]"); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(i, "#101060"); i.dispatchEvent(new Event("input", { bubbles: true })); })()`);
    await sleep(300);
    if (await root(`hikmaTheme.ratio(css.getPropertyValue("--accent").trim(), css.getPropertyValue("--panel").trim()) < 4.5`)) fail("theme", "a dark accent on a dark page is not made lighter");
    if (!(await evaluate(`document.querySelector("dialog.sheet").innerText`)).includes("Made a little lighter")) fail("theme", "the panel does not say that the accent was changed");

    await choose("Contrast", "High");
    await same("high contrast", `[r.dataset.contrast, css.getPropertyValue("--ink").trim()]`, ["high", "#ffffff"]);
    const small = await root(`parseFloat(getComputedStyle(document.querySelector("dialog.sheet .setting > span")).fontSize)`);
    await choose("Text size", "125%");
    await same("text of 125%", `Math.abs(parseFloat(getComputedStyle(document.querySelector("dialog.sheet .setting > span")).fontSize) / ${small} - 1.25) < .01`, true);
    await choose("Corners", "Sharp");
    await same("sharp corners", `getComputedStyle(document.querySelector("main .panel")).borderTopLeftRadius`, "2px");
    await choose("Spacing", "Compact");
    await same("compact", `[r.dataset.density, css.getPropertyValue("--gap").trim()]`, ["compact", "10px"]);
    await choose("Motion", "Reduced");
    await same("motion", `[r.dataset.motion, getComputedStyle(document.querySelector("dialog.sheet .btn")).transitionDuration]`, ["reduced", "0s"]);
    await evaluate(`document.querySelector('dialog.sheet input[aria-label="Colours for kinds"]').click()`);
    await sleep(200);
    await same("no colours for kinds", `css.getPropertyValue("--k-video").trim() === css.getPropertyValue("--muted").trim()`, true);

    /* it goes with the login: another browser of the same person has it, and has it before anything is drawn */
    await until(`fetch("/api/prefs").then(r => r.json()).then(d => d.theme?.kinds === false)`, "the theme to be saved with the login");
    await evaluate(`localStorage.clear()`);
    const { identifier } = await send("Page.addScriptToEvaluateOnNewDocument", { source: `new MutationObserver((_, o) => { if (document.body) { window.firstLook = { ...document.documentElement.dataset }; o.disconnect(); } }).observe(document, { childList: true, subtree: true });` });
    await send("Page.reload");
    await until(`!!document.querySelector("main .panel")`, "the Overview page in a second browser");
    await send("Page.removeScriptToEvaluateOnNewDocument", { identifier });
    const first = await evaluate(`window.firstLook`);
    if (first?.look !== "terminal" || first.contrast !== "high") fail("theme", `another theme shows first in a second browser: ${JSON.stringify(first)}`);
    await same("the theme in a second browser", `[r.dataset.look, r.dataset.contrast, r.dataset.corners, r.style.getPropertyValue("--size")]`, ["terminal", "high", "sharp", "1.25"]);

    /* a change made elsewhere arrives by itself, but not on a device with a theme of its own */
    const elsewhere = (theme) => fetch(base + "/api/prefs", { method: "POST", headers: { "Content-Type": "application/json", "X-Hikma": "1" }, body: JSON.stringify({ theme }) });
    await elsewhere({ look: "paper", scheme: "light" });
    await until(`document.documentElement.dataset.look === "paper" && document.documentElement.dataset.scheme === "light"`, "a theme changed on another device", 10000);
    await sheet();
    await evaluate(`document.querySelector('dialog.sheet input[aria-label="Only on this device"]').click()`);
    await choose("Look", "Instrument");
    await sleep(700);
    if ((await saved()).look !== "paper") fail("theme", "a device with a theme of its own changed the theme of the others");
    await evaluate(`document.querySelector('dialog.sheet input[aria-label="Only on this device"]').click()`);
    await until(`document.documentElement.dataset.look === "paper"`, "the shared theme to come back");

    await click("Reset", `document.querySelector("dialog.sheet")`);
    await click("Reset", `document.querySelector("dialog.confirm")`);
    await until(`document.documentElement.dataset.look === "instrument"`, "Reset to bring the standard theme back");
    await until(`fetch("/api/prefs").then(r => r.json()).then(d => d.theme?.look === "instrument")`, "Reset to be saved");
    await evaluate(`document.querySelector("dialog.sheet").close()`);

    /* a change made here while the shared theme is on its way is the newer one and stays */
    await evaluate(`(() => { const real = window.fetch; window.fetch = async (u, o) => { const r = await real(u, o); if (String(u).endsWith("/prefs") && !o?.body) { window.held = (window.held || 0) + 1; await new Promise(f => setTimeout(f, 1500)); window.fetch = real; } return r; }; })()`);
    await elsewhere({ look: "terminal", scheme: "dark" });
    await until("window.held", "the page to ask for the theme changed elsewhere", 10000);
    await sheet();
    await choose("Corners", "Round");
    await sleep(2200);
    await same("a change made while an older theme was on its way", "r.dataset.corners", "round");
    await until(`fetch("/api/prefs").then(r => r.json()).then(d => d.theme?.corners === "round")`, "that change to be saved");
    await evaluate(`document.querySelector("dialog.sheet").close()`);
    await elsewhere({});
    await until(`document.documentElement.dataset.look === "instrument"`, "the standard theme again", 10000);

    /* what the device asks for */
    const media = (features) => send("Emulation.setEmulatedMedia", { features });
    await media([{ name: "prefers-contrast", value: "more" }, { name: "prefers-color-scheme", value: "light" }]);
    await sleep(300);
    await same("a device that asks for more contrast, by day", `[r.dataset.contrast, r.dataset.scheme]`, ["high", "light"]);
    await media([{ name: "forced-colors", value: "active" }]);
    await sleep(300);
    await same("Windows high contrast marks what is pressed", `getComputedStyle(document.querySelector('main [aria-pressed="true"]')).outlineStyle`, "solid");
    await media([]);
    for (const e of errors) fail("theme", e);
  }

  /* the 3D viewer reads its colours too: its stage stays dark in a light theme */
  async function viewer() {
    await open({ lang: "en", scheme: "light" }, SIZES[0]);
    await visit("gallery", "theme viewer");
    await until(`document.querySelectorAll("main .cards > *").length > 2`, "the Gallery's cards");
    await evaluate(`[...document.querySelectorAll("main .cards > *")].find(c => c.innerText.includes("vase")).click()`);
    await until(`!!document.querySelector("dialog.viewer .m3d")`, "the 3D viewer");
    await same("the stage of the 3D viewer", `getComputedStyle(document.querySelector("dialog.viewer .m3d")).backgroundColor`, "rgb(27, 28, 30)");
  }

  async function guides() {
    errors.length = 0;
    await evaluate(`localStorage.setItem("hikma.prefs", JSON.stringify({ look: "paper", scheme: "light", ownTheme: true }))`);
    for (const doc of ["user-guide", "setup", "tools", "troubleshooting", "strix-halo", "mcp", "api", "design", "architecture", "releasing"]) {
      await send("Page.navigate", { url: `${base}/guide.html?doc=${doc}` });
      await until(`document.querySelectorAll(".guide main h1").length === 1 && document.querySelectorAll(".guide main > *").length > 5`, `the guide ${doc}`);
      const got = await evaluate(`({ look: document.documentElement.dataset.look, marks: document.querySelector(".guide main").innerText.match(/\\*\\*|\\]\\(|^#+ |^\\|/m)?.[0], over: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        dead: [...document.querySelectorAll('.guide a[href^="#"]')].filter(a => !document.getElementById(decodeURIComponent(a.hash.slice(1)))).map(a => a.hash) })`);
      if (got.look !== "paper") fail(`guide ${doc}`, "it does not wear the theme");
      if (got.marks) fail(`guide ${doc}`, `Markdown is left in the text: ${got.marks}`);
      if (got.over > 1) fail(`guide ${doc}`, `it scrolls sideways by ${got.over}px`);
      if (got.dead.length) fail(`guide ${doc}`, `links to nowhere: ${got.dead.join(", ")}`);
    }
    for (const e of errors) fail("guides", e);
  }

  return {
    async theme() { await settings(); await viewer(); await guides(); },
    /* the widest letters at the largest size, on every page: nothing lies over its neighbour, nothing scrolls sideways */
    async large() {
      for (const size of SIZES) {
        await open({ lang: "en", scheme: "dark", look: "terminal", size: 125 }, size);
        for (const page of PAGES) {
          const where = `large text ${size.name} ${page}`;
          await visit(page, where);
          for (const f of await evaluate(RUNS_OVER)) fail(where, `text runs out of its box: ${f}`);
        }
      }
    },
  };
}
