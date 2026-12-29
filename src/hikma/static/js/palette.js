/* Hikma dashboard · palette.js */
import { LANGS, lang, tr } from "./i18n.js";
import { html, useState, useEffect, useMemo } from "./preact.js";
import { Modal, Toggle } from "./components.js";
import { DEFAULTS, I, METRICS, PANELS, theme } from "./lib.js";

/* ---------------- command palette ---------------- */
export function Palette({ actions, prefs, ui, onClose }) {
  const [q, setQ] = useState(""), [sel, setSel] = useState(0);
  const list = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    const hay = (a) => [a.title, a.group, a.hint || ""].flatMap(x => [x, tr(x)]).join(" ").toLowerCase();  // English and the shown language
    return actions.filter(a => words.every(w => hay(a).includes(w)));
  }, [q, actions]);
  useEffect(() => setSel(0), [q]);
  const run = (a) => { if (!a || a.disabled) return; onClose(); setTimeout(a.run, 0); };
  const key = (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setSel(s => Math.min(list.length - 1, s + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setSel(s => Math.max(0, s - 1)); }
    else if (e.key === "Enter") { e.preventDefault(); run(list[sel]); }
    else if (e.key === "p" && (e.ctrlKey || e.metaKey) && list[sel]) { e.preventDefault(); ui.togglePin(list[sel].id); }
  };
  useEffect(() => { document.getElementById("pal-" + sel)?.scrollIntoView({ block: "nearest" }); }, [sel]);
  let last = null;
  return html`<${Modal} cls="palette" onClose=${onClose} label="Command palette">
    <div class="search"><${I} n="search" /><input autofocus placeholder="Type a command: video, load qwen, restart comfy…" value=${q}
      onInput=${(e) => setQ(e.currentTarget.value)} onKeyDown=${key}
      role="combobox" aria-expanded="true" aria-controls="pal-list" aria-activedescendant=${"pal-" + sel} aria-label="Search actions" /><kbd>esc</kbd></div>
    <ul id="pal-list" role="listbox">
      ${list.length === 0 && html`<li class="grp">No matching actions</li>`}
      ${list.map((a, i) => {
        const g = a.group !== last ? html`<li class="grp" role="presentation">${a.group}</li>` : null;
        last = a.group;
        const pinned = prefs.pins.includes(a.id);
        return html`${g}<li class="it" id=${"pal-" + i} role="option" aria-selected=${String(i === sel)} aria-disabled=${String(!!a.disabled)}
            onMouseMove=${() => setSel(i)} onClick=${() => run(a)}>
          <${I} n=${a.icon} /><span class="t">${a.title}${a.hint && html`<small translate=${a.data ? "no" : null}>${a.hint}</small>`}</span>
          ${a.on && html`<span class="led acc" title="current"></span>`}
          <button class="btn sm icon ghost pinbtn ${pinned ? "on" : ""}" title=${pinned ? "Unpin from the top bar" : "Pin to the top bar"}
            aria-label=${(pinned ? "Unpin " : "Pin ") + a.title}
            onClick=${(e) => { e.stopPropagation(); ui.togglePin(a.id); }}><${I} n=${pinned ? "pin-off" : "pin"} /></button></li>`;
      })}
    </ul>
    <div class="foot"><span><kbd>↑</kbd> <kbd>↓</kbd> move</span><span><kbd>enter</kbd> run</span><span><kbd>ctrl</kbd> <kbd>p</kbd> pin</span>
      <span>open with <kbd>/</kbd> or <kbd>ctrl</kbd> <kbd>k</kbd></span></div>
  <//>`;
}

/* ---------------- the theme ---------------- */
/* one choice of a few: a name, and a button for each value */
function Pick({ label, hint, value, options, onPick }) {
  return html`<div class=${"setting" + (options.length > 3 ? " wide" : "")}><span>${label}${hint && html`<small>${hint}</small>`}</span>
    <div class="seg" role="group" aria-label=${label}>
    ${options.map(([v, t]) => html`<button aria-pressed=${String(value === v)} onClick=${() => onPick(v)}>${t}</button>`)}</div></div>`;
}
/* the looks as small pictures of themselves: the pieces wear the look's own colours, by the same rules as the page */
const Looks = ({ label, scheme, value, onPick }) => html`<div class="setting"><span>${label}</span></div>
  <div class="looks" role="group" aria-label=${label}>
    ${Object.entries(theme.LOOKS).map(([id, name]) => html`<button class="look" key=${id} aria-pressed=${String(value === id)} onClick=${() => onPick(id)}>
    <div class="sw" aria-hidden="true" data-look=${id} data-scheme=${scheme}><div><b>42</b><i></i><i></i><u></u></div></div><b>${name}</b></button>`)}</div>`;

function Theme({ prefs, ui }) {
  const set = ui.setPref, [, tick] = useState(0);
  // what the accent came to is known once it is on the page
  useEffect(() => { const f = () => tick(x => x + 1); addEventListener("hikma-theme", f); return () => removeEventListener("hikma-theme", f); }, []);
  const now = theme.resolve(prefs), accent = theme.accent(), auto = prefs.scheme === "auto", own = prefs.accent && !theme.ACCENTS.includes(prefs.accent);
  return html`
    <h3>Theme</h3>
    <${Pick} label="Appearance" value=${prefs.scheme} onPick=${(scheme) => set({ scheme })}
      options=${[["auto", "Auto"], ["light", "Light"], ["dark", "Dark"]]} />
    ${(auto || !now.dark) && html`<${Looks} label=${auto ? "Look by day" : "Look"} scheme="light" value=${prefs.look}
      onPick=${(look) => set({ look, night: prefs.night || prefs.look })} />`}
    ${(auto || now.dark) && html`<${Looks} label=${auto ? "Look by night" : "Look"} scheme="dark" value=${prefs.night || prefs.look}
      onPick=${(night) => set({ night })} />`}
    <div class="setting"><span>Accent colour<small>
      ${accent.adjusted ? now.dark ? "Made a little lighter, so that text in it can be read." : "Made a little darker, so that text in it can be read."
      : "For what is chosen, and for the main button."}</small></span></div>
    <div class="swatches" role="group" aria-label="Accent colour">
      <button class="swatch auto" aria-pressed=${String(!prefs.accent)} title="The look's own accent" aria-label="Default accent"
        onClick=${() => set({ accent: null })}></button>
      ${theme.ACCENTS.map(c => html`<button class="swatch" key=${c} style=${{ background: c }} aria-pressed=${String(prefs.accent === c)}
        aria-label=${"Accent " + c} onClick=${() => set({ accent: c })}></button>`)}
      <label class=${"swatch any" + (own ? " on" : "")} title="A colour of your own" style=${own ? { background: prefs.accent } : null}>
        <input type="color" aria-label="A colour of your own" value=${prefs.accent || accent.shown}
        onInput=${(e) => set({ accent: e.currentTarget.value.toLowerCase() })} />${!own && html`<${I} n="plus" />`}</label>
    </div>
    <${Pick} label="Contrast" hint="High: stronger text and clearer edges, in every look." value=${prefs.contrast} onPick=${(contrast) => set({ contrast })}
      options=${[["auto", "Auto"], ["normal", "Normal"], ["high", "High"]]} />
    <${Pick} label="Text size" value=${prefs.size} onPick=${(size) => set({ size })} options=${theme.SIZES.map(n => [n, n + "%"])} />
    <${Pick} label="Spacing" value=${prefs.density} onPick=${(density) => set({ density })}
      options=${[["comfortable", "Comfortable"], ["compact", "Compact"]]} />
    <${Pick} label="Corners" value=${prefs.corners} onPick=${(corners) => set({ corners })}
      options=${[["look", "As the look"], ["sharp", "Sharp"], ["soft", "Soft"], ["round", "Round"]]} />
    <${Pick} label="Motion" value=${prefs.motion} onPick=${(motion) => set({ motion })} options=${[["auto", "Auto"], ["reduced", "Reduced"]]} />
    <div class="setting"><span>Colours for kinds<small>A colour each for pictures, video, sound, 3D and text. Off: only their icons.</small></span>
      <${Toggle} checked=${prefs.kinds} label="Colours for kinds" onChange=${(kinds) => set({ kinds })} /></div>
    <${Pick} label="Pages" hint="Simple: Overview, Chat, Create, Gallery and Tools." value=${prefs.view} onPick=${(view) => set({ view })}
      options=${[["full", "All"], ["simple", "Simple"]]} />
    <div class="setting"><span>Single-key shortcuts<small>Press ? for the list. Ctrl K works also without them.</small></span>
      <${Toggle} checked=${prefs.keys} label="Single-key shortcuts" onChange=${(keys) => set({ keys })} /></div>
    <div class="setting"><span>Only on this device<small>
      ${prefs.ownTheme ? "This device keeps a theme of its own." : "Your theme is saved with your login, so every device you use shows it."}</small></span>
      <${Toggle} checked=${prefs.ownTheme} label="Only on this device" onChange=${ui.ownTheme} /></div>`;
}

/* ---------------- customize sheet ---------------- */
export function Sheet({ prefs, ui, actions, onClose }) {
  const set = ui.setPref;
  const move = (i, d) => { const p = [...prefs.panels]; const [x] = p.splice(i, 1); p.splice(i + d, 0, x); set({ panels: p }); };
  const upd = (i, patch) => set({ panels: prefs.panels.map((p, j) => j === i ? { ...p, ...patch } : p) });
  const notifOn = prefs.notify && "Notification" in window && Notification.permission === "granted";
  return html`<${Modal} cls="sheet" onClose=${onClose} label="Customize dashboard">
    <div class="dh"><b>Customize</b><button class="btn sm ghost" onClick=${async () => {
      if (await ui.ask({ title: "Reset the dashboard?", text: "The theme, and the layout, charts and pins of this device, go back to the defaults.",
        yes: "Reset" })) set({ ...DEFAULTS });
    }}>Reset</button>
      <button class="btn icon ghost" aria-label="Close" onClick=${onClose}><${I} n="x" /></button></div>
    <div class="scroll">
      <${Theme} prefs=${prefs} ui=${ui} />

      <h3>Sections · order, visibility and width</h3>
      <ul class="plist">${prefs.panels.map((p, i) => html`<li key=${p.id} class=${p.show ? "" : "off"}>
        <button class="btn sm icon ghost" aria-label=${(p.show ? "Hide " : "Show ") + PANELS[p.id].title} title=${p.show ? "Hide" : "Show"}
          onClick=${() => upd(i, { show: !p.show })}><${I} n=${p.show ? "eye" : "eye-off"} /></button>
        <span>${PANELS[p.id].title}</span>
        <select class="sel" aria-label=${PANELS[p.id].title + " width"} value=${p.span} onChange=${(e) => upd(i, { span: Number(e.currentTarget.value) })}>
          ${[[12, "Full"], [8, "2/3"], [6, "Half"], [4, "1/3"]].map(([v, t]) => html`<option value=${v} selected=${p.span === v}>${t}</option>`)}</select>
        <button class="btn sm icon ghost" disabled=${i === 0} aria-label=${"Move " + PANELS[p.id].title + " up"} onClick=${() => move(i, -1)}>
          <${I} n="arrow-up" /></button>
        <button class="btn sm icon ghost" disabled=${i === prefs.panels.length - 1} aria-label=${"Move " + PANELS[p.id].title + " down"}
          onClick=${() => move(i, 1)}><${I} n="arrow-down" /></button>
      </li>`)}</ul>

      <h3>Charts</h3>
      <div class="setting"><span>Range</span><div class="seg" role="group" aria-label="Chart range">
        ${[[900, "15 min"], [3600, "1 hour"], [21600, "6 hours"]].map(([v, t]) => html`<button aria-pressed=${String(prefs.range === v)}
          onClick=${() => set({ range: v })}>${t}</button>`)}</div></div>
      <div class="checks">${METRICS.map(m => html`<label><input type="checkbox" checked=${prefs.metrics.includes(m.id)}
        onChange=${(e) => set({ metrics: e.currentTarget.checked ? METRICS.map(x => x.id).filter(id => id === m.id || prefs.metrics.includes(id))
          : prefs.metrics.filter(x => x !== m.id) })} />${m.label}</label>`)}</div>

      <h3>Pinned actions</h3>
      <ul class="plist">
        ${prefs.pins.map((id, i) => { const a = actions.find(x => x.id === id); return html`<li key=${id}>
          <${I} n=${a ? a.icon : "pin"} /><span>${a ? a.title : html`<span class="faint">${id} (not available now)</span>`}</span>
          <button class="btn sm icon ghost" disabled=${i === 0} aria-label="Move left" onClick=${() => {
            const p = [...prefs.pins]; p.splice(i - 1, 0, p.splice(i, 1)[0]); set({ pins: p });
          }}><${I} n="arrow-up" /></button>
          <button class="btn sm icon ghost" aria-label=${"Unpin " + (a ? a.title : id)} onClick=${() => ui.togglePin(id)}><${I} n="x" /></button></li>`; })}
        ${prefs.pins.length === 0 && html`<li><span class="muted">Nothing pinned.</span></li>`}
      </ul>
      <div class="setting"><span><small>Open the command palette (<kbd>/</kbd>) and press the pin next to any action.</small></span>
        <button class="btn sm" onClick=${() => { onClose(); setTimeout(() => ui.setPalette(true), 50); }}><${I} n="command" />Browse actions</button></div>

      <h3>This browser</h3>
      <div class="setting"><span>Language</span><select class="sel" aria-label="Language" value=${prefs.lang || "auto"}
          onChange=${(e) => { set({ lang: e.currentTarget.value }); setTimeout(() => location.reload(), 60); }}>
        <option value="auto">Automatic</option>
        ${Object.entries(LANGS).map(([v, l]) => html`<option value=${v} translate="no" lang=${v}>${l.name}</option>`)}</select></div>
      ${lang() !== "en" && html`<div class="setting">
        <span>Wording<small>Found a phrase that reads wrong? Correct it, and send your corrections to the project.</small></span>
        <button class="btn sm trbtn" onClick=${() => {
          onClose(); setTimeout(() => ui.setReview(true), 50);
        }}><${I} n="pencil" />Review this translation</button></div>`}
      <div class="setting"><span>Desktop notifications<small>When this page is open: finished videos and problems.</small></span>
        <${Toggle} checked=${notifOn} label="Desktop notifications" onChange=${async (on) => {
          if (!on) return set({ notify: false });
          if (!("Notification" in window)) return ui.say("This browser doesn't support notifications.", true);
          const p = await Notification.requestPermission();
          if (p !== "granted") ui.say("Notifications are blocked for this site in your browser settings.", true);
          set({ notify: p === "granted" });
        }} /></div>
    </div>
  <//>`;
}
