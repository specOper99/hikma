/* Hikma dashboard · pages/translate.js: read the chosen language phrase by phrase and correct it */
import { html, useState } from "../preact.js";
import { Modal, Seg } from "../components.js";
import { I } from "../lib.js";
import { LANGS, corrections, lang, phrases, setCorrection, unseen } from "../i18n.js";

const ISSUE = "https://github.com/specOper99/hikma/issues/new?title=" + encodeURIComponent("Translation corrections");

export function TranslateReview({ ui, onClose }) {
  const code = lang(), base = phrases();
  const [mine, setMine] = useState(corrections), [q, setQ] = useState(""), [show, setShow] = useState("all"), [limit, setLimit] = useState(60),
    [bad, setBad] = useState({});
  const n = Object.keys(mine).length;
  const keys = show === "mine" ? Object.keys(mine) : show === "missing" ? unseen().filter(k => /[A-Za-z]{2}/.test(k) && k.length < 200 && !(k in base))
    : Object.keys(base);
  const want = q.trim().toLowerCase();
  const rows = keys.filter(k => !want || k.toLowerCase().includes(want) || String(mine[k] ?? base[k] ?? "").toLowerCase().includes(want));
  const save = (k, v) => {
    const err = setCorrection(k, v);
    setBad(b => ({ ...b, [k]: err }));
    if (!err) setMine(corrections());
  };
  const file = () => JSON.stringify({ language: code, corrections: mine }, null, 1);
  const download = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([file()], { type: "application/json" }));
    a.download = `hikma-${code}-corrections.json`; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  return html`<${Modal} cls="logs trdlg" onClose=${onClose} label="Review this translation">
    <div class="dh"><b>Review this translation</b><span class="tag" translate="no">${LANGS[code]?.name || code}</span><span class="grow"></span>
      <button class="btn icon ghost" aria-label="Close" onClick=${onClose}><${I} n="x" /></button></div>
    ${code === "en" ? html`<p class="pnote trnote">English is the language Hikma is written in. Choose another language under Customize to review it.</p>` : html`
    <p class="pnote trnote">Each row is an English phrase and its translation. Correct what reads wrong: your wording is used in this browser at once. Keep the parts in curly brackets as they are, because a number or a name goes there.</p>
    <div class="trbar"><div class="inp-i"><${I} n="search" /><input class="inp" value=${q} onInput=${e => {
      setQ(e.currentTarget.value); setLimit(60);
    }} placeholder="Search in English or in the translation" aria-label="Search phrases" /></div>
      <${Seg} label="Which phrases" value=${show} onChange=${v => {
        setShow(v); setLimit(60);
      }} options=${[["all", "All"], ["missing", "Not translated"], ["mine", `My corrections (${n})`]]} /></div>
    <div class="trlist">
      ${rows.slice(0, limit).map(k => html`<div class=${"trrow" + (k in mine ? " mine" : "")} key=${show + k}>
        <div class="en" translate="no" dir="ltr">${k}</div>
        <div><input class="inp" dir="auto" translate="no" value=${mine[k] ?? base[k] ?? ""} aria-label="Translation"
          onChange=${e => save(k, e.currentTarget.value)} />
          ${bad[k] && html`<small class="bad-t">${bad[k]}</small>`}
          ${k in mine && k in base && html`<button class="btn sm ghost" onClick=${() => save(k, null)}>
            <${I} n="rotate-cw" />Back to the shipped wording</button>`}</div></div>`)}
      ${!rows.length && html`<div class="quiet">
        ${show === "missing" ? "Nothing the pages showed so far lacks a translation. Open the pages you want to check, then come back."
        : "Nothing matches."}</div>`}
      ${rows.length > limit && html`<div class="padded"><button class="btn sm ghost" onClick=${() => setLimit(limit + 120)}>
        ${`Show more (${rows.length - limit} left)`}</button></div>`}
    </div>
    <div class="trfoot"><span class="muted sm">To share your corrections with everyone, save them to a file and attach it to a new issue.</span>
      <span class="grow"></span>
      <button class="btn sm ghost" disabled=${!n} onClick=${() => {
        for (const k of Object.keys(mine)) setCorrection(k, null); setMine({});
      }}>Discard mine</button>
      <button class="btn sm" disabled=${!n} onClick=${() => { navigator.clipboard?.writeText(file()); ui.toast("Copied"); }}><${I} n="copy" />Copy</button>
      <button class="btn sm primary trsave" disabled=${!n} onClick=${download}><${I} n="download" />Save to a file</button>
      <a class="btn sm ghost" href=${ISSUE} target="_blank" rel="noopener"><${I} n="external-link" />New issue</a></div>`}
  <//>`;
}
