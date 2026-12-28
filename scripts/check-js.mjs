// Rules for the front end's code that a reader feels: short lines, files of a size one can keep in mind, and nothing
// that lets text become markup. No dependencies; what a file imports is checked by check-imports.mjs.
import { readFileSync, readdirSync } from "node:fs";

const JS = "src/hikma/static/js/", WIDE = 160, LONG = 600;
const files = ["", "pages/"].flatMap(d => readdirSync(JS + d).filter(f => f.endsWith(".js")).map(f => d + f));
/* a sentence stays on one line, because its text is the key of its translations; so does a drawing */
const whole = (line) => /[^<>{}`]{60}/.test(line.replace(/\$\{[^{}]*\}/g, "")) || line.includes("<svg xmlns=");
const NEVER = [[/\bvar [\w{[]/, "use const or let"], [/console\.log\(|\bdebugger\b/, "left over from trying something out"],
  [/\.(inner|outer)HTML\s*=|insertAdjacentHTML|document\.write\(|dangerouslySetInnerHTML/, "text could become markup"],
  [/\beval\(|new Function\(/, "text could become a program"], [/[^=!<>]==[^=]/, "use ==="], [/!=[^=]/, "use !=="]];
/* a list made by hand cannot sort, filter or remember; a matrix and a table in the text of a guide are not lists */
const BY_HAND = /class="(rows|table)[ "]|<table(?! class="plan")/;
let bad = 0;
const say = (f, i, what) => { console.error(`${JS}${f}:${i + 1}: ${what}`); bad++; };
for (const f of files) {
  const lines = readFileSync(JS + f, "utf8").replace(/\n$/, "").split("\n");
  if (lines.length > LONG) say(f, LONG, `${lines.length} lines, the most is ${LONG}: divide it by what its parts do`);
  lines.forEach((line, i) => {
    if (BY_HAND.test(line) && !["list.js", "guide.js"].includes(f)) say(f, i, "builds a list by hand: use DataList or Rows from list.js");
    if (line.length > WIDE && !whole(line)) say(f, i, `${line.length} characters wide, the most is ${WIDE}`);
    const code = line.replace(/(^|\s)\/\/ .*$/, "").replace(/"[^"]*"|'[^']*'/g, '""').replace(/[=!]= ?null/g, "");
    if (!/^\s*(\/\*|[A-Z][a-z]+ [a-z])/.test(line)) for (const [re, why] of NEVER) if (re.test(code)) say(f, i, `${why}: ${line.trim().slice(0, 80)}`);
  });
}
if (!bad) console.log(`${files.length} files: short lines, no file over ${LONG} lines, no text that becomes markup`);
process.exit(bad ? 1 : 0);
