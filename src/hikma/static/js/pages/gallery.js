/* Hikma dashboard · pages/gallery.js: what was made: the cards, one result in full, and the page with all of them. */
import { html, useState, useEffect } from "../preact.js";
import { Modal, useJSON } from "../components.js";
import { ListBar, ListState, Name, Pager, When, serverPages, useView } from "../list.js";
import { active } from "../listcore.js";
import { Compare } from "./compare.js";
import { Model3D } from "../viewer3d.js";
import { ago, api, GB, go, I, KIND_ICON, loc } from "../lib.js";

export function Card({ it, onOpen, selecting, selected, onSelect, v }) {
  const [bad, setBad] = useState(false);
  useEffect(() => { if (v) setBad(false); }, [v]);  // its picture was made just now
  return html`<button class=${"card" + (selected ? " sel" : "")} onClick=${selecting ? onSelect : onOpen} title=${it.prompt || it.rel}
    aria-pressed=${selecting ? String(!!selected) : null}>
    <div class="cimg">${(it.type === "image" || it.type === "video" || it.type === "3d") && !bad
      ? html`<img loading="lazy" src=${"/api/thumb?f=" + encodeURIComponent(it.rel) + "&m=" + it.mtime + (v ? "&v=" + v : "")} alt=""
        onError=${() => setBad(true)} />`
      : html`<${I} n=${KIND_ICON[it.type] || "file-text"} s=${30} />`}
      ${it.type === "video" && html`<span class="badge"><${I} n="play" />${it.duration ? it.duration.toFixed(1) + " s" : ""}</span>`}
      ${it.type === "3d" && html`<span class="badge"><${I} n="box" />3D</span>`}
      ${selecting && html`<span class="tick"><${I} n=${selected ? "circle-check" : "circle"} /></span>`}</div>
    <div class="cmeta"><b>${it.prompt ? it.prompt : it.rel.split("/").pop()}</b>
      <small>${[it.models[0], it.w ? `${it.w}×${it.h}` : null, ago(it.mtime)].filter(Boolean).join(" · ")}</small></div>
  </button>`;
}

export function Viewer({ it, ui, onClose, onChanged }) {
  const src = "/api/output?f=" + encodeURIComponent(it.rel);
  const asTemplate = async () => {
    const d = await api("template", { file: it.rel });
    if (d.ok) { ui.toast(d.message); onClose(); go("create"); } else ui.toast(d.error, true);
  };
  const del = () => ui.act("del:" + it.rel, "output-delete", { files: [it.rel] },
    { title: "Move to the trash?", text: it.rel + " goes to the server's Trash, where it can be restored.", yes: "Move to trash", danger: true })
    .then(() => { onClose(); onChanged && onChanged(); });
  /* the first look at a 3D model leaves its picture for the Gallery card, if the card has none yet; a model that was
     turned over leaves its new picture in place of the old one */
  const keep = async (picture, again = false) => {
    const has = !again && await fetch("/api/thumb?f=" + encodeURIComponent(it.rel) + "&m=" + it.mtime).then(r => r.ok, () => true);
    if (has) return;
    const d = await api("model-picture", { file: it.rel, picture, again }).catch(() => null);
    if (d?.ok && it._pictured) it._pictured();
  };
  return html`<${Modal} cls="media viewer" onClose=${onClose} label=${it.rel}>
    <div class="vwrap">
      <div class=${"stage" + (it.type === "3d" ? " s3d" : "")}>
        ${it.type === "image" ? html`<img src=${src} alt=${it.prompt || it.rel} />` : it.type === "video"
        ? html`<video src=${src} controls autoplay loop playsinline></video>`
        : it.type === "audio" ? html`<audio src=${src} controls autoplay></audio>`
        : it.type === "3d" ? html`<${Model3D} src=${src} name=${it.rel} size=${it.size} onPicture=${keep} />`
        : html`<div class="noprev"><${I} n=${KIND_ICON[it.type] || "file-text"} s=${40} />
          <p>This file has no preview here. Download it to open it.</p></div>`}</div>
      <aside class="vside">
        <div class="vh"><b class="mono">${it.rel}</b><button class="btn icon ghost" aria-label="Close" onClick=${onClose}><${I} n="x" /></button></div>
        <div class="kvs">
          ${[["Made", new Date(it.mtime * 1000).toLocaleString(loc())],
            ["Size", `${GB(it.size)}${it.w ? ` · ${it.w}×${it.h}` : ""}${it.duration ? ` · ${it.duration.toFixed(1)} s` : ""}`],
             ["Model", it.models.join(", ")], ["LoRA", it.loras.join(", ")], ["Seed", it.seed], ["Steps", it.steps]].filter(r => r[1] !== null
               && r[1] !== undefined && r[1] !== "")
            .map(([k, x]) => html`<div key=${k}><span>${k}</span><code>${x}</code></div>`)}</div>
        ${it.prompt && html`<div class="vprompt"><span>Prompt</span><p>${it.prompt}</p>
          <button class="btn sm ghost" onClick=${() => {
            navigator.clipboard?.writeText(it.prompt); ui.toast("Prompt copied");
          }}><${I} n="copy" />Copy</button></div>`}
        <div class="vacts">
          <a class="btn sm" href=${src} download=${it.rel.split("/").pop()}><${I} n="download" />Download</a>
          ${it.has_workflow && html`<button class="btn sm" onClick=${asTemplate}><${I} n="repeat" />Make more like this</button>`}
          <button class="btn sm danger" onClick=${del}><${I} n="trash-2" />Delete</button></div>
      </aside></div>
  <//>`;
}

const GCOLS = [["time", "Date"], ["name", "Name"], ["size", "Size"], ["length", "Length"]].map(([id, label]) => ({ id, label, get: () => null }));
const AGES = [["day", "Last day"], ["week", "Last week"], ["month", "Last month"], ["year", "Last year"]];
export function GalleryPage({ ui }) {
  /* the server sorts, filters and cuts to a page, because there can be thousands: the list's bar only sets the view */
  const shape = { cols: GCOLS, sort: "-time", size: 50, filters: [{ id: "type" }, { id: "model" }, { id: "when" }] };
  const [view, change, base] = useView("gallery", shape), [page, setPage] = useState(0), [qq, setQQ] = useState(view.q);
  const [selecting, setSelecting] = useState(false), [sel, setSel] = useState(new Set()), [cmp, setCmp] = useState(null), [pics, setPics] = useState({});
  const f = (id) => (view.f[id] || []), [by, down] = view.sort[0];
  const path = "gallery?" + new URLSearchParams({ type: f("type").join(","), model: f("model").map(encodeURIComponent).join(","), when: f("when").join(","),
    q: qq, sort: by, order: down ? "down" : "up", offset: page * view.size, limit: view.size });
  const [G, reload, err] = useJSON(path, [path], 30000);
  const move = (x) => { setPage(0); change(x); };
  const filters = [
    { id: "type", label: "Type", choices: [["image", "Images"], ["video", "Videos"], ["3d", "3D"], ["audio", "Sound"]].map(([k, t]) =>
      [k, t, G?.counts[k] || 0]) },
    { id: "model", label: "Made by", few: 0, choices: (G?.models || []).map(([m, n]) => [m, m, n]) },
    { id: "when", label: "When", few: 0, choices: AGES.map(([k, t]) => [k, t, G?.ages?.[k] || 0]) }];
  const p = G ? serverPages(G.count, page, view.size) : null;
  useEffect(() => { if (p && page > p.page) setPage(p.page); }, [p?.pages]);
  useEffect(() => { const t = setTimeout(() => setQQ(view.q), 300); return () => clearTimeout(t); }, [view.q]);
  const del = () => ui.act("bulkdel", "output-delete", { files: [...sel] }, { title: `Move ${sel.size} file${sel.size > 1 ? "s" : ""} to the trash?`,
    text: "They go to the server's Trash, where they can be restored.", yes: "Move to trash", danger: true }).then(() => {
      setSel(new Set()); setSelecting(false); reload();
    });
  const picked = (G?.items || []).filter(it => sel.has(it.rel));
  const two = sel.size === 2 && picked.length === 2 && picked[0].type === picked[1].type && ["image", "video"].includes(picked[0].type)
    ? [...picked].sort((x, y) => x.mtime - y.mtime) : null;
  return html`<div class="grid page">
    <div class="pagehead"><h1>Gallery</h1>
      <p class="muted">${G ? `${G.count} file${G.count === 1 ? "" : "s"} · ${GB(G.bytes)} in ~/Pictures/AI` : "Everything ComfyUI has made."}</p></div>
    <section class="panel" data-span="12">
      <div class="dl gal">
        <${ListBar} label="Gallery" rows=${[]} cols=${GCOLS} filters=${filters} view=${view} change=${move} base=${base} always cards>
          ${selecting ? html`<button type="button" class="btn sm" disabled=${!two} title="Choose two pictures or two videos to see them one over the other"
            onClick=${() => setCmp(two)}><${I} n="columns-2" />Compare</button>
            <button type="button" class="btn sm danger" disabled=${!sel.size} onClick=${del}><${I} n="trash-2" />Delete ${sel.size || ""}</button>
              <button type="button" class="btn sm ghost" onClick=${() => {
              setSelecting(false); setSel(new Set());
            }}>Done</button>`
            : html`<button type="button" class="btn sm ghost" onClick=${() => setSelecting(true)}><${I} n="circle-check" />Select</button>`}<//>
        ${ListState({ items: G && (G.all ?? G.count) ? G.items.length || active(view) ? [1] : [] : G ? [] : null, shown: G?.items.length, error: err,
          retry: reload, view, change: move, empty: "Nothing made yet." })
          || html`<div class="cards">${G.items.map(it => html`<${Card} key=${it.rel} it=${it} selecting=${selecting} selected=${sel.has(it.rel)}
            onSelect=${() => setSel(s => {
              const n = new Set(s); n.has(it.rel) ? n.delete(it.rel) : n.add(it.rel); return n;
            })} v=${pics[it.rel]} onOpen=${() => ui.setMedia2({ ...it, _reload: reload, _pictured: () => setPics(p => ({ ...p, [it.rel]: Date.now() }))
              })} />`)}</div>`}
        ${p && html`<${Pager} p=${p} total=${G.count} view=${view} change=${move} setPage=${setPage} label="Gallery" />`}</div>
    </section>
    ${cmp && html`<${Compare} items=${cmp} onClose=${() => setCmp(null)} />`}
  </div>`;
}
