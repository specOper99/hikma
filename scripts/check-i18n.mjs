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
const holders = (s) => [...s.matchAll(/\{(\w+)\}/g)].map(m => m[1]).sort().join(",");
for (const f of readdirSync(resolve(js, "i18n")).filter(f => f.endsWith(".js"))) {
  const code = f.replace(".js", "");
  if (!LANGS[code]) fail(`${f}: no entry in LANGS for "${code}"`);
  const dict = (await import(pathToFileURL(resolve(js, "i18n", f)))).default;
  let n = 0;
  for (const [k, v] of Object.entries(dict)) {
    n++;
    if (typeof v !== "string" || !v.trim()) fail(`${f}: "${k}" has no translation`);
    else if (holders(k) !== holders(v)) fail(`${f}: "${k}" and its translation do not have the same placeholders`);
    if (k !== k.trim()) fail(`${f}: "${k}" has spaces around it`);
  }
  console.log(`${f}: ${n} phrases`);
}
for (const code of Object.keys(LANGS)) {
  if (code !== "en" && !readdirSync(resolve(js, "i18n")).includes(code + ".js")) fail(`LANGS lists "${code}" but static/js/i18n/${code}.js does not exist`);
}
console.log(bad ? `${bad} problem(s)` : "translations are consistent");
process.exit(bad ? 1 : 0);
