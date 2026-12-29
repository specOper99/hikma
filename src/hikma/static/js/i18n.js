/* Hikma dashboard · i18n.js: other languages, without touching the components.

   English is the source. A language is one file in ./i18n/ that maps English phrases to translations. Text and a few
   attributes are replaced as they reach the page, so a page written in English needs no changes to be translated.

   Keys are the English text, trimmed. Numbers are written {0}, {1}… in the order they appear ("{0} min ago").
   Other changing parts, such as names, are written {a}, {b}… ("Unload {a}?").
   Mark what must never be translated (names, prompts, log lines) with translate="no".

   A word that is counted changes with its number: Arabic has six forms. A language file may export `counts`,
   { day: { one: "يوم واحد", two: "يومان", few: "{0} أيام", … } }, and use a word in any phrase: "منذ {0:day}". The
   browser knows which number takes which form; a form that is missing falls back to `other`. */

export const LANGS = {
  en: { name: "English", dir: "ltr" }, ar: { name: "العربية", dir: "rtl" }, ckb: { name: "کوردی", dir: "rtl" }, fr: { name: "Français", dir: "ltr" },
  tr: { name: "Türkçe", dir: "ltr" }, ur: { name: "اردو", dir: "rtl" },
};
const ATTRS = ["title", "placeholder", "aria-label", "alt", "data-l"];  // data-l: the name of a cell that a phone shows (css attr())
const CODE = "script, style, pre, code, textarea", NAMES = '[translate="no"]', SKIP = CODE + ", " + NAMES;
const HOLD = /\{(\w+)(?::(\w+))?\}/g;
/* 1,480 or 1.480, and 1 480 as French writes it: a thousand may stand apart by a narrow or a fixed space */
const NUM = /\d+(?:[.,:\u202f\u00a0]\d+)*/g, NUM_SRC = "(\\d+(?:[.,:\u202f\u00a0]\\d+)*)";

let strings = null, base = {}, counts = {}, rules = null, own = null, patterns = [], current = "en", where;
const cache = new Map(), doneText = new WeakMap(), doneAttr = new WeakMap(), english = new WeakMap(), missing = new Set();

/* "auto" follows the browser; anything unknown falls back to English */
export const pickLang = (pref, browser = navigator.languages || []) =>
  // "ku" alone: Sorani is the Kurdish we have
  LANGS[pref] ? pref : (browser.map(l => l.toLowerCase().split("-")[0]).map(l => l === "ku" ? "ckb" : l).find(l => LANGS[l]) || "en");
export const lang = () => current;
/* for dates: the chosen language with Western digits, or the browser's own format in English */
export const locale = () => where;

/* A key with a named part becomes a pattern. `fixed` is its longest run of plain text: a cheap first test, and the
   more of it a pattern has, the earlier it is tried, so "Stop sharing {a}?" wins over "Stop {a}?". */
function compile(key, out) {
  const names = [];
  // a name may be empty: "Images{a}" also matches "Images"
  const src = key.replace(/[.*+?^$()|[\]\\]/g, "\\$&").replace(/\{(\w+)\}/g, (_, n) => { names.push(n); return /^\d+$/.test(n) ? NUM_SRC : "(.*?)"; });
  const plain = key.split(/\{\w+\}/);
  return { re: new RegExp("^" + src + "$", "s"), names, out, fixed: plain.reduce((a, b) => b.length > a.length ? b : a, ""), weight: plain.join("").length };
}
/* what stands in place of {0} or {0:day}: the value, or the value with its word in the right form */
function put(value, word) {
  const w = word && counts[word];
  return w ? (w[rules.select(Number(value))] ?? w.other).replace("{0}", value) : value;
}
/* a name in Latin letters inside a sentence that runs from the right: kept together, or its dots and brackets move to the wrong end */
const mirrored = () => LANGS[current].dir === "rtl";
const isolate = (v) => mirrored() && /[A-Za-z]/.test(v) && !/[\u0590-\u08ff]/.test(v) ? "\u2068" + v + "\u2069" : v;

export function load(dict, keepSeen = false, words = counts, code = current) {
  counts = words; rules = new Intl.PluralRules(code); current = code;
  strings = Object.assign(Object.create(null), dict);  // bare: a thing named "constructor" is not a phrase
  cache.clear(); if (!keepSeen) missing.clear();
  patterns = Object.entries(dict).filter(([k]) => /\{[a-z]\w*\}/.test(k)).map(([k, v]) => compile(k, v)).sort((a, b) => b.weight - a.weight);
}

function lookup(core) {
  if (strings[core] != null) return strings[core];
  const nums = [];
  const key = core.replace(NUM, (m) => `{${nums.push(m) - 1}}`);
  if (nums.length && strings[key] != null) return strings[key].replace(HOLD, (_, i, w) => put(nums[i] ?? "", w));
  for (const { re, names, out, fixed } of patterns) {
    const m = core.includes(fixed) && re.exec(core);
    if (m) return out.replace(HOLD, (_, n, w) => { const v = m[names.indexOf(n) + 1] ?? ""; return /^\d+$/.test(n) ? put(v, w) : isolate(tr(v)); });
  }
  if (missing.size < 3000 && core.length < 300) missing.add(key);
  return null;
}

/* one string; leading and trailing spaces are kept, text without Latin letters is left alone */
export function tr(s) {
  if (!strings || typeof s !== "string") return s;
  const core = s.trim();
  if (!core || !/[A-Za-z]/.test(core)) return s;
  let out = cache.get(core);
  if (out === undefined) { if (cache.size > 6000) cache.clear(); cache.set(core, out = lookup(core)); }
  return out == null ? s : s.replace(core, () => out);
}

/* what the owner of this server calls things: a tool's name and its fields are the owner's words, so they are never
   looked up in the language file, but the settings may say them in other languages ([tools.words.ar]) */
const ownWord = (s) => { const t = own?.[s.trim()]; return t == null ? s : s.replace(s.trim(), () => t); };
export function setOwn(words) {
  own = Object.keys(words || {}).length ? Object.assign(Object.create(null), words) : null;
  if (own) for (const e of document.querySelectorAll(NAMES)) walk(e);
}
/* how to translate what is inside an element: not at all, with the owner's words only, or with everything */
const how = (e) => !e.closest(SKIP) ? tr : own && !e.closest(CODE) ? ownWord : null;

function text(n) {
  const v = n.data;
  if (doneText.get(n) === v) return;
  const f = n.parentElement && how(n.parentElement);
  if (!f) return;
  const t = f(v);
  if (f === ownWord && t === v) return;
  doneText.set(n, t);
  english.set(n, v);  // always: the text of a node changes, and a phrase without a translation may get one
  if (t !== v) n.data = t;
}
/* after a correction: put the new wording into the text that is already on the page */
function refresh() {
  const w = document.createTreeWalker(document.body, 4);  // 4: text
  for (let n = w.nextNode(); n; n = w.nextNode()) {
    const src = english.get(n);
    if (src == null || n.data !== doneText.get(n)) continue;  // never translated, or changed by the page since
    const t = (n.parentElement && how(n.parentElement) || String)(src);
    doneText.set(n, t); n.data = t;
  }
}
function attr(el, name, v) {
  const memo = doneAttr.get(el) || {};
  if (memo[name] === v) return;
  const t = tr(v);
  memo[name] = t; doneAttr.set(el, memo);
  if (t !== v) el.setAttribute(name, t);
}
function attrs(el) { for (const a of ATTRS) { const v = el.getAttribute(a); if (v) attr(el, a, v); } }
function walk(root) {
  if (root.nodeType === 3) return text(root);
  if (root.nodeType !== 1 || !how(root)) return;
  if (how(root) === tr) attrs(root);
  // 5: elements and text; 2: skip the subtree
  const w = document.createTreeWalker(root, 5, { acceptNode: (n) => n.nodeType === 1 && n.matches(own ? CODE : SKIP) ? 2 : 1 });
  for (let n = w.nextNode(); n; n = w.nextNode()) if (n.nodeType === 3) text(n); else if (!own || how(n) === tr) attrs(n);
}

/* A reader's own corrections to the chosen language. They are kept in this browser, win over the language file,
   and can be saved to a file to send to the project (Customize, "Review this translation"). */
const OWN = () => "hikma.tr." + current;
export const holders = (s) => [...String(s).matchAll(HOLD)].map(m => m[1]).sort().join(",");
export function corrections() { try { return JSON.parse(localStorage.getItem(OWN()) || "{}"); } catch (e) { return {}; } }
export const phrases = () => base;  // the language file as it was shipped
export const unseen = () => [...missing].sort();  // phrases the pages showed that have no translation
/* Keep, change or (with null, or the shipped wording) drop one correction. Returns an error text, or null. */
export function setCorrection(key, value) {
  const c = corrections();
  if (value == null || !String(value).trim() || value === base[key]) delete c[key];
  else if (holders(key) !== holders(value)) return "The translation must keep the same parts in curly brackets as the English phrase.";
  else c[key] = String(value);
  try { localStorage.setItem(OWN(), JSON.stringify(c)); } catch (e) { return "This browser could not save the correction."; }
  load({ ...base, ...c }, true);
  refresh();
  return null;
}

/* Call once, before the first render. Components keep rendering English; the page shows the translation. */
export async function initLang(pref) {
  current = pickLang(pref);
  const root = document.documentElement;
  root.lang = current; root.dir = LANGS[current].dir;
  if (current === "en") return current;
  try { const f = await import(`./i18n/${current}.js`); base = f.default; load({ ...base, ...corrections() }, false, f.counts || {}); }
  catch (e) { console.error("Hikma: could not load the language file", e); root.lang = current = "en"; root.dir = "ltr"; return current; }
  // dates in the language, with Western digits
  where = ((navigator.languages || []).find(l => l.toLowerCase().split("-")[0] === current) || current) + "-u-nu-latn";
  walk(document.body);
  new MutationObserver((list) => {
    for (const m of list) {
      if (m.type === "characterData") text(m.target);
      else if (m.type === "attributes") {
        const v = m.target.getAttribute(m.attributeName);
        if (v && !m.target.closest(SKIP)) attr(m.target, m.attributeName, v);
      }
      else for (const n of m.addedNodes) walk(n);
    }
  }).observe(root, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  window.hikmaUntranslated = () => [...missing].sort();  // for translators: what the pages showed that the file lacks
  return current;
}
