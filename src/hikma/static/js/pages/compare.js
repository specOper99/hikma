/* Hikma dashboard · pages/compare.js: two pictures or two videos, one over the other with a slider, or side by side */
import { html, useState, useEffect, useRef } from "../preact.js";
import { Modal, Seg } from "../components.js";
import { GB, I } from "../lib.js";

const src = (it) => "/api/output?f=" + encodeURIComponent(it.rel);
const facts = (it) => [it.w ? `${it.w}×${it.h}` : null, it.fps ? `${Math.round(it.fps)} fps` : null, GB(it.size)].filter(Boolean).join(" · ");

export function Compare({ items, onClose }) {
  const [pair, setPair] = useState(items), [mode, setMode] = useState("wipe"), [at, setAt] = useState(50), [playing, setPlaying] = useState(true);
  const [a, b] = pair, video = a.type === "video";
  const va = useRef(), vb = useRef();
  /* two videos, one clock: the first leads, the second is pulled back to it when it drifts */
  useEffect(() => {
    if (!video) return;
    const A = va.current, B = vb.current;
    const sync = () => { if (Math.abs(A.currentTime - B.currentTime) > 0.12) B.currentTime = A.currentTime; };
    const play = () => { B.play().catch(() => {}); setPlaying(true); }, pause = () => { B.pause(); sync(); setPlaying(false); };
    A.addEventListener("timeupdate", sync); A.addEventListener("seeked", sync); A.addEventListener("play", play); A.addEventListener("pause", pause);
    return () => {
      A.removeEventListener("timeupdate", sync); A.removeEventListener("seeked", sync);
      A.removeEventListener("play", play); A.removeEventListener("pause", pause);
    };
  }, [video, a.rel, b.rel, mode]);
  const toggle = () => { const A = va.current; A.paused ? A.play().catch(() => {}) : A.pause(); };
  const one = (it, ref, lead) => video ? html`<video ref=${ref} src=${src(it)} autoplay loop muted=${!lead} playsinline></video>` : html`<img src=${src(it)}
    alt=${it.rel} />`;
  return html`<${Modal} cls="media viewer compare" onClose=${onClose} label="Compare">
    <div class="cmp-bar"><${Seg} label="How to compare" value=${mode} onChange=${setMode} options=${[["wipe", "Slider"], ["side", "Side by side"]]} />
      ${video && html`<button class="btn sm" onClick=${toggle}><${I} n=${playing ? "square" : "play"} />${playing ? "Pause" : "Play"}</button>`}
      <button class="btn sm ghost" onClick=${() => setPair([b, a])}><${I} n="repeat" />Swap sides</button><span class="grow"></span>
      <button class="btn icon ghost" aria-label="Close" onClick=${onClose}><${I} n="x" /></button></div>
    ${mode === "wipe" ? html`<div class="cmp-stage" dir="ltr">
        <div class="cmp-layer">${one(a, va, true)}</div>
        <div class="cmp-layer" style=${{ clipPath: `inset(0 0 0 ${at}%)` }}>${one(b, vb, false)}</div>
        <i class="cmp-line" style=${{ insetInlineStart: at + "%" }}></i>
        <input class="cmp-range" type="range" min="0" max="100" step="0.5" value=${at} aria-label="Where the two meet"
          onInput=${e => setAt(+e.currentTarget.value)} />
        <span class="cmp-name l" translate="no">${a.rel.split("/").pop()}<small>${facts(a)}</small></span>
          <span class="cmp-name r" translate="no">${b.rel.split("/").pop()}<small>${facts(b)}</small></span></div>`
      : html`<div class="cmp-side" dir="ltr">${[[a, va, true], [b, vb, false]].map(([it, ref, lead]) => html`<figure key=${it.rel}>${one(it, ref, lead)}
          <figcaption translate="no">${it.rel.split("/").pop()}<small>${facts(it)}</small></figcaption></figure>`)}</div>`}
  <//>`;
}
