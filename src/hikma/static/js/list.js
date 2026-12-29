/* Hikma dashboard · list.js: the one list every page uses. What it does with the rows is in listcore.js.

   <DataList id="files" label="Files on disk" items=${rows} cols=${cols} sort="-size" rowKey=${f => f.path} rowName=${f => f.rel} />

   cols     [{ id, label, get, cell, text, num, main, hide, sort, find, width, cls }]
              get   the value to sort by; without it the column cannot be sorted
              cell  what to draw (the value itself when left out); text: what the search reads, when that is not `get`
              main  the name of the thing: always shown, and the first line of a row on a phone
              num   a number: at the end of its cell, in even figures; hide: not shown until asked for
   sort     "-size,name": biggest first, then by name
   filters  [{ id, label, get, options: [[value, text]], name, data: the values are names, not words }]; without `options`, whatever the rows hold
   acts     row => [{ label, icon, run, text, danger, disabled, title, href, open }]: the first two as buttons, the rest in a
            menu; href: a link; open: true or false on a button that opens the row's second line. { note } says why there is none
   batch    [{ label, icon, run(rows), danger, can(row) }]: rows get check boxes and a bar with these
   choice   [set of row keys, setter]: rows get check boxes, and the page itself does something with the chosen ones
   items    null while loading; error and retry: what went wrong, and asking again
   empty    what to say when there is nothing at all; under: a row's own second line, over its full width
   find     false where the page has its own search box, which asks the server */
import { html, useState, useEffect, useLayoutEffect, useMemo, useRef } from "./preact.js";
import { key, I, ago, loc, lsGet, lsSet } from "./lib.js";
import { SIZES, active, choices, defaults, filterRows, nextSort, pack, pageOf, readAddress, sortRows, unpack, writeAddress } from "./listcore.js";

/* ---------------- the view: what a person set, kept in the browser and in the address ---------------- */
const KEY = "hikma.lists";
export function useView(id, o) {
  const base = useMemo(() => defaults(o), [id]);
  const start = () => {
    const link = readAddress(location.hash, id);
    return unpack(link || lsGet(KEY, {})[id] || {}, base, o);
  };
  const [view, set] = useState(start), latest = useRef(view), page = useRef(location.hash.split("?")[0]);
  const toAddress = (v) => {
    if (location.hash.split("?")[0] !== page.current) return;  // the page is being left
    const h = writeAddress(location.hash, id, pack(v, base));
    if (h !== location.hash) history.replaceState(null, "", h || location.pathname);
  };
  useEffect(() => {
    toAddress(latest.current);
    const f = () => {  // a link to this page with another view, opened while the page is open
      if (location.hash.split("?")[0] !== page.current) return;
      if (readAddress(location.hash, id)) set(latest.current = start());
      else toAddress(latest.current);
    };
    addEventListener("hashchange", f);
    return () => {  // another tab of the same page: its address is about the list that is open
      removeEventListener("hashchange", f);
      if (location.hash.split("?")[0] === page.current) history.replaceState(null, "", writeAddress(location.hash, id, {}) || location.pathname);
    };
  }, []);
  const change = (patch) => {
    const v = latest.current = { ...latest.current, ...patch };
    set(v);
    toAddress(v);
    const { q, ...keep } = pack(v, base), all = lsGet(KEY, {});  // a search is for now: it is in the address, not kept for next week
    if (Object.keys(keep).length) all[id] = keep; else delete all[id];
    lsSet(KEY, all);
  };
  return [view, change, base];
}

/* ---------------- small parts ---------------- */
/* A button with a menu. The browser's own popover: on top of everything, and it closes on Escape or a click elsewhere. */
export function Menu({ label, icon, text, items, children }) {
  const btn = useRef(), box = useRef(), [open, setOpen] = useState(false);
  const place = () => {
    const b = btn.current.getBoundingClientRect(), m = box.current, w = m.offsetWidth, h = m.offsetHeight;
    const rtl = document.documentElement.dir === "rtl", x = rtl ? b.left : b.right - w;
    m.style.left = Math.max(8, Math.min(x, innerWidth - w - 8)) + "px";
    m.style.top = (b.bottom + h + 8 > innerHeight && b.top > h + 8 ? b.top - h - 4 : b.bottom + 4) + "px";
  };
  useEffect(() => {
    const m = box.current;
    const f = (e) => { const on = e.newState === "open"; setOpen(on); if (on) { place(); if (items) m.querySelector("button:not(:disabled)")?.focus(); } };
    const away = (e) => { if (m.matches(":popover-open") && !m.contains(e.target)) m.hidePopover(); };
    m.addEventListener("toggle", f); addEventListener("scroll", away, true);
    return () => { m.removeEventListener("toggle", f); removeEventListener("scroll", away, true); };
  }, []);
  const move = (e) => {
    const by = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!by || !items) return;
    e.preventDefault();
    const all = [...box.current.querySelectorAll("button:not(:disabled)")], at = all.indexOf(document.activeElement);
    all[(at + by + all.length) % all.length]?.focus();
  };
  return html`<button ref=${btn} type="button" class=${text ? "btn sm ghost" : "btn sm icon ghost"} title=${label} aria-label=${label}
    aria-haspopup=${items ? "menu" : "dialog"} aria-expanded=${String(open)}
      onClick=${() => box.current.togglePopover()}><${I} n=${icon} />${text}</button>
    <div ref=${box} class="menu" popover="auto" role=${items ? "menu" : "dialog"} aria-label=${label} onKeyDown=${move}>
      ${items ? items.map(a => html`<button type="button" role="menuitem" key=${a.label} class=${a.danger ? "danger" : ""} disabled=${a.disabled}
        title=${a.title || ""} aria-label=${a.full}
          onClick=${() => { box.current.hidePopover(); btn.current.focus(); a.run(); }}><${I} n=${a.icon} />${a.label}</button>`) : children}</div>`;
}

/* The page buttons for a list that the server sorts and cuts (the Gallery) */
export const serverPages = (total, page, size) => {
  const pages = Math.max(1, Math.ceil(total / size)), at = Math.min(page, pages - 1);
  return { page: at, pages, from: total ? at * size + 1 : 0, to: Math.min(total, at * size + size) };
};

/* The buttons of one row. A row's name is part of each button's own, so "Delete" is never just one of forty. */
export function RowActs({ list, name }) {
  const said = list.filter(a => a?.note), all = list.filter(a => a?.label).map(a => ({ ...a, full: `${a.label}: ${name}` }));
  const room = all.length > 3 ? 2 : 3, first = all.slice(0, room), rest = all.slice(room);  // a menu for one button would be a detour
  return html`${said.map(a => html`<span class="muted sm" key=${a.note} title=${a.title}>${a.note}</span>`)}
    ${first.map(a => a.href ? html`<a key=${a.label} class="btn sm icon ghost" href=${a.href} download=${a.download} target=${a.download ? null : "_blank"}
      rel="noopener noreferrer" title=${a.title || a.label} aria-label=${a.full}><${I} n=${a.icon} /></a>`
      : html`<button type="button" key=${a.icon + a.label} class=${`btn sm ${a.text ? "" : "icon ghost"} ${a.danger ? "danger" : ""}`}
        title=${a.title || a.label} aria-label=${a.full} aria-expanded=${a.open == null ? null : String(a.open)} disabled=${a.disabled} onClick=${a.run}>
      ${a.text ? a.label : html`<${I} n=${a.icon} />`}</button>`)}
    ${rest.length > 0 && html`<${Menu} label=${`More: ${name}`} icon="ellipsis" items=${rest} />`}`;
}

/* one filter: a chip for each choice while they are few, else a drop-down that adds chips */
function Filter({ f, rows, view, change }) {
  const on = view.f[f.id] || [], all = choices(f, rows);
  const set = (v) => change({ f: { ...view.f, [f.id]: v } });
  const flip = (v) => set(on.includes(v) ? on.filter(x => x !== v) : [...on, v]);
  if (all.length < 2 && !on.length) return null;  // one choice for every row: nothing to choose
  const few = all.length <= (f.few ?? 4), shown = few ? all : all.filter(c => on.includes(c[0]));
  /* a value that a link asks for but no row has any more: still shown, so it can be taken off */
  const gone = on.filter(v => !all.some(c => c[0] === v)).map(v => [v, v, 0]);
  return html`<span class="lf" role="group" aria-label=${f.label}>
    ${!few && html`<select class="sel" aria-label=${f.label} value="" onChange=${e => {
      const v = e.currentTarget.value; e.currentTarget.value = ""; if (v) flip(v);
    }}>
      <option value="">${f.label}</option>
        ${all.filter(c => !on.includes(c[0])).map(([v, t, n]) => html`<option value=${v} key=${v}>${t} (${n})</option>`)}</select>`}
    ${[...shown, ...gone].map(([v, t, n]) => html`<button type="button" class="fchip" key=${v} aria-pressed=${String(on.includes(v))}
      disabled=${!n && !on.includes(v)} onClick=${() => flip(v)}>
      <span translate=${f.data ? "no" : null}>${t}</span><i class="num">${n}</i>${on.includes(v) && html`<${I} n="x" s=${12} />`}</button>`)}</span>`;
}

/* The bar over a list: search, filters, sorting by name for a phone, and the View menu. Also used by the Gallery. */
export function ListBar({ label, rows, cols, filters = [], view, change, base, always, find = true, cards, stack, children }) {
  const sortable = cols.filter(c => c.get && c.sort !== false), [id, down] = view.sort[0] || [];
  const hidden = view.cols.length, changed = JSON.stringify(view) !== JSON.stringify(base);
  const mark = (on) => html`<${I} n="check" /><span class="sr">${on ? "shown" : "hidden"}</span>`;
  const few = !always && rows.length <= 5 && !active(view) && !hidden && !view.dense;  // a handful is read at a glance; stacked, it has no headers to sort by
  if (few && !(stack && rows.length > 1 && sortable.length > 1)) return children ? html`<div class="lbar">${children}</div>` : null;
  if (few) { find = false; filters = []; }
  return html`<div class="lbar">
    ${find && html`<div class="inp-i sm-s lq"><${I} n="search" /><input class="inp" type="search" aria-keyshortcuts=${key("f")} placeholder="Search" aria-label=${`Search: ${label}`}
      value=${view.q} onInput=${e => change({ q: e.currentTarget.value })} /></div>`}
    ${filters.map(f => html`<${Filter} key=${f.id} f=${f} rows=${rows} view=${view} change=${change} />`)}
    ${active(view) && html`<button type="button" class="btn sm ghost" onClick=${() => change({ q: "", f: {} })}><${I} n="x" />Clear filters</button>`}
    <span class="grow"></span>${children}
    ${sortable.length > 1 && html`<span class=${"lsort" + (cards ? " on" : "")}>
      <select class="sel" aria-label=${`Sort: ${label}`} value=${id} onChange=${e => change({ sort: [[e.currentTarget.value, false]] })}>
        ${sortable.map(c => html`<option value=${c.id} key=${c.id}>${c.label}</option>`)}</select>
      <button type="button" class="btn sm icon ghost" aria-label=${down ? "Largest or newest first. Turn around" : "Smallest or oldest first. Turn around"}
        title="Turn the order around" onClick=${() => change({ sort: [[id, !down]] })}><${I} n=${down ? "arrow-down" : "arrow-up"} /></button></span>`}
    ${!cards && !few && html`<${Menu} label=${hidden ? `View: ${label} (${hidden} hidden)` : `View: ${label}`} icon="columns-2" text="View">
      <div class="lv"><b>Columns</b>
        ${cols.filter(c => c.label).map(c => { const on = !view.cols.includes(c.id);
          return html`<button type="button" key=${c.id} class="lvc" aria-pressed=${String(on)} disabled=${c.main}
          onClick=${() => change({ cols: on ? [...view.cols, c.id] : view.cols.filter(x => x !== c.id) })}>${mark(on)}${c.label}</button>`; })}
        <b>Rows</b>
        <button type="button" class="lvc" aria-pressed=${String(view.dense)} onClick=${() => change({ dense: !view.dense })}>
          ${mark(view.dense)}Close together</button>
        <button type="button" class="btn sm" disabled=${!changed} onClick=${() => change({ ...base })}><${I} n="rotate-cw" />Reset view</button></div><//>`}
  </div>`;
}

export function Pager({ p, total, view, change, setPage, label }) {
  if (total <= Math.min(view.size, SIZES[1]) && p.pages === 1) return null;
  return html`<nav class="lpage" aria-label=${`Pages: ${label}`}>
    <span class="muted sm">${`${p.from}–${p.to} of ${total}`}</span><span class="grow"></span>
    <select class="sel" aria-label="Rows on a page" value=${String(view.size)} onChange=${e => {
      setPage(0); change({ size: +e.currentTarget.value });
    }}>${SIZES.map(n => html`<option value=${String(n)} key=${n}>${`${n} rows`}</option>`)}</select>
    <button type="button" class="btn sm icon" aria-label="Previous page" disabled=${p.page === 0} onClick=${() => setPage(p.page - 1)}>
      <${I} n="arrow-left" /></button>
    <span class="num sm">${`${p.page + 1} / ${p.pages}`}</span>
    <button type="button" class="btn sm icon" aria-label="Next page" disabled=${p.page >= p.pages - 1} onClick=${() => setPage(p.page + 1)}>
      <${I} n="arrow-right" /></button></nav>`;
}

/* loading, failed, empty, or nothing that matches: four different things, said differently */
export function ListState({ items, shown, error, retry, view, change, empty, cols = 3 }) {
  if (error && !items) return html`<div class="lstate bad" role="alert"><${I} n="triangle-alert" />
    <p><b>This list could not be loaded.</b> <span>${error}</span></p>
    ${retry && html`<button type="button" class="btn sm" onClick=${retry}><${I} n="rotate-cw" />Try again</button>`}</div>`;
  if (!items) return html`<div class="lskel" role="status" aria-label="Loading">
    ${[0, 1, 2, 3].map(i => html`<div key=${i}>${Array.from({ length: Math.min(cols, 5) }, (_, k) => html`<i key=${k}></i>`)}</div>`)}</div>`;
  if (!items.length) return html`<div class="lstate">${empty || "Nothing here yet"}</div>`;
  if (!shown) return html`<div class="lstate"><p>No matches</p><button type="button" class="btn sm" onClick=${() => change({ q: "", f: {} })}>
    <${I} n="x" />Clear filters</button></div>`;
  return null;
}

/* sorted, filtered and cut to a page: for DataList, and for lists that draw their own rows (the Gallery) */
export function useList({ id, items, cols, sort, filters = [], size }) {
  const [view, change, base] = useView(id, { cols, sort, filters, size }), [page, setPage] = useState(0);
  const shown = sortRows(filterRows(items || [], cols, filters, view), cols, view.sort);
  const p = pageOf(shown, page, view.size);
  return { view, base, shown, p, setPage, change: (x) => { if ("q" in x || "f" in x || "sort" in x) setPage(0); change(x); } };
}

/* A list measures itself, not the window: where its columns do not fit side by side, each row stacks into name and values */
function useStack(cols, extra) {
  const box = useRef(), wide = useRef(0), [stack, setStack] = useState(false), need = 190 + (cols - 1) * 92 + extra;
  useLayoutEffect(() => {
    wide.current = 0;
    const look = () => {
      const w = box.current?.clientWidth, t = box.current?.querySelector(".dlw");
      if (!w) return;
      if (t && t.scrollWidth > t.clientWidth + 1) wide.current = w + t.scrollWidth - t.clientWidth;  // long words of another language: wider than the guess
      setStack(w < Math.max(need, wide.current));
    };
    look();
    const o = new ResizeObserver(look); o.observe(box.current);
    return () => o.disconnect();
  }, [need]);
  return [box, stack];
}

/* one small icon button: a stacked row has room for it beside the name */
const lone = (list) => { const a = list.filter(Boolean); return a.length === 1 && !!a[0].label && !a[0].text; };

/* ---------------- the list ---------------- */
export function DataList({ id, label, items, cols, sort, filters, size, rowKey, rowName, acts, batch, error, retry, empty, under, rowCls, always, find, tools,
  cls, choice }) {
  const { view, base, change, shown, p, setPage } = useList({ id, items, cols, sort, filters, size });
  const own = useState(() => new Set()), [picked, setPicked] = choice || own, ticks = !!(batch || choice);
  const vis = cols.filter(c => !view.cols.includes(c.id)), rows = items || [];
  const can = (r) => !batch || batch.some(b => !b.can || b.can(r));
  const chosen = batch ? rows.filter(r => picked.has(rowKey(r)) && can(r)) : [], here = ticks ? p.rows.filter(can) : [];
  const all = here.length > 0 && here.every(r => picked.has(rowKey(r)));
  const pick = (rs, on) => setPicked(s => { const n = new Set(s); rs.forEach(r => on ? n.add(rowKey(r)) : n.delete(rowKey(r))); return n; });
  const order = (c) => { const k = view.sort.findIndex(s => s[0] === c.id); return k < 0 ? null : { k, down: view.sort[k][1] }; };
  const span = vis.length + (ticks ? 1 : 0) + (acts ? 1 : 0);
  const [box, stack] = useStack(vis.length, (ticks ? 40 : 0) + (acts ? 84 : 0));
  const state = ListState({ items, shown: shown.length, error, retry, view, change, empty, cols: vis.length });
  return html`<div ref=${box} class=${"dl" + (stack ? " stack" : "") + (view.dense ? " dense" : "") + (cls ? " " + cls : "")} data-list=${id}>
    <${ListBar} label=${label} rows=${rows} cols=${cols} filters=${filters} view=${view} change=${change} base=${base} always=${always} find=${find}
      stack=${stack}>${typeof tools === "function" ? tools(shown) : tools}<//>
    <p class="sr" role="status">${items && active(view) ? `${shown.length} of ${rows.length} shown` : ""}</p>
    ${error && items && html`<p class="pnote warn-t">Could not refresh: ${error} ${retry
      && html`<button type="button" class="btn sm ghost" onClick=${retry}>Try again</button>`}</p>`}
    ${chosen.length > 0 && html`<div class="lbatch" role="toolbar" aria-label=${`Selected: ${label}`}><b>${`${chosen.length} selected`}</b>
      ${batch.map(b => { const fit = chosen.filter(r => !b.can || b.can(r));
        return html`<button type="button" key=${b.label} class=${"btn sm" + (b.danger ? " danger" : "")} disabled=${!fit.length || b.disabled}
        onClick=${async () => { if (await b.run(fit) !== false) setPicked(new Set()); }}><${I} n=${b.icon} />${b.label}</button>`; })}
      <button type="button" class="btn sm ghost" onClick=${() => setPicked(new Set())}>Clear selection</button></div>`}
    ${state || html`<div class="dlw"><table role="table" aria-label=${label}>
      <thead role="rowgroup"><tr role="row">
        ${ticks && html`<th role="columnheader" scope="col" class="pickc"><label class="hit"><input type="checkbox" aria-label="Select the rows on this page" checked=${all}
          indeterminate=${!all && here.some(r => picked.has(rowKey(r)))} disabled=${!here.length} onChange=${() => pick(here, !all)} /></label></th>`}
        ${vis.map(c => { const o = order(c); return html`<th role="columnheader" scope="col" key=${c.id} class=${(c.num ? "n " : "") + (c.main ? "main" : "")}
          style=${c.width ? { width: c.width } : null} aria-sort=${o?.k === 0 ? (o.down ? "descending" : "ascending") : null}>
          ${c.get && c.sort !== false ? html`<button type="button" class=${o ? "on" : ""} title="Sort. Ctrl+click adds it as a second column"
            onClick=${e => change({ sort: nextSort(view.sort, c.id, e.ctrlKey || e.metaKey) })}>
            <span>${c.label}</span><span class="ar" aria-hidden="true"><${I} n=${o?.down ? "arrow-down" : "arrow-up"} s=${13} />
              ${o && view.sort.length > 1 ? html`<sub>${o.k + 1}</sub>` : ""}</span></button>` : c.label}</th>`; })}
        ${acts && html`<th role="columnheader" scope="col" class="ends"><span class="sr">Actions</span></th>`}</tr></thead>
      <tbody role="rowgroup">${p.rows.map(r => { const k = rowKey(r), more = under?.(r), on = picked.has(k);
        return html`<tr role="row" key=${k} class=${(on ? "sel-row " : "") + (rowCls?.(r) || "")}>
        ${ticks && html`<td role="cell" class="pickc"><label class="hit"><input type="checkbox" aria-label=${`Select: ${rowName(r)}`}
          checked=${on && can(r)} disabled=${!can(r)} onChange=${() => pick([r], !on)} /></label></td>`}
        ${vis.map(c => html`<td role="cell" key=${c.id} class=${(c.num ? "n " : "") + (c.main ? "main " : "") + (c.cls || "")} data-l=${c.label}>
          ${c.cell ? c.cell(r) : c.get(r) ?? html`<span class="faint">–</span>`}</td>`)}
        ${acts && html`<td role="cell" class=${"ends" + (!ticks && lone(acts(r)) ? " lone" : "")}>
          <div><${RowActs} list=${acts(r)} name=${rowName(r)} /></div></td>`}</tr>
        ${more && html`<tr role="row" key=${k + " more"} class=${"under " + (rowCls?.(r) || "")}><td role="cell" colspan=${span}>${more}</td></tr>`}`;
        })}</tbody></table></div>`}
    <${Pager} p=${p} total=${shown.length} view=${view} change=${change} setPage=${setPage} label=${label} />
  </div>`;
}

/* Rows of settings or of a few fixed facts: a layout, nothing to sort. Anything with many of the same is a DataList. */
export const Rows = ({ cls, children }) => html`<div class=${"rows" + (cls ? " " + cls : "")}>${children}</div>`;
/* how long ago, with the exact time when pointed at */
export const When = ({ t }) => t ? html`<time datetime=${new Date(t * 1000).toISOString()} title=${new Date(t * 1000).toLocaleString(loc())}>
  ${ago(t)}</time>` : html`<span class="faint">–</span>`;
/* the name of a thing with a smaller line under it, for the main column */
export function Name({ b, small, mono, data, title, pre, children }) {
  const t = html`<span class="lname" title=${title}><b class=${mono ? "mono" : ""} translate=${data ? "no" : null}>${b}${children}</b>
    ${small && html`<small>${small}</small>`}</span>`;
  return pre ? html`<span class="lcell">${pre}${t}</span>` : t;  // pre: a lamp or an icon before the name
}
