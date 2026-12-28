// Fails when what a browser fetches to open the dashboard grows past its budget (compressed, without fonts and languages).
// A phone on a slow line opens Hikma too. Raise a number only on purpose, with the reason in the commit.
import { readFileSync, readdirSync } from "node:fs";
import { gzipSync } from "node:zlib";

const root = "src/hikma/static/", KB = 1024;
const list = (d) => readdirSync(root + d).filter(f => /\.(js|css|svg)$/.test(f)).map(f => d + f);
const parts = [["our own code", [...list("js/"), ...list("js/pages/")], 150], ["styles", list("css/"), 21], ["libraries", list("vendor/"), 28], ["page and icons", ["index.html", "icons.svg"], 6.5]];
let bad = 0, all = 0;
for (const [name, files, budget] of parts) {
  const size = files.reduce((n, f) => n + gzipSync(readFileSync(root + f), { level: 9 }).length, 0) / KB;
  all += size;
  if (size > budget) { console.error(`${name}: ${size.toFixed(1)} KB, the budget is ${budget} KB`); bad++; }
}
if (!bad) console.log(`${all.toFixed(0)} KB compressed: within the budget`);
process.exit(bad ? 1 : 0);
