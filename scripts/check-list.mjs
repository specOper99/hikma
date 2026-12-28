// Tests of the list logic (src/hikma/static/js/listcore.js): sorting, filters, paging, and views kept in an address.
// Also fails when a page builds a list by hand: every list comes from js/list.js, so all of them sort and filter.
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import * as L from "../src/hikma/static/js/listcore.js";

let n = 0;
const test = (name, fn) => { try { fn(); n++; } catch (e) { console.error(`${name}: ${e.message}`); process.exitCode = 1; } };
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
/* a matrix (what fits in memory) is not a list: it may keep its own table; nor is a table in the text of a guide */
const JS = "src/hikma/static/js/", files = ["", "pages/"].flatMap(d => readdirSync(JS + d).filter(f => f.endsWith(".js") && !["list.js", "guide.js"].includes(f)).map(f => d + f));
for (const f of files) readFileSync(JS + f, "utf8").split("\n").forEach((line, i) => {
  if (/class="(rows|table)[ "]|<table(?! class="plan")/.test(line)) { console.error(`${f}:${i + 1} builds a list by hand: use DataList or Rows from list.js`); process.exitCode = 1; }
});
if (!process.exitCode) console.log(`list logic: ${n} checks passed`);
