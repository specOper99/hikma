// Words, numbers and guides: js/lib.js, js/markdown.js and js/i18n.js.
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { Store, draw, js, random, text } from "./page.mjs";

const lib = await import(js("lib.js")), md = await import(js("markdown.js")), i18n = await import(js("i18n.js"));
beforeEach(() => { globalThis.localStorage = new Store(); globalThis.sessionStorage = new Store(); });

/* ---- numbers ---- */
test("sizes", () => {
  assert.deepEqual([0, 5e5, 1.5e9, 2.34e12].map(lib.GB), ["1 MB", "1 MB", "1.5 GB", "2.34 TB"]);
  assert.deepEqual([lib.GiB(2 ** 31), lib.MB(5 * 2 ** 20), lib.MB(3 * 2 ** 30)], ["2.0", "5 MiB", "3.0 GiB"]);
  assert.deepEqual([null, 10, 2500, 3.2e6, 4e9].map(lib.rate), ["–", "10 B/s", "3 kB/s", "3.2 MB/s", "4.0 GB/s"]);
  assert.deepEqual([null, 999, 12345, 2.5e6].map(lib.fmtN), ["–", "999", "12.3k", "2.5M"]);
});
test("times", () => {
  assert.deepEqual([4.4, 75, 3700].map(lib.dur), ["4 s", "1 min 15 s", "1 h 2 min"]);
  assert.deepEqual([59, 3660, 90000].map(lib.uptime), ["0m", "1h 1m", "1d 1h"]);
  const back = (s) => Date.now() / 1000 - s;
  assert.deepEqual([5, 600, 7200].map(s => lib.ago(back(s))), ["just now", "10 min ago", "2 h ago"]);
  assert.deepEqual([0, back(5), back(600), back(7200), back(3 * 86400)].map(lib.upFor), ["", "just started", "up 10 min", "up 2 h", "up 3 days"]);
});

/* ---- the state of things ---- */
test("the word for a service", () => {
  const word = (v) => lib.svcState(v)[1];
  assert.deepEqual([{ active: "active" }, { active: "active", healthy: false }, { active: "active", sub: "waiting" }, { active: "activating" }].map(word),
    ["running", "starting", "on", "starting"]);
  assert.deepEqual(["deactivating", "failed", "missing", "inactive"].map(active => word({ active })), ["stopping", "failed", "missing", "stopped"]);
});
test("an address names a page, and anything else is the overview", () => {
  assert.deepEqual(["#models?files.sort=-size", "#stats", "#gone", ""].map(lib.pageOf), ["models", "stats", "overview", "overview"]);
});
test("pages and modes that need something hide without it", () => {
  const bare = { services: [], tools: { n: 0 } }, full = { services: [{ name: "comfyui" }], tools: { n: 2 } };
  const ids = (S) => lib.pagesFor(S).map(p => p[0]);
  assert.ok(!ids(bare).includes("create") && !ids(bare).includes("tools") && ids(full).includes("create") && ids(full).includes("tools"));
  assert.deepEqual([lib.modesFor(bare).length, lib.modesFor(full).length], [3, 4]);
});
test("a mode asks first only when it takes something away", () => {
  const S = { models: [{ id: "m", name: "Model Name 7B", status: "loaded" }], comfy: { running: false } };
  assert.match(lib.modeConfirm(S, "video").text, /unloads Model Name 7B/);
  assert.equal(lib.modeConfirm({ ...S, models: [] }, "video"), null);
  assert.ok(lib.modeConfirm(S, "off").danger);
  assert.equal(lib.modeConfirm(S, "chat"), null);
  assert.ok(lib.modeConfirm({ ...S, comfy: { running: true } }, "chat"));
});
test("layout settings of an older version get the panels that are new, and lose those that are gone", () => {
  const all = lib.DEFAULTS.panels.map(p => p.id);
  localStorage.setItem("hikma.prefs", JSON.stringify({ panels: [{ id: all[2], show: false, span: 4 }, { id: "gone", show: true }], range: 900 }));
  const p = lib.loadPrefs();
  assert.deepEqual([p.panels.map(x => x.id).sort(), p.range], [[...all].sort(), 900]);
  assert.equal(p.panels.find(x => x.id === all[2]).show, false);
});
test("a browser that keeps nothing still works", () => {
  localStorage.full = true;
  assert.equal(lib.lsSet("k", 1), false);
  assert.equal(lib.lsGet("k", "nothing"), "nothing");
  localStorage.items.set("k", "{broken");
  assert.equal(lib.lsGet("k", "nothing"), "nothing");
});
test("a message for the next page is read once", () => {
  lib.go("create", { template: "x" });
  assert.equal(location.hash, "#create");
  assert.deepEqual([lib.takeGoto(), lib.takeGoto()], [{ template: "x" }, null]);
});

/* ---- guides ---- */
test("headings, lists, tables and code", () => {
  const b = md.blocks("# One `x`\n\nText that\ngoes on.\n\n- a\n  more\n  1. b\n- c\n\n| h | `a|b` |\n|---|---|\n| 1 | x \\| y |\n\n```sh\n# not a heading\n```\n# One x");
  assert.deepEqual(b.map(x => Object.keys(x)[0]), ["heading", "text", "items", "head", "code", "heading"]);
  assert.deepEqual([b[0].id, b[5].id, b[1].text], ["one-x", "one-x-1", "Text that goes on."]);
  assert.deepEqual([b[2].items.length, b[2].items[0].text, b[2].items[0].under[0].ordered], [2, "a more", true]);
  assert.deepEqual([b[3].head, b[3].rows, b[4].code], [["h", "`a|b`"], [["1", "x | y"]], "# not a heading"]);
});
test("a comment is not shown, and leaves nothing of itself behind", () => {
  assert.deepEqual(md.blocks("a <!-- b\n\nc --> d\n\n<!-- e -->\nf <!-- never closed").map(x => x.text), ["a  d", "f"]);
});
test("marks in a line", () => {
  assert.deepEqual(md.inline("a **b** `c*d*` *e* [f [g]](h#i) 2*3*4"),
    ["a ", { bold: "b" }, " ", { code: "c*d*" }, " ", { em: "e" }, " ", { link: "h#i", text: "f [g]" }, " 2*3*4"]);
});
test("no text loses words or runs without an end", () => {
  for (let i = 0, r = random("guide"); i < 1500; i++) {
    const t = Array.from({ length: r.whole(7) }, () => r.pick(["", "  ", "# ", "- ", "1. ", "| ", "|---|", "```", "> "]) + r.word() + " " + r.word()).join("\n");
    assert.ok(Array.isArray(md.blocks(t)));
    const back = md.inline(t).map(x => typeof x === "string" ? x : x.code ?? x.bold ?? x.em ?? x.text).join("");
    const letters = (s) => s.replace(/\]\([^)]*\)/g, "").replace(/[^A-Za-z]/g, "");
    if (!t.includes("](")) assert.equal(letters(back), letters(t));
  }
});

/* ---- languages (the rules for one phrase and every file: scripts/check-i18n.mjs) ---- */
test("a correction is kept, must keep the parts in brackets, and goes when it is taken back", () => {
  globalThis.document = { body: {}, createTreeWalker: () => ({ nextNode: () => null }) };
  i18n.load({ "Load {a}": "L {a}" });
  assert.match(i18n.setCorrection("Load {a}", "Charger"), /curly brackets/);
  assert.equal(i18n.setCorrection("Load {a}", "Charger {a}"), null);
  assert.deepEqual([i18n.tr("Load x"), i18n.corrections()], ["Charger x", { "Load {a}": "Charger {a}" }]);
  assert.equal(i18n.setCorrection("Load {a}", null), null);
  assert.deepEqual(i18n.corrections(), {});
  localStorage.full = true;
  assert.match(i18n.setCorrection("Load {a}", "Charger {a}"), /could not save/);
});
test("a phrase nobody translated is remembered for the translators, and shown in English", () => {
  i18n.load({ Stop: "S" });
  assert.deepEqual([i18n.tr("Never seen 12"), i18n.unseen()], ["Never seen 12", ["Never seen {0}"]]);
});
test("no name can upset the language layer", () => {
  i18n.load({ "Load {a}?": "[{a}]", "{0} of {1}": "{1}/{0}", "Stop {a} on {b}": "{b}: {a}" });
  for (let i = 0, r = random("phrase"); i < 1500; i++) {
    const name = r.word();
    if (!/[A-Za-z0-9]/.test(name) || name !== name.trim()) continue;
    assert.equal(i18n.tr(`Load ${name}?`), `[${name}]`);
  }
});

/* ---- a drawing ---- */
test("an icon that stands alone has words, one beside words is silent", () => {
  const [alone] = draw(lib.html ? null : lib.I({ n: "play", label: "Start" })), [beside] = draw(lib.I({ n: "play" }));
  assert.deepEqual([alone.props.role, alone.props["aria-label"], alone.props["aria-hidden"] ?? null], ["img", "Start", null]);
  assert.equal(beside.props["aria-hidden"], "true");
  assert.equal(text([beside]), "");
});
