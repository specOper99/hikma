// Fails when text in any theme, light or dark, has less contrast with what it stands on than WCAG 2.2 AA asks: 4.5 to 1.
// Reads the colour tokens from app.css, and the accent colours a person can pick from the interface's code.
import { readFileSync } from "node:fs";

const css = readFileSync("src/hikma/static/css/app.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const js = readFileSync("src/hikma/static/js/lib.js", "utf8");
const lin = (c) => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
const rgb = (hex) => { const h = hex.slice(1), f = h.length === 3 ? [...h].map(x => x + x) : h.match(/../g); return f.slice(0, 3).map(x => lin(parseInt(x, 16) / 255)); };
const light = ([r, g, b]) => 0.2126 * r + 0.7152 * g + 0.0722 * b;
const ratio = (a, b) => { const [x, y] = [light(a), light(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
/* oklch(from <colour> min(l, L) c h): what the light theme does with an accent that a person picked */
const lab = ([r, g, b]) => { const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b), m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b), s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s]; };
const unlab = ([L, a, b]) => { const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s, -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s].map(x => Math.min(1, Math.max(0, x))); };
const CAP = +css.match(/min\(l, ([.\d]+)\)/)[1], OLD = +css.match(/var\(--accent-pick\) (\d+)%/)[1] / 100;  // OLD: for a browser without oklch(from …)
const darken = (c) => { const [L, a, b] = lab(c); return unlab([Math.min(L, CAP), a, b]); }, darkenOld = (c) => unlab(lab(c).map(v => v * OLD));

const tokens = (block) => Object.fromEntries([...block.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{3,8})\b/g)].map(m => [m[1], m[2]]));
const kinds = { dark: tokens(css.match(/:root \{ (--k-image[^}]*)\}/)[1]), light: tokens(css.match(/:root\[data-scheme="light"\] \{ (--k-image[^}]*)\}/)[1]) };
const picks = js.match(/ACCENTS = \[([^\]]+)\]/)[1].match(/#[0-9a-f]{6}/gi);
let bad = 0, pairs = 0, least = 99;
const check = (where, name, fg, bg, on) => { const r = ratio(fg, bg); pairs++; least = Math.min(least, r); if (r < 4.5) { console.error(`${where}: ${name} on ${on} has ${r.toFixed(2)} to 1`); bad++; } };
for (const [, look, scheme, block] of css.matchAll(/:root\[data-look="(\w+)"\]\[data-scheme="(\w+)"\] \{([^}]*)\}/g)) {
  const t = { ...tokens(block), ...kinds[scheme] }, where = `${look} ${scheme}`;
  for (const on of ["bg", "panel", "panel2", "inset"]) for (const name of ["ink", "muted", "faint", "accent", "ok", "warn", "bad"]) check(where, name, rgb(t[name]), rgb(t[on]), on);
  for (const name of Object.keys(kinds[scheme])) check(where, name, rgb(t[name]), rgb(t.panel), "panel");
  const onAccent = rgb(scheme === "dark" ? "#111" : "#fff");
  check(where, "the text of a main button", onAccent, rgb(t.accent), "accent");
  for (const p of picks) for (const a of scheme === "light" ? [darken(rgb(p)), darkenOld(rgb(p))] : [rgb(p)]) {
    check(where, "the text of a main button", onAccent, a, `picked accent ${p}`);
    for (const on of ["bg", "panel", "panel2", "inset"]) check(where, `picked accent ${p}`, a, rgb(t[on]), on); }
}
if (pairs < 100) { console.error("the tokens in app.css were not found: did their layout change?"); bad++; }
if (!bad) console.log(`${pairs} pairs of text and background in every theme: at least ${least.toFixed(1)} to 1`);
process.exit(bad ? 1 : 0);
