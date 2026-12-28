/* Hikma dashboard · pages/newer.js: newer models than the ones installed (Models page) */
import { html, useState, useEffect, useRef } from "../preact.js";
import { Panel, useJSON } from "../components.js";
import { DataList, Name } from "../list.js";
import { GB, I, ago, fmtN } from "../lib.js";

const PURPOSE = {
  "text-generation": "Chat", "image-text-to-text": "Chat with pictures", "any-to-any": "Chat with pictures and sound", "text-to-image": "Pictures from text",
  "image-to-image": "Picture editing", "text-to-video": "Video from text", "image-to-video": "Video from a picture", "image-to-3d": "3D from a picture",
  "text-to-3d": "3D from text", "automatic-speech-recognition": "Speech to text", "text-to-speech": "Text to speech", "text-to-audio": "Sound",
  translation: "Translation", "mask-generation": "Cut-outs", "depth-estimation": "Depth", "image-segmentation": "Cut-outs", "feature-extraction": "Search",
};
const WHY = { hidden: "hidden by you", build: "builds of models you have", older: "not newer than what you have", smaller: "smaller than what you have",
  "too big": "too big for this machine" };
const VERDICT = { better: ["ok", "Its page says it is better"], different: ["acc", "For another purpose"], "not better": ["warn", "Not better by its own page"],
  unclear: ["", "Its page does not say"] };
const HF = "https://huggingface.co/";
const bare = (repo) => repo.split("/").pop();
const KIND = { changed: ["Replaced", "The file in its repository was replaced. Your copy is the older one."],
  newer: ["Newer version", "A newer version from the same publisher"],
  variant: ["With your words", "You have this model without such a version."],
    look: ["Worth a look", "Recent and popular, for something this server already does"] };
const nameOf = (f) => f.kind === "changed" ? f.names.join(", ") : f.kind === "variant" ? bare(f.have) : f.repo;
/* the repositories whose files can be opened from a finding */
const chipsOf = (f) => f.kind === "variant" ? f.repos.map(r => r.repo) : f.kind === "newer" && f.chat
  ? [...(f.builds || []), ...(f.wanted || [])].map(b => b.repo) : [f.repo];

export function NewerPanel({ S, ui, onFiles }) {
  const [N, reload] = useJSON("model-updates", [], 30000);
  const [cards, setCards] = useState(false), [showHidden, setShowHidden] = useState(false), [showUnknown, setShowUnknown] = useState(false);
  const task = (S.tasks || []).find(t => t.kind === "models" && t.status === "running");
  const was = useRef(!!task);
  useEffect(() => { if (was.current && !task) reload(); was.current = !!task; }, [!!task]);
  if (!N) return null;
  const can = S.me?.role !== "viewer", admin = S.me?.role === "admin", busy = !!task || N.running || ui.busy.has("newer");
  const check = (names) => ui.act("newer", "model-updates-check", { cards, names }, names ? { title: "Search by file name?",
    text: `Hikma has no record of where ${N.files.total
      - N.files.known} model files came from. To find out, it searches Hugging Face for their names, so those file names are sent there as search words.`,
      yes: "Search" } : undefined).then(reload);
  const hide = (key, on) => ui.act("hide:" + key, "model-updates-hide", { key, on }).then(reload);
  const saveWords = (v) => { if (v.trim() !== N.words.join(", ")) ui.act("newer-set", "model-updates-set", { words: v }).then(reload); };
  const setOrigin = (f, repo) => ui.act("origin:" + f.path, "model-origin", { path: f.path, repo }).then(reload);

  const files = (repo, label) => html`<button class="chip link" key=${repo} title="Show this repository's files below" onClick=${() => onFiles(repo)}>
    <${I} n="download" />${label ? html`<span>${label}</span>` : html`<span translate="no">${repo}</span>`}</button>`;
  const said = (f) => f.card && html`<small class="wrap say"><span class=${"tag " + VERDICT[f.card.verdict][0]}>${VERDICT[f.card.verdict][1]}</span> <span
    translate="no" dir="auto">${f.card.summary}</span></small>`;

  const left = Object.entries(N.left_out).filter(([k]) => k !== "hidden");
  return html`<${Panel} id="m-newer" span=${12} title="Newer models" icon="sparkles"
      acts=${html`${N.checked && html`<span class="muted sm"><span>Checked</span> ${ago(N.checked)}</span>`}
        ${can && html`<label class="chk"
          title="The loaded chat model reads each new model's page and says what it claims. This uses the GPU for a few minutes.">
          <input type="checkbox" checked=${cards} onChange=${e => setCards(e.currentTarget.checked)} />Read their pages</label>
          <button class="btn sm" disabled=${busy} onClick=${() => check(false)}><${I} n="refresh-cw" />${busy ? "Checking…" : "Check now"}</button>`}`}>
    <p class="pnote">What has appeared on Hugging Face since you got your models. Hikma only lists; every download is your own click.</p>
    ${task && html`<div class="padded"><div class="task running"><div class="t1"><b>${task.detail || "Checking…"}</b><span class="grow"></span>
      ${task.progress != null && html`<span class="num">${Math.round(task.progress)}%</span>`}</div>
      ${task.progress != null && html`<div class="track"><i style=${{ width: task.progress + "%" }}></i></div>`}</div></div>`}
    ${!N.checked && !task && html`<div
      class="quiet mx">No check has run yet. A check asks Hugging Face about each model you have. It takes a minute or two.</div>`}
    ${N.checked && !N.findings.length && !task && html`<div class="quiet mx">Nothing newer was found.</div>`}
    ${N.notes.map(n => html`<p class="pnote warn-t" key=${n}>${n}</p>`)}

    ${N.findings.length > 0 && html`<${DataList} id="newer" label="Newer models" items=${N.findings} sort="kind,-released" rowKey=${f => f.key}
      rowName=${nameOf} cols=${[
        { id: "name", label: "Model", main: true, get: nameOf, text: f => `${nameOf(f)} ${f.have || ""} ${f.license || ""}`,
          cell: f => html`<${Name} b=${html`<span translate="no">${nameOf(f)}</span>`} title=${nameOf(f)}
          small=${f.kind === "newer" ? html`<span>You have:</span> <span translate="no">${bare(f.have)}</span>` : f.based_on
            ? html`<span>Built on:</span> <span translate="no">${bare(f.based_on)}</span>` : f.license ? html`<span translate="no">${f.license}</span>` : null}>
            ${N.new.includes(f.key) && html` <span class="tag ok">new</span>`}
              ${f.gated && html` <span class="tag warn" title="Needs a Hugging Face login and accepted terms">gated</span>`}<//>` },
        { id: "kind", label: "Why", get: f => Object.keys(KIND).indexOf(f.kind), text: f => KIND[f.kind][0],
          cell: f => html`<span class="tag" title=${KIND[f.kind][1]}>${KIND[f.kind][0]}</span>` },
        { id: "purpose", label: "For", get: f => PURPOSE[f.purpose] || f.purpose || null, cell: f => f.purpose ? html`<span class="sm nowrap">
          ${PURPOSE[f.purpose] || f.purpose}</span>` : html`<span class="faint">–</span>` },
        { id: "size", label: "Size", num: true, get: f => f.size, cell: f => f.size ? html`<span title=${f.fit === "fits" ? "fits" : f.fit ? "tight fit" : null}
          class=${f.fit === "tight" ? "warn-t" : ""}>${GB(f.size)}</span>` : "–" },
        { id: "downloads", label: "Downloads", num: true, get: f => f.downloads, cell: f => fmtN(f.downloads) },
        { id: "released", label: "Released", num: true, get: f => f.released || f.updated, cell: f => f.released || f.updated || "–" }]}
      filters=${[{ id: "kind", label: "Why", get: f => f.kind, options: Object.entries(KIND).map(([k, v]) => [k, v[0]]) },
        { id: "purpose", label: "For", get: f => f.purpose, name: p => PURPOSE[p] || p }, { id: "publisher", label: "Publisher", few: 0,
        get: f => f.repo ? f.repo.split("/")[0] : null }]}
      under=${f => html`<div class="runmore flat">${said(f)}
        <div class="chips">${chipsOf(f).map(r => files(r, f.kind === "look" ? "Files" : null))}</div></div>`}
      acts=${f => [f.repo && { label: "Model page", icon: "external-link", href: HF + f.repo },
        can && { label: "Hide", icon: "eye-off", title: "Not for me: take it off the list", disabled: ui.busy.has("hide:" + f.key), run: () => hide(f.key, true)
        }]} />
      ${N.findings.some(f => f.kind === "look")
        && html`<p class="pnote">"Worth a look" are recent, popular models for what this server already does. Whether one is better is a judgement: try it beside the one you have before replacing anything. Hikma cannot tell whether ComfyUI can run a model.</p>`}`}

    ${N.checked && html`<div class="newer-foot">
      ${left.length > 0 && html`<p><span>Left out:</span> ${left.map(([k, n], i) => html`${i ? ", " : ""}<span>${`${n} ${WHY[k] || k}`}</span>`)}</p>`}
      ${N.hidden.length > 0 && html`<p><span>${`${N.hidden.length} hidden by you`}</span> <button class="btn sm ghost"
        onClick=${() => setShowHidden(!showHidden)}>${showHidden ? "Close" : "Show"}</button></p>
        ${showHidden && html`<div class="chips">
          ${N.hidden.map(h => html`<button class="chip link" key=${h.key} disabled=${!can} title="Put it back on the list" onClick=${() => hide(h.key, false)}>
          <${I} n="eye" /><span translate="no">${h.name}</span></button>`)}</div>`}`}
      <p><span>${`Hikma knows where ${N.files.known} of ${N.files.total} model files came from.`}</span>
        ${N.files.known < N.files.total && html` <button class="btn sm ghost" onClick=${() => setShowUnknown(!showUnknown)}>
          ${showUnknown ? "Close" : "Show the rest"}</button>
          ${can && html`<button class="btn sm ghost" disabled=${busy} onClick=${() => check(true)}><${I} n="search" />Search by file name</button>`}`}</p>
      ${showUnknown && html`<${DataList} id="unknown" label="Files of unknown source" cls="flush" items=${N.files.unknown} sort="name" rowKey=${f => f.path}
        rowName=${f => f.label} cols=${[
        { id: "name", label: "File", main: true, get: f => f.label, cell: f => html`<${Name} b=${f.label} mono data />` },
        { id: "size", label: "Size", num: true, get: f => f.size, cell: f => GB(f.size) },
        ...(admin ? [{ id: "source", label: "Source", cell: f => html`<input class="inp mono note" translate="no" placeholder="owner/name on Hugging Face"
          aria-label=${"Source of " + f.label} onChange=${e => e.currentTarget.value.trim() && setOrigin(f, e.currentTarget.value.trim())} />` }] : [])]} />`}
      ${admin && html`<label class="field wide"><span>Also look for versions whose name has one of these words</span>
        <input class="inp" translate="no" dir="ltr" value=${N.words.join(", ")} placeholder="for example: instruct, vision"
          onChange=${e => saveWords(e.currentTarget.value)} /></label>`}
    </div>`}
  <//>`;
}
