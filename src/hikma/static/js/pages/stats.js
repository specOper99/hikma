/* Hikma dashboard · pages/stats.js: tokens, jobs and energy day by day, and the speed tests. */
import { html, useState, useEffect } from "../preact.js";
import { Box, Panel, Seg, Stat, useJSON } from "../components.js";
import { DataList, Name } from "../list.js";
import { KeyUsagePanel } from "./keys.js";
import { cap, dur, I, Kind, loc } from "../lib.js";
import { Wait } from "../messages.js";

export function Bars({ rows, k, fmt, label }) {
  const max = Math.max(1, ...rows.map(r => r[k]));
  const total = rows.reduce((a, r) => a + r[k], 0);
  return html`<div class="bars-wrap"><div class="bars-h"><span>${label}</span><b class="num">${fmt(total)}</b></div>
    <div class="bars" role="img" aria-label=${`${label} per day, ${fmt(total)} in total`}>
      ${rows.map(r => html`<div class="bcol" key=${r.day}
      title=${`${new Date(r.day + "T12:00").toLocaleDateString(loc(), { weekday: "short", month: "short", day: "numeric" })}: ${fmt(r[k])}`}>
      <i style=${{ height: r[k] ? Math.max(3, r[k] / max * 100) + "%" : "0" }}></i></div>`)}</div>
    <div class="ax"><span>${new Date(rows[0].day + "T12:00").toLocaleDateString(loc(), { month: "short", day: "numeric" })}</span>
      <span>today</span></div></div>`;
}

export function StatsPage({ S, ui }) {
  const [days, setDays] = useState(30);
  const [D, reload, err] = useJSON("stats?days=" + days, [days], 60000);
  const [price, setPrice] = useState("");
  useEffect(() => { if (D) setPrice(D.energy_price ?? ""); }, [D?.energy_price]);
  if (!D) return html`<${Wait} err=${err} again=${reload} />`;
  const sum = (k) => D.days.reduce((a, r) => a + r[k], 0);
  const kwh = sum("kwh"), tok = sum("tokens_out");
  const fmtTok = (n) => n >= 1e6 ? (n / 1e6).toFixed(2) + "M" : n >= 1e3 ? (n / 1e3).toFixed(1) + "k" : String(Math.round(n));
  return html`<div class="grid page">
    <div class="pagehead"><h1>Stats</h1>
      <p class="muted">How much the server is used. ${D.first_day
      ? `Counting since ${new Date(D.first_day + "T12:00").toLocaleDateString(loc(),
      { dateStyle: "medium" })}.` : "Counting starts with the first request or job."}</p></div>
    <div class="filters bare" data-span="12">
      <${Seg} label="Range" value=${days} onChange=${setDays} options=${[[7, "7 days"], [30, "30 days"], [90, "90 days"]]} /></div>
    <div class="stats" data-span="12">
      <${Stat} k="Tokens written" v=${fmtTok(tok)} sub=${`${fmtTok(sum("tokens_in"))} read · ${sum("requests").toLocaleString(loc())} requests`} />
      <${Stat} k="Images & videos" v=${sum("jobs")}
        sub=${`${Math.round(sum("job_minutes"))} min of GPU time${sum("failed") ? ` · ${sum("failed")} failed` : ""}`} />
      <${Stat} k="Chip energy" v=${kwh.toFixed(kwh < 10 ? 2 : 1) + " kWh"}
        sub=${D.energy_price ? `≈ ${(kwh * D.energy_price).toFixed(2)} at ${D.energy_price}/kWh` : "set a price below to see the cost"} />
      <${Stat} k="Busiest model" v=${D.models[0] ? D.models[0].name.split("-").slice(0, 2).join("-") : "–"}
        sub=${D.models[0] ? `${fmtTok(D.models[0].out)} tokens written` : ""} />
    </div>
    <${Box} at="stats-1"><div class="ph"><h2><${I} n="activity" />Per day</h2></div>
      <div class="barsgrid">
        <${Bars} rows=${D.days} k="tokens_out" fmt=${fmtTok} label="Tokens written" />
        <${Bars} rows=${D.days} k="requests" fmt=${n => Math.round(n).toLocaleString(loc())} label="Chat requests" />
        <${Bars} rows=${D.days} k="jobs" fmt=${n => String(Math.round(n))} label="Images & videos made" />
        <${Bars} rows=${D.days} k="kwh" fmt=${n => n.toFixed(2) + " kWh"} label="Chip energy (CPU + GPU)" />
      </div><//>
    <div class="duo"><div class="col">
      <${Panel} id="st-models" span=${6} title="Chat models" icon="message-square">
        <${DataList} id="usage" label="Chat models" items=${D.models} sort="-out" rowKey=${m => m.model} rowName=${m => m.name}
          empty="No chat requests in this range." cols=${[
          { id: "name", label: "Model", main: true, get: m => m.name, text: m => `${m.name} ${m.model}`,
            cell: m => html`<${Name} b=${m.name} data small=${html`<span class="mono" translate="no">${m.model}</span>`} />` },
          { id: "requests", label: "Requests", num: true, get: m => m.req, cell: m => m.req.toLocaleString(loc()) },
          { id: "out", label: "Written", num: true, get: m => m.out, cell: m => fmtTok(m.out) },
          { id: "in", label: "Read", num: true, get: m => m.in, cell: m => fmtTok(m.in) },
          { id: "speed", label: "Speed", num: true, get: m => m.tps, cell: m => m.tps ? m.tps + " tok/s" : "–" }]} /><//>
      ${S?.me?.role === "admin" && html`<${KeyUsagePanel} days=${days} />`}
    </div><div class="col">
      <${Panel} id="st-kinds" span=${6} title="Images & videos" icon="film">
        <${DataList} id="made" label="Images & videos" items=${D.kinds} sort="-n" rowKey=${k => k.kind} rowName=${k => cap(k.kind)}
          empty="No jobs in this range." cols=${[
          { id: "name", label: "Kind", main: true, get: k => cap(k.kind), cell: k => html`<${Name} pre=${html`<${Kind} k=${k.kind} />`} b=${cap(k.kind)} />` },
          { id: "n", label: "Made", num: true, get: k => k.n },
          { id: "each", label: "Each", num: true, get: k => k.n ? k.secs / k.n : null, cell: k => k.n ? dur(k.secs / k.n) : "–" },
          { id: "total", label: "In all", num: true, get: k => k.secs, cell: k => dur(k.secs) },
          { id: "failed", label: "Failed", num: true, get: k => k.failed || 0, cell: k => k.failed || 0 }]} /><//>
      <${Panel} id="st-price" span=${6} title="Electricity price" icon="zap">
        <div class="padded"><div class="days"><input class="inp num-in" type="number" step="0.01" min="0" placeholder="0.00" value=${price}
          onInput=${e => setPrice(e.currentTarget.value)} aria-label="Price per kWh" />
          <span class="muted sm">per kWh, in your currency</span><span class="grow"></span>
          <button class="btn sm" onClick=${() => ui.act("price", "energy-price", { price: price === "" ? null : +price }).then(reload)}>Save</button></div>
          <small class="muted">Counts the chip's own power reading (CPU and GPU together); the whole computer, with SSD and fan, uses a little more.</small></div><//>
    </div></div>
  </div>`;
}
