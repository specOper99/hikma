// The theme (js/theme.js): readable colours for any accent, and whose settings win.
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { Store, random } from "./page.mjs";

const T = globalThis.hikmaTheme;
const colour = (r) => "#" + Array.from({ length: 6 }, () => r.pick([..."0123456789abcdef"])).join("");
let asked = [];
globalThis.matchMedia = (q) => ({ matches: asked.includes(q) });
beforeEach(() => { asked = []; globalThis.localStorage = new Store(); globalThis.document = { documentElement: { dataset: {} } }; });

test("contrast is counted as WCAG does", () => {
  assert.equal(T.ratio("#000000", "#ffffff").toFixed(2), "21.00");
  assert.equal(T.ratio("#777777", "#ffffff").toFixed(2), "4.48");
  assert.equal(T.ratio("#fff", "#ffffff"), 1);
});
test("a colour that can be read already is not touched", () => assert.equal(T.fit("#38d0e8", ["#101418"], 4.5, true), "#38d0e8"));
test("any accent becomes readable on every surface, in the light and in the dark", () => {
  for (let i = 0, r = random("accent"); i < 400; i++) {
    const dark = r.next() < 0.5, behind = dark ? ["#0b0d0f", "#14181c", "#1e252b"] : ["#ffffff", "#f3f1ec", "#e9e6df"];
    const want = r.pick([4.5, 7]), got = T.fit(colour(r), behind, want, dark);
    assert.match(got, /^#[0-9a-f]{6}$/);
    for (const b of behind) assert.ok(T.ratio(got, b) >= want, `${got} on ${b}`);
  }
});
test("the scheme and the contrast follow the device until the person says otherwise", () => {
  assert.deepEqual([T.resolve({}).dark, T.resolve({}).high], [false, false]);
  asked = ["(prefers-color-scheme: dark)", "(prefers-contrast: more)"];
  assert.deepEqual([T.resolve({}).dark, T.resolve({}).high], [true, true]);
  assert.deepEqual([T.resolve({ scheme: "light", contrast: "normal" }).dark, T.resolve({ contrast: "normal" }).high], [false, false]);
});
test("a look for the night is worn only in the dark", () => {
  assert.equal(T.resolve({ look: "paper", night: "terminal", scheme: "dark" }).shown, "terminal");
  assert.equal(T.resolve({ look: "paper", night: "terminal", scheme: "light" }).shown, "paper");
  assert.equal(T.resolve({ look: "gone", night: "gone", scheme: "dark" }).shown, "instrument");
});
test("the person's own theme wins over what this browser kept, unless this device has one of its own", () => {
  document.documentElement.dataset.prefs = JSON.stringify({ theme: { look: "paper", size: 110 }, at: 5 });
  localStorage.setItem("hikma.prefs", JSON.stringify({ look: "terminal", density: "compact", range: 900 }));
  assert.deepEqual([T.first().look, T.first().size, T.first().density, T.first().range], ["paper", 110, "compact", undefined]);
  localStorage.setItem("hikma.prefs", JSON.stringify({ look: "terminal", ownTheme: true }));
  assert.deepEqual([T.first().look, T.first().size], ["terminal", 100]);
});
test("a damaged store or page gives the theme everyone starts with", () => {
  localStorage.setItem("hikma.prefs", "{not json"); document.documentElement.dataset.prefs = "neither";
  assert.deepEqual(T.first(), T.DEFAULTS);
  localStorage.setItem("hikma.prefs", "null");
  assert.deepEqual(T.first(), T.DEFAULTS);
});
