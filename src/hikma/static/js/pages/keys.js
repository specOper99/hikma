/* Hikma dashboard · pages/keys.js: keys for the chat API, one for each person or app, and what each used */
import { html, useState } from "../preact.js";
import { Panel, Toggle, useJSON } from "../components.js";
import { DataList, Name, When } from "../list.js";
import { I, api, loc } from "../lib.js";

/* a daily limit: a few usual sizes, or one's own */
const LIMITS = [0, 100000, 500000, 1000000, 5000000];
function LimitPick({ value, onChange, label }) {
  const [own, setOwn] = useState(value !== "" && !LIMITS.includes(+value));
  return html`<span class="ownrow"><select class="sel" aria-label=${label} value=${own ? "own" : String(+value || 0)} onChange=${e => {
    const x = e.currentTarget.value; setOwn(x === "own"); if (x !== "own") onChange(+x ? x : "");
  }}>
      ${LIMITS.map(n => html`<option value=${String(n)} key=${n}>${n ? `${tok(n)} tokens a day` : "No limit"}</option>`)}
        <option value="own">Other…</option></select>
    ${own && html`<input class="inp num-in" type="number" min="0" step="1000" placeholder="tokens a day" aria-label=${label} value=${value}
      onInput=${e => onChange(e.currentTarget.value)} />`}</span>`;
}

const tok = (n) => n >= 1e6 ? +(n / 1e6).toFixed(2) + "M" : n >= 1e4 ? +(n / 1e3).toFixed(1) + "k" : Math.round(n).toLocaleString(loc());

export function ChatKeysPanel({ S, ui }) {
  const isAdmin = S.me?.role === "admin";
  const [A, reload] = useJSON(isAdmin ? "chat-keys" : null, [isAdmin], 30000);
  const [name, setName] = useState(""), [daily, setDaily] = useState(""), [made, setMade] = useState(null), [edit, setEdit] = useState(null);
  if (!isAdmin || !A || !A.keys) return null;
  const address = A.address.tailscale || A.address.local;
  const create = async () => {
    const d = await api("chat-key-create", { name: name.trim(), daily: daily === "" ? 0 : +daily });
    if (!d.ok) return ui.toast(d.error, true);
    if (d.key) setMade({ name: name.trim(), key: d.key }); else ui.toast(d.message);
    setName(""); setDaily(""); reload();
  };
  const set = (k, body) => ui.act("ckey:" + k.id, "chat-key-set", { id: k.id, ...body }).then(reload);
  const remove = (k) => ui.act("ckey:" + k.id, "chat-key-remove", { id: k.id }, { title: `Remove the key "${k.name}"?`,
    text: "Whatever uses it stops working at once. Its count of use goes with it. To stop it for a while, switch it off instead.", yes: "Remove",
      danger: true }).then(reload);
  const open = (S.shares || []).find(s => s.name === "chat" && s.on);
  return html`<${Panel} id="s-chatkeys" span=${6} title="Chat API keys" icon="key-round">
    <p class="pnote">One key for each person or app that uses the chat model from outside this dashboard. Each has its own count, can have a daily limit, and can be switched off without touching the others.</p>
    <div class="padded keyaddr"><small class="muted">Address for apps (the "base URL")</small>
      <div class="copyline"><code translate="no">${address}</code><button class="btn sm" onClick=${() => {
        navigator.clipboard?.writeText(address); ui.toast("Address copied");
      }}><${I} n="copy" />Copy</button></div>
      ${A.address.tailscale && html`<small class="muted">On this machine itself: <code translate="no">${A.address.local}</code></small>`}</div>
    <${DataList} id="keys" label="Chat API keys" items=${A.keys} sort="name" rowKey=${k => k.id} rowName=${k => k.name} rowCls=${k => k.on ? "" : "off"}
      empty="No keys yet. Make one for each phone app, editor or person, so you can see who uses what and stop one without the others." cols=${[
        { id: "name", label: "Name", main: true, get: k => k.name, cell: k => html`<${Name} b=${k.name} data />` },
        { id: "used", label: "Last used", num: true, get: k => k.last_used, cell: k => k.last_used
          ? html`<${When} t=${k.last_used} />` : html`<span class="muted">never</span>` },
        { id: "requests", label: "Requests today", num: true, hide: true, get: k => k.today.requests, cell: k => k.today.requests.toLocaleString(loc()) },
        { id: "tokens", label: "Tokens today", num: true, get: k => k.today.tokens, cell: k => tok(k.today.tokens) },
        { id: "limit", label: "Daily limit", num: true, get: k => k.daily || null, cell: k => k.daily ? tok(k.daily)
          : html`<span class="muted">no limit</span>` },
        { id: "on", label: "On", get: k => k.on ? 1 : 0, text: () => "", cell: k => html`<${Toggle} checked=${k.on} disabled=${ui.busy.has("ckey:" + k.id)}
          onChange=${on => set(k, { on })} label=${(k.on ? "Switch off " : "Switch on ") + k.name} />` }]}
      filters=${[{ id: "on", label: "On", get: k => k.on ? "on" : "off", options: [["on", "On"], ["off", "Off"]] }]}
      under=${k => edit?.id === k.id && html`<form class="keylimit" onSubmit=${e => {
        e.preventDefault(); set(k, { daily: edit.value === "" ? 0 : +edit.value }); setEdit(null);
      }}>
          <${LimitPick} value=${edit.value} onChange=${x => setEdit({ id: k.id, value: x })} label=${"Tokens a day for " + k.name} />
            <button class="btn sm">Save</button><button type="button" class="btn sm ghost" onClick=${() => setEdit(null)}>Cancel</button></form>`}
      acts=${k => [{ label: "Limit", icon: "gauge", title: "Change the daily limit", open: edit?.id === k.id,
        run: () => setEdit(edit?.id === k.id ? null : { id: k.id, value: k.daily || "" }) },
        { label: "Remove", icon: "trash-2", danger: true, disabled: ui.busy.has("ckey:" + k.id), run: () => remove(k) }]} />
    ${made ? html`<div class="padded"><div class="tokenbox"><b>${`Copy the key for "${made.name}" now: it won't be shown again.`}</b>
        <div class="copyline"><code translate="no">${made.key}</code><button class="btn sm" onClick=${() => {
          navigator.clipboard?.writeText(made.key); ui.toast("Key copied");
        }}><${I} n="copy" />Copy</button></div>
        <small class="muted">In the app, enter it as the API key, with the address above as the base URL.</small>
        <button class="btn sm ghost" onClick=${() => setMade(null)}>Done</button></div></div>`
      : html`<form class="padded tokenform" onSubmit=${e => { e.preventDefault(); create(); }}>
        <label class="field"><span>Name</span><input class="inp" value=${name} onInput=${e => setName(e.currentTarget.value)} placeholder="e.g. phone app"
          maxlength="60" /></label>
        <div class="field"><span>Daily limit</span><${LimitPick} value=${daily} onChange=${setDaily} label="Daily limit" /></div>
        <button class="btn" disabled=${!name.trim()}><${I} n="plus" />Make key</button></form>`}
    <div class="padded"><small class="muted">${open
      ? html`<span>${`The chat server's own address is also shared on Tailscale and asks for no key (Sharing: ${open.label}). Switch that off if every device should need a key.`}</span> `
      : null}<span>Programs on this machine itself still reach the chat server directly, without a key.</span> <span>A key works only for a model that is loaded: it cannot load or change one.</span></small></div>
  <//>`;
}

/* on the Stats page: what each key used in the chosen days (admins only; others see nothing) */
export function KeyUsagePanel({ days }) {
  const [A] = useJSON("chat-keys?days=" + days, [days], 60000);
  if (!A || !A.keys || !A.keys.length) return null;
  return html`<${Panel} id="st-keys" span=${6} title="Chat API keys" icon="key-round">
    <${DataList} id="keyuse" label="Chat API keys" items=${A.keys} sort="-out" rowKey=${k => k.id} rowName=${k => k.name} cols=${[
      { id: "name", label: "Key", main: true, get: k => k.name, cell: k => html`<${Name} b=${k.name} data small=${k.on ? null : "switched off"} />` },
      { id: "requests", label: "Requests", num: true, get: k => k.used.requests, cell: k => k.used.requests.toLocaleString(loc()) },
      { id: "out", label: "Written", num: true, get: k => k.used.out, cell: k => tok(k.used.out) },
      { id: "in", label: "Read", num: true, get: k => k.used.in, cell: k => tok(k.used.in) }]} /><//>`;
}
