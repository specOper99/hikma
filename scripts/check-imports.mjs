// Fails if any `import { a, b } from "./x.js"` names something x.js does not export, if a file uses a component or a
// function of another module without importing it (seen only when that part of a page is drawn), or imports one it never uses.
// No dependencies: a regex pass is enough for this code base's import style.
import { readFileSync, readdirSync, statSync } from "node:fs";
import { dirname, join, resolve } from "node:path";

const root = resolve("src/hikma/static/js");
const files = [];
(function walk(d) { for (const f of readdirSync(d)) { const p = join(d, f); statSync(p).isDirectory() ? walk(p) : p.endsWith(".js") && files.push(p); } })(root);

const exportsOf = (file) => {
  const src = readFileSync(file, "utf8");
  const names = new Set([...src.matchAll(/^export (?:async function|function|const|let|class) ([\w$]+)/gm)].map(m => m[1]));
  for (const m of src.matchAll(/^export const \{([^}]+)\}/gm)) m[1].split(",").forEach(n => names.add(n.trim()));
  return names;
};

let bad = 0;
for (const f of files) {
  for (const m of readFileSync(f, "utf8").matchAll(/^import \{([^}]+)\} from "([^"]+)";/gm)) {
    const target = resolve(dirname(f), m[2]);
    const have = exportsOf(target);
    for (const name of m[1].split(",").map(s => s.trim()).filter(Boolean)) {
      if (!have.has(name)) { console.error(`${f.replace(root + "/", "")}: ${name} is not exported by ${m[2]}`); bad++; }
    }
  }
}
/* later(() => import("./x.js"), "Name"), with the import written there or kept in a constant of the same file */
for (const f of files) {
  const src = readFileSync(f, "utf8"), kept = Object.fromEntries([...src.matchAll(/(\w+) = \(\) => import\("([^"]+)"\)/g)].map(m => [m[1], m[2]]));
  for (const m of src.matchAll(/later\((?:\(\) => import\("([^"]+)"\)|(\w+)), "(\w+)"\)/g)) {
    const from = m[1] || kept[m[2]];
    if (!from || !exportsOf(resolve(dirname(f), from)).has(m[3])) { console.error(`${f.replace(root + "/", "")}: ${m[3]} is not exported by ${from || m[2]}`); bad++; }
  }
}
/* what the browser is told to fetch at once: index.html names all that app.js imports, first.js what each page adds to it */
const all = (f, seen = []) => { if (!seen.includes(f)) { seen.push(f);
  for (const m of readFileSync(f, "utf8").matchAll(/^import [^;]*? from "([^"]+)";/gm)) all(resolve(dirname(f), m[1]), seen); } return seen; };
const short = f => f.replace(root + "/", ""), start = all(join(root, "app.js")), app = readFileSync(join(root, "app.js"), "utf8");
const same = (where, told, want) => { const lack = want.filter(x => !told.includes(x)), more = told.filter(x => !want.includes(x));
  if (lack.length || more.length) { console.error(`${where}: ${lack.length ? "lacks " + lack.join(", ") : ""} ${more.length ? "need not name " + more.join(", ") : ""}`); bad++; } };
same("index.html, modulepreload", [...readFileSync("src/hikma/static/index.html", "utf8").matchAll(/rel="modulepreload" href="\/static\/js\/([^"]+)"/g)].map(m => m[1]), start.map(short));
const told = Object.fromEntries([...readFileSync(join(root, "first.js"), "utf8").matchAll(/^ {4}(\w+): \[(.*)\],$/gm)].map(m => [m[1], [...m[2].matchAll(/"([^"]+)"/g)].map(x => x[1])]));
const lazy = Object.fromEntries([...app.matchAll(/(\w+) = \(\) => import\("([^"]+)"\)/g)].map(m => [m[1], m[2]]));
for (const m of app.matchAll(/(\w+): later\((?:\(\) => import\("([^"]+)"\)|(\w+)), /g))
  same(`first.js, ${m[1]}`, told[m[1]] || [], all(resolve(root, m[2] || lazy[m[3]])).filter(f => !start.includes(f)).map(short));
/* a call `name( or a component `<${Name} ` that another module exports, in a file that neither imports nor makes it */
const owner = new Map();
for (const f of files) for (const n of exportsOf(f)) owner.set(n, f);
for (const f of files) {
  const src = readFileSync(f, "utf8"), short = f.replace(root + "/", ""), code = src.replace(/^import .*$/gm, "").replace(/(^|[\s;])\/\*[\s\S]*?\*\//gm, "$1").replace(/(^|\s)\/\/.*$/gm, "$1").replaceAll("...", "+");  // "{ ...DEFAULTS }" uses DEFAULTS
  const imported = new Set([...src.matchAll(/^import \{([^}]+)\} from/gm)].flatMap(m => m[1].split(",").map(x => x.trim().split(" as ").pop())));
  for (const n of imported) if (n && !new RegExp(`(?<![\\w$.])${n.replaceAll("$", "\\$")}(?![\\w$])`).test(code)) { console.error(`${short}: ${n} is imported and never used`); bad++; }
  const used = new Set([...code.matchAll(/(?<![\w$.])([A-Za-z_$][\w$]*)\(/g), ...code.matchAll(/<\$\{([A-Z]\w*)\}/g), ...code.matchAll(/(?<![\w$."'`#-])([A-Z][A-Z_]{2,})(?![\w$"'`:-])/g)].map(m => m[1]));
  for (const n of used) {
    if (!owner.has(n) || owner.get(n) === f || imported.has(n)) continue;
    if (new RegExp(`(?:function|const|let|class)\\s+${n}\\b|[,(\\[{]\\s*(?:\\w+: )?${n}\\s*[,)\\]}=]|,\\s*${n}\\s*=`).test(code)) continue;
    console.error(`${short}: ${n} is used but not imported (from ${owner.get(n).replace(root + "/", "")})`); bad++;
  }
}
console.log(bad ? `${bad} problem(s) with imports` : `${files.length} modules, every import resolves`);
process.exit(bad ? 1 : 0);
