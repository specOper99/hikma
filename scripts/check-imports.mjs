// Fails if any `import { a, b } from "./x.js"` names something x.js does not export.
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
console.log(bad ? `${bad} broken import(s)` : `${files.length} modules, every import resolves`);
process.exit(bad ? 1 : 0);
