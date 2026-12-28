// A page that is not there: what the modules touch of a browser when they load, and a way to see what a component draws.
import { readFileSync } from "node:fs";

const root = new URL("../../src/hikma/static/", import.meta.url);
export const js = (name) => new URL("js/" + name, root).href;

/* the browser's store, for one browser; `full` makes it refuse, as private windows and full stores do */
export class Store {
  constructor(items = {}) { this.items = new Map(Object.entries(items)); this.full = false; }
  getItem(k) { return this.items.get(k) ?? null; }
  setItem(k, v) { if (this.full) throw new Error("QuotaExceededError"); this.items.set(k, String(v)); }
  removeItem(k) { this.items.delete(k); }
}
const give = (name, value) => Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
give("window", globalThis);
give("navigator", { languages: ["en-US"] });
give("localStorage", new Store());
give("sessionStorage", new Store());
give("location", { hash: "", pathname: "/" });
for (const f of ["vendor/preact-htm.js", "js/theme.js"]) (0, eval)(`(function (exports, module, define) {${readFileSync(new URL(f, root), "utf8")}\n}).call(globalThis)`);

/* everything a component without state draws: { tag, props, text, all } with the components inside it drawn too */
export function draw(node) {
  if (node == null || typeof node === "boolean") return [];
  if (Array.isArray(node)) return node.flatMap(draw);
  if (typeof node !== "object") return [String(node)];
  if (typeof node.type === "function") return draw(node.type({ ...node.props }));
  return [{ tag: node.type, props: node.props, inside: draw(node.props.children) }];
}
export const text = (drawn) => drawn.map(x => typeof x === "string" ? x : text(x.inside)).join("");
export const find = (drawn, tag) => drawn.flatMap(x => typeof x === "string" ? [] : [...(x.tag === tag ? [x] : []), ...find(x.inside, tag)]);

/* input nobody would think of, the same on every run: HIKMA_SEED=<number> tries other input */
export function random(name) {
  let s = 0; for (const c of name + (process.env.HIKMA_SEED || "1")) s = Math.imul(s ^ c.charCodeAt(0), 0x5bd1e995) >>> 0;
  const next = () => { s = (s + 0x6d2b79f5) >>> 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 2 ** 32; };
  const whole = (n) => Math.floor(next() * n), pick = (a) => a[whole(a.length)];
  const ODD = ["", " ", "&", "=", ",", "?", "#", "%", "%zz", "-", ".", "+", "\u0001", "ä", "حكمة", "😀", "<b>", "__proto__", "|", "`", "**", "[a](b)", "\\", "\n", "10", "9", "B2", "b10"];
  const word = () => Array.from({ length: whole(4) }, () => next() < 0.5 ? pick(ODD) : pick([..."abcXYZ 019"])).join("");
  return { next, whole, pick, word, some: (a) => a.filter(() => next() < 0.5) };
}
