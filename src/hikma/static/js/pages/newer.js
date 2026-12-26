/* Hikma dashboard · pages/newer.js: newer models than the ones installed (Models page) */
import { html, useState, useEffect, useRef } from "../preact.js";
import { Panel, useJSON } from "../components.js";
import { GB, I, ago, fmtN } from "../lib.js";

const PURPOSE = {
  "text-generation": "Chat", "image-text-to-text": "Chat with pictures", "any-to-any": "Chat with pictures and sound", "text-to-image": "Pictures from text",
  "image-to-image": "Picture editing", "text-to-video": "Video from text", "image-to-video": "Video from a picture", "image-to-3d": "3D from a picture",
  "text-to-3d": "3D from text", "automatic-speech-recognition": "Speech to text", "text-to-speech": "Text to speech", "text-to-audio": "Sound",
  translation: "Translation", "mask-generation": "Cut-outs", "depth-estimation": "Depth", "image-segmentation": "Cut-outs", "feature-extraction": "Search",
};
const WHY = { hidden: "hidden by you", build: "builds of models you have", older: "not newer than what you have", smaller: "smaller than what you have", "too big": "too big for this machine" };
const VERDICT = { better: ["ok", "Its page says it is better"], different: ["acc", "For another purpose"], "not better": ["warn", "Not better by its own page"], unclear: ["", "Its page does not say"] };
const HF = "https://huggingface.co/";
const bare = (repo) => repo.split("/").pop();

export function NewerPanel({ S, ui, onFiles }) {
  const [N, reload] = useJSON("model-updates", [], 30000);
  const [cards, setCards] = useState(false), [showHidden, setShowHidden] = useState(false), [showUnknown, setShowUnknown] = useState(false);
  const task = (S.tasks || []).find(t => t.kind === "models" && t.status === "running");
  const was = useRef(!!task);
  useEffect(() => { if (was.current && !task) reload(); was.current = !!task; }, [!!task]);
  if (!N) return null;
  const can = S.me?.role !== "viewer", admin = S.me?.role === "admin", busy = !!task || N.running || ui.busy.has("newer");
  const of = (k) => N.findings.filter(f => f.kind === k);
  const check = (names) => ui.act("newer", "model-updates-check", { cards, names }, names ? { title: "Search by file name?",
    text: `Hikma has no record of where ${N.files.total - N.files.known} model files came from. To find out, it searches Hugging Face for their names, so those file names are sent there as search words.`, yes: "Search" } : undefined).then(reload);
  const hide = (key, on) => ui.act("hide:" + key, "model-updates-hide", { key, on }).then(reload);
  const saveWords = (v) => { if (v.trim() !== N.words.join(", ")) ui.act("newer-set", "model-updates-set", { words: v }).then(reload); };
  const setOrigin = (f, repo) => ui.act("origin:" + f.path, "model-origin", { path: f.path, repo }).then(reload);

  const files = (repo, label) => html`<button class="chip link" key=${repo} title="Show this repository's files below" onClick=${() => onFiles(repo)}><${I} n="download" />${label ? html`<span>${label}</span>` : html`<span translate="no">${repo}</span>`}</button>`;
  const ends = (f, repo) => html`<div class="end">
    ${repo && html`<a class="btn sm icon ghost" href=${HF + repo} target="_blank" rel="noopener noreferrer" title="Model page" aria-label=${"Model page of " + repo}><${I} n="external-link" /></a>`}
    ${can && html`<button class="btn sm icon ghost" disabled=${ui.busy.has("hide:" + f.key)} title="Not for me: take it off the list" aria-label=${"Hide " + (repo || f.have)} onClick=${() => hide(f.key, true)}><${I} n="eye-off" /></button>`}</div>`;
  const fresh = (f) => N.new.includes(f.key) && html`<span class="tag ok">new</span>`;
  const facts = (f) => html`<span>Released:</span> <span class="num">${f.released}</span> · <span class="num">${fmtN(f.downloads)}</span> <span>downloads</span>${f.license && html` · <span translate="no">${f.license}</span>`}`;
  const said = (f) => f.card && html`<small class="wrap say"><span class=${"tag " + VERDICT[f.card.verdict][0]}>${VERDICT[f.card.verdict][1]}</span> <span translate="no" dir="auto">${f.card.summary}</span></small>`;

  const changed = of("changed"), newer = of("newer"), variant = of("variant"), look = of("look");
  const purposes = [...new Set(look.map(f => f.purpose))];
  const left = Object.entries(N.left_out).filter(([k]) => k !== "hidden");
  return html`<${Panel} id="m-newer" span=${12} title="Newer models" icon="sparkles"
      acts=${html`${N.checked && html`<span class="muted sm"><span>Checked</span> ${ago(N.checked)}</span>`}
        ${can && html`<label class="chk" title="The loaded chat model reads each new model's page and says what it claims. This uses the GPU for a few minutes."><input type="checkbox" checked=${cards} onChange=${e => setCards(e.currentTarget.checked)} />Read their pages</label>
          <button class="btn sm" disabled=${busy} onClick=${() => check(false)}><${I} n="refresh-cw" />${busy ? "Checking…" : "Check now"}</button>`}`}>
    <p class="pnote">What has appeared on Hugging Face since you got your models. Hikma only lists; every download is your own click.</p>
    ${task && html`<div class="padded"><div class="task running"><div class="t1"><b>${task.detail || "Checking…"}</b><span class="grow"></span>${task.progress != null && html`<span class="num">${Math.round(task.progress)}%</span>`}</div>
      ${task.progress != null && html`<div class="track"><i style=${{ width: task.progress + "%" }}></i></div>`}</div></div>`}
    ${!N.checked && !task && html`<div class="quiet mx">No check has run yet. A check asks Hugging Face about each model you have. It takes a minute or two.</div>`}
    ${N.checked && !N.findings.length && !task && html`<div class="quiet mx">Nothing newer was found.</div>`}
    ${N.notes.map(n => html`<p class="pnote warn-t" key=${n}>${n}</p>`)}

    ${changed.length > 0 && html`<div class="side-sub pad">Replaced since you downloaded them</div><div class="rows newer">${changed.map(f => html`<div key=${f.key}>
      <div class="nm"><b><span translate="no">${f.names.join(", ")}</span>${fresh(f)}</b>
        <small class="wrap"><span>The file in its repository was replaced. Your copy is the older one.</span> <span>Repository updated:</span> <span class="num">${f.updated}</span></small>
        <div class="chips">${files(f.repo)}</div></div>${ends(f, f.repo)}</div>`)}</div>`}

    ${newer.length > 0 && html`<div class="side-sub pad">Newer versions from the same publisher</div><div class="rows newer">${newer.map(f => html`<div key=${f.key}>
      <div class="nm"><b><span translate="no">${f.repo}</span>${fresh(f)}${f.gated && html`<span class="tag warn" title="Needs a Hugging Face login and accepted terms">gated</span>`}</b>
        <small class="wrap"><span>You have:</span> <span translate="no">${bare(f.have)}</span> · ${facts(f)}</small>${said(f)}
        <div class="chips">${f.chat ? [...(f.builds || []), ...(f.wanted || [])].map(b => files(b.repo)) : files(f.repo)}</div></div>${ends(f, f.repo)}</div>`)}</div>`}

    ${variant.length > 0 && html`<div class="side-sub pad">Versions with your words</div><div class="rows newer">${variant.map(f => html`<div key=${f.key}>
      <div class="nm"><b><span translate="no">${bare(f.have)}</span>${fresh(f)}</b>
        <small class="wrap">You have this model without such a version.</small>
        <div class="chips">${f.repos.map(r => files(r.repo))}</div></div>${ends(f, null)}</div>`)}</div>`}

    ${look.length > 0 && html`<div class="side-sub pad">Worth a look</div>
      <p class="pnote">Recent, popular models for what this server already does. Whether one is better is a judgement: try it beside the one you have before replacing anything. Hikma cannot tell whether ComfyUI can run a model.</p>
      ${purposes.map(p => html`<div class="rows newer" key=${p}><div class="grp"><b>${PURPOSE[p] || p}</b></div>${look.filter(f => f.purpose === p).map(f => html`<div key=${f.key}>
        <div class="nm"><b><span translate="no">${f.repo}</span>${fresh(f)}${f.gated && html`<span class="tag warn" title="Needs a Hugging Face login and accepted terms">gated</span>`}</b>
          <small class="wrap">${f.fit && html`<span class=${"fit " + f.fit}>${f.fit === "fits" ? "fits" : "tight fit"}</span> <span class="num">${GB(f.size)}</span> · `}${facts(f)}${f.based_on && html` · <span>Built on:</span> <span translate="no">${bare(f.based_on)}</span>`}</small>${said(f)}
          <div class="chips">${files(f.repo, "Files")}</div></div>${ends(f, f.repo)}</div>`)}</div>`)}`}

    ${N.checked && html`<div class="newer-foot">
      ${left.length > 0 && html`<p><span>Left out:</span> ${left.map(([k, n], i) => html`${i ? ", " : ""}<span>${`${n} ${WHY[k] || k}`}</span>`)}</p>`}
      ${N.hidden.length > 0 && html`<p><span>${`${N.hidden.length} hidden by you`}</span> <button class="btn sm ghost" onClick=${() => setShowHidden(!showHidden)}>${showHidden ? "Close" : "Show"}</button></p>
        ${showHidden && html`<div class="chips">${N.hidden.map(h => html`<button class="chip link" key=${h.key} disabled=${!can} title="Put it back on the list" onClick=${() => hide(h.key, false)}><${I} n="eye" /><span translate="no">${h.name}</span></button>`)}</div>`}`}
      <p><span>${`Hikma knows where ${N.files.known} of ${N.files.total} model files came from.`}</span>
        ${N.files.known < N.files.total && html` <button class="btn sm ghost" onClick=${() => setShowUnknown(!showUnknown)}>${showUnknown ? "Close" : "Show the rest"}</button>
          ${can && html`<button class="btn sm ghost" disabled=${busy} onClick=${() => check(true)}><${I} n="search" />Search by file name</button>`}`}</p>
      ${showUnknown && html`<div class="lib">${N.files.unknown.map(f => html`<div class="librow" key=${f.path}>
        <div class="nm"><b class="mono" translate="no">${f.label}</b><small>${GB(f.size)}</small></div>
        ${admin && html`<input class="inp mono" translate="no" placeholder="owner/name on Hugging Face" aria-label=${"Source of " + f.label} onChange=${e => e.currentTarget.value.trim() && setOrigin(f, e.currentTarget.value.trim())} />`}</div>`)}</div>`}
      ${admin && html`<label class="field wide"><span>Also look for versions whose name has one of these words</span>
        <input class="inp" translate="no" dir="ltr" value=${N.words.join(", ")} placeholder="for example: instruct, vision" onChange=${e => saveWords(e.currentTarget.value)} /></label>`}
    </div>`}
  <//>`;
}
