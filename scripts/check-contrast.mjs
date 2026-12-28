// Fails when text in any theme has less contrast with what it stands on than WCAG 2.2 AA asks (4.5 to 1), or 7 to 1 in
// high contrast; and when the edge of a control has less than 2 to 1, or 3 to 1 in high contrast. Reads the tokens from
// app.css, and puts the accents a person can pick, and many they might, through the same code that the page uses (theme.js).
import { readFileSync } from "node:fs";
import { runInThisContext } from "node:vm";

runInThisContext(readFileSync("src/hikma/static/js/theme.js", "utf8"));
const { ACCENTS, LOOKS, fit, ratio } = globalThis.hikmaTheme;
const css = readFileSync("src/hikma/static/css/app.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const tokens = (block) => Object.fromEntries([...(block || "").matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{3,8})\b/g)].map(m => [m[1], m[2]]));
const all = (selector) => Object.assign({}, ...[...css.matchAll(new RegExp("(?:^|\\n)" + selector.replace(/[[\]"=\\]/g, "\\$&") + "\\s*\\{([^}]*)\\}", "g"))].map(m => tokens(m[1])));
const BEHIND = ["bg", "panel", "panel2", "inset"], KINDS = ["k-image", "k-video", "k-audio", "k-3d", "k-text"];
/* any colour a person might pick: a grid over all of them, black and white included */
const ANY = [0, 85, 170, 255].flatMap(r => [0, 85, 170, 255].flatMap(g => [0, 85, 170, 255].map(b => "#" + [r, g, b].map(x => x.toString(16).padStart(2, "0")).join(""))));
let bad = 0, pairs = 0;
const least = {};
const check = (where, name, colour, on, onName, want, group) => {
  const r = colour && on ? ratio(colour, on) : 0; pairs++; least[group] = Math.min(least[group] ?? 99, r);
  if (r < want) { console.error(`${where}: ${name} on ${onName} has ${r.toFixed(2)} to 1, not ${want}`); bad++; }
};
for (const look of Object.keys(LOOKS)) for (const scheme of ["dark", "light"]) for (const high of [false, true]) {
  const mine = `[data-look="${look}"][data-scheme="${scheme}"]`, light = scheme === "light";
  const t = { ...all(":root"), ...(light ? all(':root[data-scheme="light"]') : {}), ...all(mine) };
  if (high) Object.assign(t, all(`[data-contrast="high"][data-scheme="${scheme}"]`), all(`[data-contrast="high"]${mine}`));
  const where = `${look} ${scheme}${high ? " high contrast" : ""}`, text = high ? 7 : 4.5, edge = high ? 3 : 2, group = high ? "high" : "normal";
  for (const on of BEHIND) {
    for (const name of ["ink", "muted", "faint", "accent", "ok", "warn", "bad"]) check(where, name, t[name], t[on], on, text, group);
    check(where, "the edge of a control", t.ctl, t[on], on, edge, group + " edge");
  }
  for (const name of KINDS) check(where, name, t[name], t.panel, "panel", text, group);
  check(where, "the text of a red button", t["on-bad"], t.bad, "bad", 4.5, group);
  check(where, "the text of a main button", t["on-accent"], t.accent, "accent", 4.5, group);
  const behind = BEHIND.map(n => t[n]);
  for (const pick of [...ACCENTS, ...ANY]) {
    const shown = fit(pick, behind, text, !light);
    for (const on of BEHIND) check(where, `accent ${pick}, shown as ${shown},`, shown, t[on], on, text, "picked " + group);
    check(where, `the text of a main button in ${pick}`, t["on-accent"], shown, shown, 4.5, "picked " + group);
  }
}
if (pairs < 3000) { console.error("the tokens in app.css were not found: did their layout change?"); bad++; }
if (!bad) console.log(`${pairs} pairs in every look, light and dark: text at least ${least.normal.toFixed(1)} to 1 (high contrast ${least.high.toFixed(1)}), edges of controls ${least["normal edge"].toFixed(1)} (${least["high edge"].toFixed(1)})`);
process.exit(bad ? 1 : 0);
