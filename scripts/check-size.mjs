// Fails when what a browser fetches to open the dashboard grows past its budget (compressed, without fonts and languages).
// A phone on a slow line opens Hikma too. Raise a number only on purpose, with the reason in the commit.
import { readFileSync, readdirSync } from "node:fs";
import { join, posix } from "node:path";
import { gzipSync } from "node:zlib";

const root = "src/hikma/static/", KB = 1024;
const list = (d) => readdirSync(root + d).filter(f => /\.(js|css|svg)$/.test(f)).map(f => d + f);
/* what app.js imports, and what those import, is fetched before anything shows; the rest (pages, viewers) follows when it is needed */
const first = new Set(), add = (f) => { if (first.has(f)) return; first.add(f);
  for (const m of readFileSync(join(root, f), "utf8").matchAll(/^import [^;]*? from "([^"]+)";/gm)) add(posix.join(posix.dirname(f), m[1])); };
add("js/theme.js"); add("js/first.js"); add("js/app.js");
const rest = [...list("js/"), ...list("js/pages/")].filter(f => !first.has(f) && f !== "js/guide.js");
const parts = [["our own code to start", [...first], 62], ["pages, fetched when opened", rest, 115], ["styles", list("css/"), 23], ["libraries", list("vendor/"), 28], ["page and icons", ["index.html", "icons.svg"], 6.5]];
let bad = 0, all = 0;
for (const [name, files, budget] of parts) {
  const size = files.reduce((n, f) => n + gzipSync(readFileSync(root + f), { level: 9 }).length, 0) / KB;
  all += size;
  if (size > budget) { console.error(`${name}: ${size.toFixed(1)} KB, the budget is ${budget} KB`); bad++; }
}
if (!bad) console.log(`${all.toFixed(0)} KB compressed: within the budget (${parts.map(([n, f]) => `${n} ${(f.reduce((s, x) => s + gzipSync(readFileSync(root + x), { level: 9 }).length, 0) / KB).toFixed(1)}`).join(", ")})`);
process.exit(bad ? 1 : 0);
