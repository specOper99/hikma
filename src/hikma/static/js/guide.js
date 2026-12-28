/* Hikma dashboard · guide.js: the guides of the docs folder as a page in the dashboard's own theme (guide.html?doc=tools).
   The guides are in English, so this page is too. */
import { html, render } from "./preact.js";
import { blocks, inline } from "./markdown.js";

const GUIDES = [["user-guide", "User guide"], ["setup", "Setting up"], ["tools", "Your own tools"], ["troubleshooting", "When something is wrong"],
  ["strix-halo", "Strix Halo settings"],
  ["mcp", "For AI agents (MCP)"], ["api", "The API"], ["design", "How the interface is designed"], ["architecture", "How Hikma is built"],
    ["releasing", "Making a release"]];
const SOURCE = "https://github.com/specOper99/hikma/blob/main/docs/";
const asked = new URLSearchParams(location.search).get("doc") || "user-guide";
const doc = GUIDES.find(([id]) => id === asked)?.[0];  // the list's own text, never what the address says

/* a link to another guide stays here; one to a file of the project goes to its page on GitHub */
const where = (href) => /^(https?:|#|mailto:)/.test(href) ? href : /^[a-z0-9-]+\.md(#.*)?$/.test(href) ? href.replace(/^([a-z0-9-]+)\.md/, "guide.html?doc=$1")
  : new URL(href, SOURCE).href;
const Words = ({ of }) => inline(of).map(p => typeof p === "string" ? p : p.code ? html`<code>${p.code}</code>` : p.link ? html`<a href=${where(p.link)}>
  <${Words} of=${p.text} /></a>`
  : p.bold ? html`<b><${Words} of=${p.bold} /></b>` : html`<em><${Words} of=${p.em} /></em>`);
const List = ({ b }) => {
  const items = b.items.map(i => html`<li><${Words} of=${i.text} />${i.under.length > 0 && i.under.map(u => html`<${List} b=${u} />`)}</li>`);
  return b.ordered ? html`<ol start=${b.start}>${items}</ol>` : html`<ul>${items}</ul>`;
};
const Block = ({ b }) => b.heading ? html`<${"h" + b.heading} id=${b.id}><${Words} of=${b.text} /><//>` : b.code != null
  ? html`<pre tabindex="0"><code>${b.code}</code></pre>` : b.items ? html`<${List} b=${b} />`
  : b.rows ? html`<div class="gtable" tabindex="0"><table><thead><tr>${b.head.map(c => html`<th scope="col"><${Words} of=${c} /></th>`)}</tr></thead>
    <tbody>${b.rows.map(r => html`<tr>${r.map(c => html`<td><${Words} of=${c} /></td>`)}</tr>`)}</tbody></table></div>`
  : html`<p><${Words} of=${b.text} /></p>`;

function Guide({ parts }) {
  const chapters = (parts || []).filter(b => b.heading === 2 || b.heading === 3);
  return html`<div class="guide">
    <nav aria-label="Guides"><a class="back" href="./">← Dashboard</a>
      <ul>${GUIDES.map(([id, name]) => html`<li><a href=${"guide.html?doc=" + id} aria-current=${id === doc ? "page" : null}>${name}</a></li>`)}</ul></nav>
    <main>${parts ? parts.map((b, i) => html`<${Block} key=${i} b=${b} />`)
      : html`<h1>This guide is not on this machine</h1>
        <p>The guides come with the source code. <a href=${SOURCE + (doc ? doc + ".md" : "")}>Read it on GitHub</a>.</p>`}</main>
    ${chapters.length > 2 && html`<aside aria-label="On this page"><b>On this page</b>
      <ul>${chapters.map(c => html`<li class=${"h" + c.heading}><a href=${"#" + c.id}><${Words} of=${c.text} /></a></li>`)}</ul></aside>`}
  </div>`;
}

globalThis.hikmaTheme.apply(globalThis.hikmaTheme.first());
const said = doc && await fetch(`/docs/${doc}.md`).then(r => r.ok ? r.text() : null).catch(() => null), parts = said && blocks(said);
document.title = (parts?.find(b => b.heading === 1)?.text || "Guides") + " · Hikma";
const app = document.getElementById("app");
app.textContent = "";
render(html`<${Guide} parts=${parts} />`, app);
if (location.hash) document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView();
