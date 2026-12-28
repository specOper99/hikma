/* Hikma dashboard · markdown.js: the Markdown that Hikma's own guides use, as plain data (guide.js draws it).
   Headings, paragraphs, lists, tables, code; and in a line code, bold, emphasis and links. Never HTML. */

/* the address of a heading, as GitHub makes it, so that links between the guides work in both places */
export const slug = (text) => text.toLowerCase().replace(/[`*]/g, "").replace(/[^\p{L}\p{N} _-]/gu, "").trim().replace(/ /g, "-");

const ITEM = /^( *)([-*]|\d+\.) +(.*)$/;
const cells = (line) => {  // a bar inside code or after a backslash does not end a cell
  const out = [""]; let code = false;
  const s = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  for (let i = 0; i < s.length; i++) {
    if (s[i] === "\\" && s[i + 1] === "|") { out[out.length - 1] += "|"; i++; continue; }
    if (s[i] === "`") code = !code;
    if (s[i] === "|" && !code) out.push(""); else out[out.length - 1] += s[i];
  }
  return out.map(c => c.trim());
};

function list(lines, at, indent) {
  const first = lines[at].match(ITEM), b = { items: [], ordered: /\d/.test(first[2]), start: parseInt(first[2], 10) || 1 };
  while (at < lines.length) {
    const m = lines[at].match(ITEM);
    if (m && m[1].length === indent) { b.items.push({ text: m[3], under: [] }); at++; }
    else if (m && m[1].length > indent) { const [under, next] = list(lines, at, m[1].length); b.items.at(-1).under.push(under); at = next; }
    else if (!m && /^ +\S/.test(lines[at])) { b.items.at(-1).text += " " + lines[at].trim(); at++; }  // the line goes on
    else if (!lines[at].trim() && ITEM.test(lines[at + 1] || "") && lines[at + 1].match(ITEM)[1].length >= indent) at++;
    else break;
  }
  return [b, at];
}

export function blocks(text) {
  const seen = text.replace(/\r/g, "").split("<!--").map((part, i) => i ? part.split("-->").slice(1).join("-->") : part).join("");  // no comments
  const lines = seen.split("\n"), out = [], used = new Map();
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const fence = line.match(/^( *)```/), head = line.match(/^(#{1,4}) +(.*)$/);
    if (fence) {
      const code = []; i++;
      while (i < lines.length && !/^ *```/.test(lines[i])) code.push(lines[i++].slice(fence[1].length));
      i++; out.push({ code: code.join("\n") });
    } else if (head) {
      const id = slug(head[2]), n = used.get(id) || 0; used.set(id, n + 1);
      out.push({ heading: head[1].length, text: head[2], id: n ? `${id}-${n}` : id }); i++;
    } else if (/^\s*\|/.test(line) && /^\s*\|[\s:|-]+$/.test(lines[i + 1] || "")) {
      const rows = []; const top = cells(line); i += 2;
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(cells(lines[i++]));
      out.push({ head: top, rows });
    } else if (ITEM.test(line)) {
      const [b, next] = list(lines, i, line.match(ITEM)[1].length); out.push(b); i = next;
    } else {
      const words = [];
      while (i < lines.length && lines[i].trim() && !/^( *```|#{1,4} )/.test(lines[i]) && !(words.length && ITEM.test(lines[i])))
        words.push(lines[i++].trim().replace(/^> ?/, ""));
      const p = words.join(" ");
      if (!/^!\[[^\]]*\]\([^)]*\)$/.test(p)) out.push({ text: p });  // a picture on its own: the guides' pictures are of this dashboard
    }
  }
  return out;
}

/* a line as text and {code}, {bold}, {em}, {link, text}: the first mark found, then what is before and after it */
export function inline(text) {
  const out = [];
  let rest = text;
  const MARK = /(`+)(.+?)\1|\*\*(.+?)\*\*|\[((?:[^\][]|\[[^\]]*\])*)\]\(([^)\s]+)\)|(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])/;
  for (let m; (m = rest.match(MARK)); rest = rest.slice(m.index + m[0].length)) {
    if (m.index) out.push(rest.slice(0, m.index));
    out.push(m[2] != null ? { code: m[2].trim() } : m[3] != null ? { bold: m[3] } : m[5] != null ? { link: m[5], text: m[4] } : { em: m[6] });
  }
  if (rest) out.push(rest);
  return out;
}
