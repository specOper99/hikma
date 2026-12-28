// Sorting, filters, paging, and views kept in an address (js/listcore.js).
import assert from "node:assert/strict";
import { test } from "node:test";
import { js, random } from "./page.mjs";

const L = await import(js("listcore.js"));

const cols = [{ id: "name", get: r => r.name, main: true }, { id: "size", get: r => r.size }, { id: "used", get: r => r.used }, { id: "acts" }];
const rows = [{ name: "b10", size: 5, used: 3 }, { name: "B2", size: 9, used: null }, { name: "a", size: 5, used: 1 }];
const names = (rs) => rs.map(r => r.name).join(" ");
const o = { cols, sort: "name", filters: [{ id: "kind" }] };

test("names sort the way people count", () => assert.equal(names(L.sortRows(rows, cols, [["name", false]])), "a B2 b10"));
test("a second column decides between equals", () => {
  assert.equal(names(L.sortRows(rows, cols, [["size", false], ["name", true]])), "b10 a B2");
  assert.equal(names(L.sortRows(rows, cols, [["size", false]])), "b10 a B2");  // equals keep their order
});
test("a row without a value is last both ways", () => {
  assert.equal(names(L.sortRows(rows, cols, [["used", false]])), "a b10 B2");
  assert.equal(names(L.sortRows(rows, cols, [["used", true]])), "b10 a B2");
});
test("sorting leaves the list it was given alone", () => assert.equal(names(rows), "b10 B2 a"));
test("a column that does not exist sorts nothing", () => assert.equal(L.sortRows(rows, cols, [["gone", false]]), rows));
test("clicks go up, down, up", () => {
  let s = [["name", false]];
  s = L.nextSort(s, "size"); assert.deepEqual(s, [["size", false]]);
  s = L.nextSort(s, "size"); assert.deepEqual(s, [["size", true]]);
  s = L.nextSort(s, "size"); assert.deepEqual(s, [["size", false]]);
});
test("Ctrl+click adds a column and turns it around", () => {
  let s = L.nextSort([["size", true]], "name", true); assert.deepEqual(s, [["size", true], ["name", false]]);
  s = L.nextSort(s, "name", true); assert.deepEqual(s, [["size", true], ["name", true]]);
  assert.deepEqual(L.nextSort(s, "name"), [["name", false]]);
});
test("a search needs every word, in any column", () => {
  assert.ok(L.matches(rows[0], cols, "B1 5")); assert.ok(!L.matches(rows[0], cols, "b1 9")); assert.ok(L.matches(rows[0], cols, "  "));
});
test("filters: any value of one filter, all of the filters", () => {
  const fs = [{ id: "kind", get: r => r.size > 5 ? ["big", "all"] : "small" }, { id: "used", get: r => r.used != null ? "yes" : "no" }];
  const view = (f, q = "") => ({ f, q });
  assert.equal(names(L.filterRows(rows, cols, fs, view({ kind: ["big", "small"] }))), "b10 B2 a");
  assert.equal(names(L.filterRows(rows, cols, fs, view({ kind: ["small"], used: ["yes"] }, "a"))), "a");
  assert.deepEqual(L.choices(fs[0], rows), [["all", "all", 1], ["big", "big", 1], ["small", "small", 2]]);
  assert.deepEqual(L.choices({ ...fs[1], options: [["yes", "Used"], ["never", "Never"]] }, rows), [["yes", "Used", 2], ["never", "Never", 0]]);
});
test("a view goes into the address and comes back", () => {
  const base = L.defaults(o);
  const v = { ...base, sort: [["size", true], ["name", false]], q: "a & b=c", f: { kind: ["x,y", "z?"] }, cols: ["used"], size: 100, dense: true };
  const hash = L.writeAddress("#models?other.q=1", "files", L.pack(v, base));
  assert.ok(hash.startsWith("#models?other.q=1&files."));
  assert.deepEqual(L.unpack(L.readAddress(hash, "files"), base, o), v);
  assert.equal(L.writeAddress(hash, "files", L.pack(base, base)), "#models?other.q=1");
  assert.equal(L.writeAddress("#models?files.q=1", "files", {}), "#models");
  assert.equal(L.readAddress("#models", "files"), null);
});
test("showing a column that is hidden at first is remembered", () => {
  const p = { ...o, cols: [...cols, { id: "extra", get: r => 1, hide: true }] }, base = L.defaults(p);
  assert.deepEqual(L.pack({ ...base, cols: [] }, base), { hide: "-" });
  assert.deepEqual(L.unpack({ hide: "-" }, base, p).cols, []);
});
test("an old or odd link opens the default list", () => {
  const base = L.defaults(o);
  assert.deepEqual(L.unpack({ sort: "-gone,acts", size: "7", hide: "name,gone", "f.gone": "1", "f.kind": "%" }, base, o), { ...base, cols: [], f: { kind: ["%"] } });
});
test("pages", () => {
  const many = Array.from({ length: 120 }, (_, i) => i), p = L.pageOf(many, 2, 50);
  assert.deepEqual([p.page, p.pages, p.from, p.to, p.rows.length], [2, 3, 101, 120, 20]);
  assert.equal(L.pageOf(many, 9, 50).page, 2);
  assert.deepEqual(L.pageOf([], 0, 50), { rows: [], page: 0, pages: 1, from: 0, to: 0 });
});

/* ---- for any list, not only the ones above ---- */
const VALUES = [null, undefined, "", NaN, 0, -1, 2.5, 1e21, "a", "B", "b10", "B2", "é", "ع", true];
const MANY = { sort: "name", cols: [{ id: "name", get: r => r.name, main: true }, { id: "size", get: r => r.size }, { id: "used", get: r => r.used, hide: true }, { id: "acts" }],
  filters: [{ id: "kind", get: r => r.kind }, { id: "tags", get: r => r.tags }] };
const table = (r) => Array.from({ length: r.whole(30) }, (_, i) => ({ i, name: r.word(), size: r.pick(VALUES), used: r.pick([null, 1, 2, 3]), kind: r.word(), tags: r.some(["x", "y", "z"]) }));
const someView = (r) => ({ sort: r.pick([[["name", false]], [["size", true], ["name", true]], [["used", false], ["size", true]]]), q: r.word(),
  f: Object.fromEntries(r.some(["kind", "tags"]).map(k => [k, [r.word(), r.word()]])), cols: r.some(["size", "used", "acts"]), size: r.pick(L.SIZES), dense: r.next() < 0.5 });

test("sorting keeps every row, puts each in order and the empty ones last", () => {
  for (let i = 0, r = random("sort"); i < 400; i++) {
    const rs = table(r), down = r.next() < 0.5, id = r.pick(["name", "size", "used"]), get = MANY.cols.find(c => c.id === id).get;
    const out = L.sortRows(rs, MANY.cols, [[id, down]]);
    assert.deepEqual(out.map(x => x.i).sort((a, b) => a - b), rs.map(x => x.i));
    for (let k = 1; k < out.length; k++) {
      const [a, b] = [get(out[k - 1]), get(out[k])], empty = (v) => v == null || v === "" || Number.isNaN(v);
      assert.ok(!(empty(a) && !empty(b)), "an empty value came before one that is not");
      if (id !== "size") assert.ok(L.compare(a, b, down) <= 0);  // sizes of mixed kinds have no order of their own
      if (get(out[k - 1]) === get(out[k])) assert.ok(out[k - 1].i < out[k].i, "equals changed places");
    }
  }
});
test("a filter leaves only rows that fit, and leaves out none that do", () => {
  for (let i = 0, r = random("filter"); i < 400; i++) {
    const rs = table(r), v = someView(r), got = new Set(L.filterRows(rs, MANY.cols, MANY.filters, v));
    for (const x of rs) {
      const fits = (!v.f.kind || v.f.kind.includes(x.kind)) && (!v.f.tags || x.tags.some(t => v.f.tags.includes(t))) && L.matches(x, MANY.cols, v.q);
      assert.equal(got.has(x), fits);
    }
    const n = L.choices(MANY.filters[1], rs).reduce((a, c) => a + c[2], 0);
    assert.equal(n, rs.reduce((a, x) => a + x.tags.length, 0));
  }
});
test("any view comes back from its address as it was", () => {
  for (let i = 0, r = random("address"); i < 1000; i++) {
    const base = L.defaults(MANY), v = someView(r), other = "#page" + (r.next() < 0.5 ? "?mine2.q=" + encodeURIComponent(r.word() || "x") : "");
    const hash = L.writeAddress(other, "mine", L.pack(v, base)), got = L.unpack(L.readAddress(hash, "mine") || {}, base, MANY);
    assert.deepEqual({ ...got, cols: [...got.cols].sort() }, { ...v, cols: [...v.cols].sort() });
    assert.deepEqual(L.readAddress(hash, "mine2"), L.readAddress(other, "mine2"), "another list's part changed");
  }
});
test("no address, however odd, stops a list from opening", () => {
  for (let i = 0, r = random("odd"); i < 1000; i++) {
    const keys = ["sort", "q", "f.kind", "hide", "size", "dense", "__proto__", "constructor", r.word()];
    const hash = "#page?" + Array.from({ length: r.whole(6) }, () => `mine.${r.pick(keys)}=${r.word()}`).join("&");
    const v = L.unpack(L.readAddress(hash, "mine") || {}, L.defaults(MANY), MANY);
    assert.ok(L.SIZES.includes(v.size) && v.sort.length && v.sort.every(([id]) => ["name", "size", "used"].includes(id)));
    assert.equal(Object.getPrototypeOf(v), Object.prototype);
    L.filterRows(table(r), MANY.cols, MANY.filters, v);
  }
});
test("pages together hold every row once", () => {
  for (let i = 0, r = random("pages"); i < 300; i++) {
    const rs = Array.from({ length: r.whole(260) }, (_, k) => k), size = r.pick(L.SIZES), first = L.pageOf(rs, 0, size);
    assert.deepEqual(Array.from({ length: first.pages }, (_, k) => L.pageOf(rs, k, size).rows).flat(), rs);
  }
});
