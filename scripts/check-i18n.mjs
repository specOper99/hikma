// Checks the translation layer (static/js/i18n.js) and every language file in static/js/i18n/.
// A language file must keep each placeholder of a key ({0}, {a}…) in its translation, and must not have empty text.
import { readdirSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const js = resolve("src/hikma/static/js");
const { load, tr, pickLang, LANGS } = await import(pathToFileURL(resolve(js, "i18n.js")));
let bad = 0;
const fail = (msg) => { console.error(msg); bad++; };
const same = (got, want, what) => { if (got !== want) fail(`${what}: got ${JSON.stringify(got)}, expected ${JSON.stringify(want)}`); };

// the lookup rules, on a made-up language
load({
  "Stop": "S", "{0} min ago": "il y a {0} min", "up {0} h {1} min": "{1} min, {0} h", "Stop {a}?": "S {a} ?", "Stop sharing {a}?": "SS {a} ?",
  "Images{a}": "Bilder{a}", "Chat": "C", "{a} logs": "journal: {a}", "{0} of {1} GiB": "{0} sur {1} GiB", "Load {a} ({0} GiB)?": "L {a} [{0}] ?",
});
same(tr("Stop"), "S", "a plain phrase");
same(tr("  Stop\n"), "  S\n", "spaces around a phrase are kept");
same(tr("12 min ago"), "il y a 12 min", "a number");
same(tr("up 3 h 05 min"), "05 min, 3 h", "numbers may change places");
same(tr("1.5 of 122.7 GiB"), "1.5 sur 122.7 GiB", "numbers with a decimal point");
same(tr("Stop ComfyUI?"), "S ComfyUI ?", "a name");
same(tr("Stop sharing Chat?"), "SS C ?", "the most specific pattern wins, and the name is translated too");
same(tr("Chat logs"), "journal: C", "a pattern that starts with a name");
same(tr("Load Qwen4-35B (61.2 GiB)?"), "L Qwen4-35B [61.2] ?", "a name and a number together");
same(tr("Images (12)"), "Bilder (12)", "a changing part after a word");
same(tr("Images"), "Bilder", "a changing part may be empty");
load({ "{0} days": "{0:day}", "used {0} days ago by {a}": "منذ {0:day} مع {a}", "Open {a}": "افتح {a}", "Chat": "محادثة" }, false,
  { day: { one: "يوم واحد", two: "يومان", few: "{0} أيام", many: "{0} يومًا", other: "{0} يوم" } }, "ar");
for (const [n, want] of [[0, "0 يوم"], [1, "يوم واحد"], [2, "يومان"], [3, "3 أيام"], [10, "10 أيام"], [11, "11 يومًا"], [99, "99 يومًا"], [100, "100 يوم"], [103, "103 أيام"], ["1.5", "1.5 يوم"]])
  same(tr(n + " days"), want, `${n} days in Arabic`);
same(tr("used 2 days ago by Atlas-35B (Q8)"), "منذ يومان مع \u2068Atlas-35B (Q8)\u2069", "a Latin name in an Arabic sentence is kept together");
same(tr("Open Chat"), "افتح محادثة", "a translated name needs no such marks");
load({}, false, {}, "en");
same(tr("Not in the file"), "Not in the file", "an unknown phrase stays English");
same(tr("12:30"), "12:30", "text without letters is left alone");
same(tr("مرحبا"), "مرحبا", "text already in another script is left alone");
same(pickLang("ar"), "ar", "a chosen language");
same(pickLang("auto", ["ar-IQ", "en"]), "ar", "the browser's language");
same(pickLang("auto", ["de-DE"]), "en", "an unknown language falls back to English");
same(pickLang("auto", ["de-DE", "fr-FR"]), "fr", "the first language of the browser that Hikma has");
same(pickLang("auto", ["ku"]), "ckb", "Kurdish without a script means Sorani");
same(pickLang("xx", []), "en", "an unknown choice falls back to English");

// every language file
/* Counted words. A language that changes the word with the number (Arabic six ways, French and Urdu two) says it through
   `counts`, with every form the browser may ask for: the lists come from the browser's own rules. "zero" in Arabic and "many" in
   French (millions) may be left to `other`. Kurdish and Turkish keep the word as it is after a number. */
const NOUN = /\{\d\} (?:more |queued |cut-off |output |model |new |different )*(days|hours|minutes|files|jobs|times|cuts|edges|messages|requests|models|builds|prompts|runs|updates|things|entries|fields|rows|kernels|tokens)\b(?!\/)/;
const BARE = { ar: /\{\d\} [\u0621-\u064a]{3,}/, fr: /\{\d\} (?!derni|des |dans |sur |fois)[a-zé]{3,}/ }, LEFT = { ar: ["zero"], fr: ["many"] };
const one = (k) => k.replace(NOUN, (m) => m.replace(/ies$/, "y").replace(/s$/, "")).replace(/(\} \w+) are\b/, "$1 is");
const HOLD = /\{(\w+)(?::(\w+))?\}/g, holders = (s) => [...s.matchAll(HOLD)].map(m => m[1]).sort().join(",");
for (const f of readdirSync(resolve(js, "i18n")).filter(f => f.endsWith(".js"))) {
  const code = f.replace(".js", "");
  if (!LANGS[code]) fail(`${f}: no entry in LANGS for "${code}"`);
  const { default: dict, counts = {}, reviewed } = await import(pathToFileURL(resolve(js, "i18n", f)));
  let n = 0;
  const used = new Set();
  for (const [w, forms] of Object.entries(counts)) for (const c of new Intl.PluralRules(code).resolvedOptions().pluralCategories)
    if (!forms[c] && !LEFT[code]?.includes(c)) fail(`${f}: counted word "${w}" has no form "${c}"`);
  for (const [k, v] of Object.entries(dict)) {
    n++;
    if (typeof v !== "string" || !v.trim()) fail(`${f}: "${k}" has no translation`);
    else if (holders(k) !== holders(v)) fail(`${f}: "${k}" and its translation do not have the same placeholders`);
    for (const [, i, w] of String(v).matchAll(HOLD)) if (w) { used.add(w); if (!counts[w]) fail(`${f}: "${k}" counts "${w}", which is not in counts`); if (!/^\d$/.test(i)) fail(`${f}: "${k}" counts a name`); }
    if (NOUN.test(k) && BARE[code]?.test(v) && !/\{\d:/.test(v) && !(code === "fr" && dict[one(k)])) fail(`${f}: "${k}" counts something: use a counted word ({0:day})`);
    if (k !== k.trim()) fail(`${f}: "${k}" has spaces around it`);
  }
  for (const w of Object.keys(counts)) if (!used.has(w)) fail(`${f}: no phrase uses the counted word "${w}"`);
  if (typeof reviewed !== "string" || reviewed && !/^.+, 20\d\d-\d\d-\d\d$/.test(reviewed)) fail(`${f}: \`reviewed\` must be "" or "name, 2027-01-31"`);
  console.log(`${f}: ${n} phrases, ${reviewed ? "reviewed by " + reviewed : "not yet reviewed by a reader of the language"}`);
}
for (const code of Object.keys(LANGS)) {
  if (code !== "en" && !readdirSync(resolve(js, "i18n")).includes(code + ".js")) fail(`LANGS lists "${code}" but static/js/i18n/${code}.js does not exist`);
}
console.log(bad ? `${bad} problem(s)` : "translations are consistent");
process.exit(bad ? 1 : 0);
