// Fails when the same selector is styled twice at the top level of app.css (outside @media).
// Two features sharing a class name silently change each other's layout; this catches it in CI.
// Also fails on a class that no page uses any more: styles left behind by a change.
import { readFileSync, readdirSync } from "node:fs";

const css = readFileSync("src/hikma/static/css/app.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, m => m.replace(/[^\n]/g, " "));
const seen = new Map();
let depth = 0, start = 0, bad = 0;
const lineAt = (i) => css.slice(0, i).split("\n").length;
for (let i = 0; i < css.length; i++) {
  if (css[i] === "{") {
    if (depth === 0) {
      const sel = css.slice(start, i).trim();
      if (!sel.startsWith("@")) for (const s of sel.split(",").map(x => x.trim().replace(/\s+/g, " "))) {
        // only layout-owning selectors: a class on its own (".field"), not ".a .b" refinements
        if (!/^\.[\w-]+$/.test(s)) continue;
        if (sel.includes(",")) continue; // shared resets such as ".a, .b { min-width: 0 }"
        const at = lineAt(i);
        if (seen.has(s)) { console.error(`${s} is defined at line ${seen.get(s)} and again at line ${at}`); bad++; } else seen.set(s, at);
      }
    }
    depth++;
  } else if (css[i] === "}") { depth--; if (depth === 0) start = i + 1; }
}
const dir = "src/hikma/static/", code = [readFileSync(dir + "index.html", "utf8"), ...["js/", "js/pages/", "vendor/"].flatMap(d => readdirSync(dir + d).filter(f => f.endsWith(".js")).map(f => readFileSync(dir + d + f, "utf8")))].join("\n");
const MADE = /^c\d$/;  // put together from a number in the page's code
const words = new Set(code.match(/[A-Za-z][\w-]*/g));
for (const c of new Set(css.replace(/\{[^{}]*\}/g, "{}").match(/\.[a-zA-Z][\w-]*/g))) if (!words.has(c.slice(1)) && !MADE.test(c.slice(1))) { console.error(`${c} is styled and no page uses it`); bad++; }
/* A colour belongs in a token, so that every theme can change it. What was here before this check is a debt: the number
   may only fall. When it does, lower it. */
const rules = css.replace(/(?:^|(?<=[\n;}]))\s*(?::root|\[data-)[^{}]*\{[^{}]*\}/g, m => m.replace(/[^\n]/g, " "));
const loose = [...rules.matchAll(/#[0-9a-fA-F]{3,8}\b(?=[^{}]*\})|\b(?:rgb|hsl)a?\([^)]*\)/g)];
for (const m of loose) { console.error(`line ${lineAt(m.index)}: ${m[0]} is a colour outside the tokens at the top`); bad++; }
/* One scale: seven sizes of text (--t1 to --t7, which also follow the reader's text size) and nine steps of space.
   1px is a hairline, and more than 28px keeps room for something, such as the icon in a field. docs/design.md says when to use which. */
const STEPS = new Set([0, 1, 2, 4, 6, 8, 10, 12, 14, 20, 28]);
for (const m of rules.matchAll(/(?<![\w-])font(?:-size)?:[^;}]*?(?<![\w-])([\d.]+)px/g)) if (!/max\(16px/.test(m[0])) { console.error(`line ${lineAt(m.index)}: text of ${m[1]}px is not on the scale: use --t1 to --t7`); bad++; }
for (const m of rules.matchAll(/(?<![\w-])(?:padding|margin|gap|row-gap|column-gap)[a-z-]*:([^;}]*)/g)) for (const n of m[1].matchAll(/(?<![\w.])([\d.]+)px/g))
  if (+n[1] <= 28 && !STEPS.has(+n[1])) { console.error(`line ${lineAt(m.index)}: a space of ${n[1]}px is not on the scale: ${[...STEPS].join(", ")}`); bad++; }
/* start and end, never left and right: the page is mirrored in Arabic, Kurdish and Urdu */
for (const m of css.matchAll(/(?<![\w-])(?:(?:left|right|(?:margin|padding|border|scroll-margin)-(?:left|right)[a-z-]*):|(?:text-align|float|clear): *(?:left|right))/g)) {
  console.error(`line ${lineAt(m.index)}: "${m[0]}" is a side of the screen: use start or end`); bad++; }
console.log(bad ? `${bad} problem(s) with styles` : `${seen.size} classes, each defined once`);
process.exit(bad ? 1 : 0);
