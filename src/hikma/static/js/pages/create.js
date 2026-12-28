/* Hikma dashboard · pages/create.js: a new picture, video, sound or 3D model from a saved workflow. */
import { html, useState, useEffect } from "../preact.js";
import { NumberInput, Panel, useJSON } from "../components.js";
import { DataList, Name } from "../list.js";
import { usualText } from "./now.js";
import { api, clock, I, KIND_ICON, Kind, liveModel, lsGet, lsSet, modeConfirm, riskText, now, takeGoto } from "../lib.js";
import { Card } from "./gallery.js";

export function ImageField({ f, value, onChange, ui, up }) {
  const [prev, setPrev] = useState(null), [busy, setBusy] = useState(false);
  const pick = async (file) => {
    if (!file) return;
    if (!/^image\/(png|jpe?g|webp)$/.test(file.type)) return ui.toast("Use a PNG, JPEG or WebP image", true);
    if (file.size > 25 * 2 ** 20) return ui.toast("Images up to 25 MB", true);
    setBusy(true); setPrev(URL.createObjectURL(file));
    const data = await new Promise(res => { const r = new FileReader(); r.onload = () => res(String(r.result).split(",")[1]); r.readAsDataURL(file); });
    const d = await api("comfy-upload", { name: file.name, data });
    setBusy(false);
    d.ok ? onChange(d.message) : ui.toast(d.error, true);
  };
  return html`<div class="field"><span>${f.label}</span>
    <label class=${"drop" + (up ? "" : " off")} onDragOver=${e => e.preventDefault()} onDrop=${e => { e.preventDefault(); pick(e.dataTransfer.files[0]); }}>
      ${prev ? html`<img src=${prev} alt="" />` : html`<${I} n="image" s=${22} />`}
      <span>${busy ? "Uploading…" : value && value !== f.value ? value : prev ? ""
        : `Drop an image or tap to choose${f.value ? ` (now: ${f.value})` : ""}`}</span>
      <input type="file" accept="image/png,image/jpeg,image/webp" class="hidden-file" disabled=${!up}
        onChange=${e => pick(e.currentTarget.files[0])} /></label></div>`;
}

/* numbers of a workflow that have a natural range: offered as buttons or a slider, not a box to type in */
const KNOWN = { "Batch size": { min: 1, max: 16, step: 1, look: "stepper" }, "Steps": { min: 1, max: 150, step: 1, look: "stepper" },
  "Denoise": { min: 0, max: 1, step: 0.05, look: "slider" } };
const SHAPES = [["Wide", 16, 9], ["Tall", 9, 16], ["Square", 1, 1], ["Photo", 3, 2], ["Portrait", 2, 3]];
export function CreatePage({ S, ui }) {
  const [Tp, reload] = useJSON("templates", [], 0);
  const [sel, setSel] = useState(() => takeGoto()?.template || lsGet("hikma.tpl", null));
  const [v, setV] = useState({}), [more, setMore] = useState(false), [count, setCount] = useState(1), [fixed, setFixed] = useState({});
  const up = S.comfy?.up;
  const t = Tp?.find(x => x.id === sel) || Tp?.[0];
  const [H, reloadH] = useJSON("held", [], 30000);
  const [later, setLater] = useState(false), [at, setAt] = useState("");
  const [fit] = useJSON(t ? "create-fit?template=" + t.id : null, [t?.id, S.comfy?.job_id, liveModel(S)?.id], 20000);
  const tight = fit && fit.known && !fit.fits;
  useEffect(() => { if (t) { lsSet("hikma.tpl", t.id); setV({}); setFixed({}); } }, [t?.id]);
  if (!Tp) return html`<div class="pagemsg">Loading…</div>`;
  const f = t?.fields;
  const val = (k, d) => v[k] ?? d;
  const main = f?.texts.find(x => !x.negative), neg = f?.texts.filter(x => x.negative) || [], other = f?.texts.filter(x => x !== main && !x.negative) || [];
  const calm = S.power_risk?.safe != null ? String(S.power_risk.safe).padStart(2, "0") + ":00" : "";
  const submit = (holdUntil) => {
    const texts = {}, numbers = {}, images = {}, seeds = {};
    for (const x of f.texts) if (v[x.key] != null) texts[x.key] = v[x.key];
    for (const x of f.numbers) if (v[x.key] != null && v[x.key] !== "") numbers[x.key] = v[x.key];
    for (const x of f.images) if (v[x.key] != null) images[x.key] = v[x.key];
    for (const x of f.seeds) seeds[x.key] = fixed[x.key] != null && fixed[x.key] !== "" ? +fixed[x.key] : "random";
    if (holdUntil) return ui.act("create", "create-later", { template: t.id, texts, numbers, images, seeds, count, at: holdUntil }).then(() => {
      setLater(false); reloadH();
    });
    ui.act("create", "create", { template: t.id, texts, numbers, images, seeds, count, force: !!tight },
      tight ? { title: "Not enough free memory", text: fit.text, yes: "Queue anyway", danger: true } : null);
  };
  const tplAct = (body, confirm) => ui.act("tpl:" + t.id, "template", { id: t.id, ...body }, confirm).then(reload);
  /* a width and a height become shapes of about the size the workflow was saved with; frames with a frame rate become seconds */
  const one = (label) => { const xs = (f?.numbers || []).filter(x => x.label === label); return xs.length === 1 ? xs[0] : null; };
  const W = one("Width"), Hn = one("Height"), Ln = one("Length (frames)"), Fp = one("Frames per second");
  const area = W && Hn ? W.value * Hn.value : 0, grid = (n) => Math.max(64, Math.round(n / 32) * 32);
  const shape = area > 0 && SHAPES.map(([name, a, b]) => { const w = grid(Math.sqrt(area * a / b)); return [name, w, grid(w * b / a)]; });
  const fps = Fp ? +val(Fp.key, Fp.value) || 24 : 0;
  const length = Ln && fps > 0 && [2, 3, 5, 8, 10].map(sec => [sec, Math.round(fps * sec / 8) * 8 + 1]);
  const jobs = S.comfy_jobs?.jobs || [];
  return html`<div class="grid page">
    <div class="pagehead"><h1>Create</h1><p class="muted">Make images and videos from your saved workflows, from any device.</p></div>
    ${!up && html`<div class="alert warn" data-span="12"><${I} n="triangle-alert" /><span>ComfyUI is stopped, so new jobs can't start.</span>
      <button class="btn sm" onClick=${() => ui.act("svc:comfyui", "service", { name: "comfyui", action: "start" })}>Start ComfyUI</button>
      <button class="btn sm" onClick=${ui.videoMode}>Video mode</button></div>`}
    <div class="tplrow" data-span="12" role="tablist" aria-label="Templates">
      ${Tp.map(x => html`<button role="tab" aria-selected=${String(x.id === t?.id)} class="tpl" key=${x.id} onClick=${() => setSel(x.id)}>
      <${Kind} k=${x.kind} /><span><b>${x.name}</b><small>${x.models[0] || ""}</small></span>${x.favorite && html`<${I} n="star" />`}</button>`)}</div>
    ${t && html`<section class="panel" data-span="12">
      <div class="ph"><h2><${I} n=${KIND_ICON[t.kind] || "image"} />${t.name}</h2><div class="acts">
        <button class="btn sm icon ghost" title=${t.favorite ? "Unpin" : "Pin to the front"} aria-label="Favourite"
          onClick=${() => tplAct({ favorite: !t.favorite })}><${I} n=${t.favorite ? "pin-off" : "pin"} /></button>
        <button class="btn sm icon ghost" title="Rename" aria-label="Rename template" onClick=${async () => {
          const n = await ui.ask({ title: "Rename this template", input: { label: "Template name", value: t.name, max: 60 }, yes: "Rename" });
          if (n) tplAct({ name: n });
        }}><${I} n="pencil" /></button>
        <button class="btn sm icon ghost danger" title="Delete template" aria-label="Delete template"
          onClick=${() => tplAct({ delete: true }, { title: "Delete this template?", text: t.name + ". Your images and videos are not touched.", yes: "Delete",
          danger: true })}><${I} n="trash-2" /></button></div></div>
      <p class="pnote">${[t.models.join(", "), t.loras.length ? "LoRA: " + t.loras.join(", ") : null, t.source ? "from " + t.source
        : null].filter(Boolean).join(" · ")}</p>
      ${tight && html`<div class="alert warn memwarn"><${I} n="triangle-alert" /><span>${fit.text}</span>
        ${liveModel(S) && html`<button class="btn sm"
          onClick=${() => ui.act("mode", "mode", { mode: "video", unload: true }, modeConfirm(S, "video"))}>Unload the chat model</button>`}</div>`}
      ${t.kind === "video" && riskText(S) && html`<p class="pnote warn-t">${riskText(S)} A long job may be cut off.</p>`}
      <div class="createform">
        ${main && html`<label class="field"><span>${main.label}</span><textarea class="inp ta big" rows="5" value=${val(main.key, main.value)}
          onInput=${e => setV({ ...v, [main.key]: e.currentTarget.value })}></textarea></label>`}
        ${f.images.map(x => html`<${ImageField} key=${x.key} f=${x} ui=${ui} up=${up} value=${v[x.key]} onChange=${n => setV(o => ({ ...o, [x.key]: n }))} />`)}
        ${(shape || length) && html`<div class="frow">
          ${shape && html`<div class="field"><span class="flabel"><${I} n="ruler" />Shape</span><div class="pks" role="group" aria-label="Shape">
            ${shape.map(([name, w, h]) => html`<button type="button" class="pk" key=${name}
              aria-pressed=${String(+val(W.key, W.value) === w && +val(Hn.key, Hn.value) === h)} title=${`${w} × ${h}`}
              onClick=${() => setV({ ...v, [W.key]: w, [Hn.key]: h })}>${name}</button>`)}
                <span class="muted sm num" translate="no">${`${val(W.key, W.value)} × ${val(Hn.key, Hn.value)}`}</span></div></div>`}
          ${length && html`<div class="field"><span class="flabel"><${I} n="clock" />Length</span><div class="pks" role="group" aria-label="Length">
            ${length.map(([sec, n]) => html`<button type="button" class="pk" key=${sec} aria-pressed=${String(+val(Ln.key, Ln.value) === n)}
              title=${`${n} frames`} onClick=${() => setV({ ...v, [Ln.key]: n })}>${`${sec} s`}</button>`)}
            <span class="muted sm num">${`${((+val(Ln.key, Ln.value) - 1) / fps).toFixed(1)} s`}</span></div></div>`}</div>`}
        ${f.numbers.length > 0 && html`<div class="numgrid">
          ${f.numbers.map(x => { const k = KNOWN[x.label]; return html`<label class=${"field" + (k?.look === "slider" ? " wide2" : "")} key=${x.key}
          title=${x.nodes.join(", ")}><span>${x.label}</span>
          ${k ? html`<${NumberInput} ...${k} label=${x.label} value=${val(x.key, x.value) === "" ? null : +val(x.key, x.value)}
            onChange=${n => setV({ ...v, [x.key]: n ?? "" })} />`
            : html`<input class="inp" type="number" step=${x.int ? 1 : "any"} value=${val(x.key, x.value)}
              onInput=${e => setV({ ...v, [x.key]: e.currentTarget.value })} />`}</label>`; })}
          ${f.seeds.map(x => html`<label class="field" key=${x.key} title=${x.label}><span>Seed${f.seeds.length > 1 ? " · " + x.label.slice(0, 18) : ""}</span>
            <input class="inp" type="number" placeholder="random" value=${fixed[x.key] ?? ""}
              onInput=${e => setFixed({ ...fixed, [x.key]: e.currentTarget.value })} /></label>`)}</div>`}
        ${(neg.length > 0 || other.length > 0) && html`<button class="btn sm ghost morebtn" onClick=${() => setMore(!more)}>
          <${I} n=${more ? "chevron-down" : "chevron-right"} />
          ${[neg.length && "what to avoid",
            other.length && `${other.length} more text field${other.length > 1 ? "s" : ""}`].filter(Boolean).join(" and ")}</button>`}
        ${more && [...neg, ...other].map(x => html`<label class="field" key=${x.key}><span>${x.negative ? "Avoid · " : ""}${x.label}</span>
          <textarea class="inp ta" rows="3" value=${val(x.key, x.value)} onInput=${e => setV({ ...v, [x.key]: e.currentTarget.value })}></textarea></label>`)}
        <div class="gobar"><label class="field sm-f"><span>Jobs to queue</span>
          <select class="sel" value=${count} onChange=${e => setCount(+e.currentTarget.value)}>
          ${[1, 2, 3, 4, 6, 8].map(n => html`<option value=${n}>${n}</option>`)}</select></label>
          <span class="muted sm">${f.seeds.length ? "Each one gets a new random seed unless you set one." : ""}
            ${t.mem ? html` <span title="The most memory ComfyUI held during past runs of this template">
            ${`Past runs used up to ${Math.round(t.mem.peak / 2 ** 30)} GiB of memory.`}</span>` : ""}
            ${usualText(t.usual) ? ` ${usualText(t.usual)}.` : ""}</span><span class="grow"></span>
          ${Object.keys(v).length > 0 && html`<button class="btn ghost" onClick=${() => setV({})}>Reset</button>`}
          <button class="btn ghost" aria-expanded=${String(later)} onClick=${() => {
            setLater(!later); if (!at) setAt(calm || "07:00");
          }}><${I} n="clock" />Later</button>
          <button class="btn primary" disabled=${!up || ui.busy.has("create")} onClick=${() => submit()}><${I} n="play" />
            ${ui.busy.has("create") ? "Queuing…" : count > 1 ? `Make ${count}` : "Make it"}</button></div>
        ${later && html`<div class="gobar laterbar">
          <span class="muted sm">${calm ? `The power often goes around this hour. ${calm} is the next calm hour.` : "Hikma keeps the job and queues it when the clock shows this time, also after a restart."}</span><span class="grow"></span>
          <label class="field sm-f"><span>Start at</span><input class="inp" type="time" value=${at} onInput=${e => setAt(e.currentTarget.value)} /></label>
          <button class="btn" disabled=${!/^\d\d:\d\d$/.test(at) || ui.busy.has("create")} onClick=${() => submit(at)}>
            <${I} n="hourglass" />Hold until then</button></div>`}
      </div></section>`}
    ${H && H.length > 0 && html`<${Panel} id="cr-held" span=${12} title="Waiting for their time" icon="hourglass">
      <${DataList} id="held" label="Waiting for their time" items=${H} sort="time" rowKey=${h => h.id} rowName=${h => h.title} cols=${[
          { id: "name", label: "What", main: true, get: h => h.title, cell: h => html`<${Name} b=${h.title} data />` },
          { id: "count", label: "Jobs", num: true, get: h => h.count },
          { id: "time", label: "Starts", num: true, get: h => h.due, cell: h => `at ${clock(h.due)}` }]}
        acts=${h => [{ label: "Cancel", text: true, disabled: ui.busy.has("held:" + h.id), run: () => ui.act("held:" + h.id, "held-cancel",
          { id: h.id }).then(reloadH) }]} /><//>`}
    ${jobs.length > 0 && html`<${Panel} id="cr-q" span=${12} title="In progress" icon="loader-circle">
      <${DataList} id="queue" label="In progress" items=${jobs.map((j, i) => ({ ...j, n: i }))} sort="order" rowKey=${j => j.id}
        rowName=${j => j.models[0] || "Workflow"} cols=${[
          { id: "name", label: "What", main: true, get: j => j.models[0] || "Workflow", text: j => `${j.models[0] || ""} ${j.prompt || ""}`,
            cell: j => html`<${Name} pre=${html`<span class="led ${j.state === "running" ? "warn blink" : ""}"></span>`} b=${j.models[0] || "Workflow"}
            small=${j.prompt && html`<span translate="no" dir="auto">${j.prompt}</span>`} title=${j.prompt} />` },
          { id: "order", label: "Order", num: true, get: j => j.n, text: () => "", cell: j => j.n + 1 },
          { id: "status", label: "Status", get: j => j.state, cell: j => j.state === "running" && S.comfy.progress
            ? html`<span class="num">${Math.round(S.comfy.progress.step / S.comfy.progress.total * 100)}%</span>` : html`<span class="tag">
            ${j.state}</span>` }]}
        filters=${[{ id: "status", label: "Status", get: j => j.state }]} /><//>`}
    <${Recent} ui=${ui} />
  </div>`;
}

export function Recent({ ui }) {
  const [G] = useJSON("gallery?limit=8", [], 15000);
  if (!G || !G.items.length) return null;
  return html`<${Panel} id="cr-recent" span=${12} title="Latest results" icon="image"
    acts=${html`<a class="btn sm ghost" href="#gallery">Gallery <${I} n="arrow-right" /></a>`}>
    <div class="cards small">${G.items.map(it => html`<${Card} key=${it.rel} it=${it} onOpen=${() => ui.setMedia2(it)} />`)}</div><//>`;
}
