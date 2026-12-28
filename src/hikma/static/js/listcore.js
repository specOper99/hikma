/* Hikma dashboard · listcore.js: sorting, filtering, paging and remembering for every list, without any drawing.
   Tested by scripts/check-list.mjs.

   What a person set for a list is its view: { sort: [[column, down]], q, f: { filter: [values] }, cols: [hidden], size, dense }.
   A view is kept in the browser and written into the address, so a copied link opens the same list. */

export const SIZES = [25, 50, 100];
const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
const none = (v) => v == null || v === "" || Number.isNaN(v);

/* Rows without a value come last whichever way the list is sorted: "never used" is not the newest nor the oldest. */
export function compare(a, b, down) {
  if (none(a) || none(b)) return none(a) - none(b);
  const n = typeof a === "string" || typeof b === "string" ? collator.compare(String(a), String(b)) : a - b;
  return down ? -n : n;
}
export function sortRows(rows, cols, sort) {
  const by = sort.map(([id, down]) => [cols.find(c => c.id === id), down]).filter(([c]) => c?.get);
  if (!by.length) return rows;
  return rows.map((r, i) => [r, i, by.map(([c]) => c.get(r))])
    .sort((a, b) => { for (let k = 0; k < by.length; k++) { const n = compare(a[2][k], b[2][k], by[k][1]); if (n) return n; } return a[1] - b[1]; })
    .map(x => x[0]);
}

/* A click sorts up, the next one down. With `add` (Ctrl or Cmd) the column is added after the ones already there. */
export function nextSort(sort, id, add) {
  const at = sort.findIndex(s => s[0] === id);
  if (!add) return [[id, at === 0 && !sort[0][1]]];
  if (at >= 0) return sort.map((s, i) => i === at ? [id, !s[1]] : s);
  return [...sort, [id, false]].slice(-3);
}

export const wordsOf = (c, r) => c.text ? c.text(r) : c.get ? c.get(r) : "";
/* Every word has to be somewhere in the row, in any column */
export function matches(r, cols, q) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = cols.map(c => c.find === false ? "" : wordsOf(c, r)).filter(v => v != null && typeof v !== "boolean").join(" ").toLowerCase();
  return words.every(w => hay.includes(w));
}
const list = (v) => Array.isArray(v) ? v : [v];
export function filterRows(rows, cols, filters, view) {
  const on = filters.filter(f => view.f[f.id]?.length);
  return rows.filter(r => on.every(f => list(f.get(r)).some(v => view.f[f.id].includes(String(v)))) && matches(r, cols, view.q));
}
/* The choices of a filter with how many rows each has: the ones it names, or whatever the rows hold */
export function choices(f, rows) {
  if (f.choices) return f.choices;  // counted by the server
  const n = new Map();
  for (const r of rows) for (const v of list(f.get(r))) if (!none(v)) n.set(String(v), (n.get(String(v)) || 0) + 1);
  if (f.options) return f.options.map(([v, t]) => [String(v), t, n.get(String(v)) || 0]);
  return [...n].sort((a, b) => collator.compare(a[0], b[0])).map(([v, c]) => [v, f.name ? f.name(v) : v, c]);
}
export const active = (view) => !!view.q || Object.values(view.f).some(v => v.length);

/* ---------------- remembering ---------------- */
/* "-size,name": the biggest first, then by name. The first letter of a "down" column is a minus. */
export const sortText = (sort) => sort.map(([id, down]) => (down ? "-" : "") + id).join(",");
export const parseSort = (s) => String(s || "").split(",").filter(Boolean).map(x => x[0] === "-" ? [x.slice(1), true] : [x, false]);

export const defaults = (o) => ({ sort: parseSort(o.sort), q: "", f: {}, cols: o.cols.filter(c => c.hide).map(c => c.id), size: o.size || 50, dense: false });
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
/* only what differs from the defaults, as flat text values: for the address, and for the browser's store */
export function pack(view, base) {
  const out = {};
  if (!same(view.sort, base.sort)) out.sort = sortText(view.sort);
  if (view.q) out.q = view.q;
  for (const [k, v] of Object.entries(view.f)) if (v.length) out["f." + k] = v.map(encodeURIComponent).join(",");
  if (!same([...view.cols].sort(), [...base.cols].sort())) out.hide = view.cols.join(",") || "-";
  if (view.size !== base.size) out.size = String(view.size);
  if (view.dense) out.dense = "1";
  return out;
}
/* The way back. What no longer exists (a column that was renamed, an odd number) is left out: a link can be old. */
export function unpack(p, base, o) {
  const v = { ...base, f: {} }, ids = new Set(o.cols.map(c => c.id)), sortable = new Set(o.cols.filter(c => c.get && c.sort !== false).map(c => c.id));
  const sort = parseSort(p.sort).filter(s => sortable.has(s[0]));
  if (sort.length) v.sort = sort;
  if (p.q) v.q = String(p.q);
  for (const f of o.filters || []) {
    const got = p["f." + f.id];
    if (got) v.f[f.id] = got.split(",").map(x => { try { return decodeURIComponent(x); } catch (e) { return x; } });
  }
  if (p.hide != null) v.cols = p.hide === "-" ? [] : p.hide.split(",").filter(x => ids.has(x) && !o.cols.find(c => c.id === x).main);
  if (SIZES.includes(+p.size)) v.size = +p.size;
  if (p.dense === "1") v.dense = true;
  return v;
}

/* The address is "#page?list.sort=-size&list.q=text": several lists on one page each have their own part. */
export function readAddress(hash, id) {
  const p = new URLSearchParams(hash.split("?").slice(1).join("?"));
  const mine = [...p].filter(([k]) => k.startsWith(id + ".")).map(([k, v]) => [k.slice(id.length + 1), v]);
  return mine.length ? Object.fromEntries(mine) : null;  // not out[k] = v: a link could name __proto__
}
export function writeAddress(hash, id, packed) {
  const [page, ...rest] = hash.split("?"), p = new URLSearchParams(rest.join("?"));
  for (const k of [...p.keys()]) if (k.startsWith(id + ".")) p.delete(k);
  for (const [k, v] of Object.entries(packed)) p.set(`${id}.${k}`, v);
  const s = p.toString();
  return page + (s ? "?" + s : "");
}

export function pageOf(rows, page, size) {
  const pages = Math.max(1, Math.ceil(rows.length / size)), at = Math.min(Math.max(0, page), pages - 1);
  return { rows: rows.slice(at * size, at * size + size), page: at, pages, from: rows.length ? at * size + 1 : 0, to: Math.min(rows.length, at * size + size) };
}
