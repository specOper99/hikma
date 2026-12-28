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
const MADE = /^c\d$|^cg$/;  // put together from a number in the page's code
const words = new Set(code.match(/[A-Za-z][\w-]*/g));
for (const c of new Set(css.replace(/\{[^{}]*\}/g, "{}").match(/\.[a-zA-Z][\w-]*/g))) if (!words.has(c.slice(1)) && !MADE.test(c.slice(1))) { console.error(`${c} is styled and no page uses it`); bad++; }
console.log(bad ? `${bad} problem(s) with classes` : `${seen.size} classes, each defined once`);
process.exit(bad ? 1 : 0);
