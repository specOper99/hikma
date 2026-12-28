/* Hikma demo in the browser. There is no server behind these pages: this service worker answers the dashboard's
   requests from files that scripts/build-demo-site.py wrote from the same made-up machine as `hikma demo`.
   Buttons only answer with a message here; `hikma demo` has an invented machine whose buttons work. */
const BUILT = self.__BUILT__;  // when the files were written (seconds), set by the build
const HERE = new URL("./", self.location).href;
const VARIANT = { history: "range", uptime: "range", stats: "days", "create-fit": "template", "preset-template": "id", "log-search": "level", "media-info": "f" };
const safe = (s) => String(s).replace(/[^A-Za-z0-9._-]/g, "_");
const SWATCH = ["#f5a524", "#38d0e8", "#b4f461", "#ff6b5b", "#b197fc", "#5b9cff"];
const REPLY = "This is the demo, so there is no model behind this answer. On a real server your message goes to the chat model that is loaded, and the reply appears here word by word, with its speed underneath.";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

/* times in the files are from the build: move them to now, so "3 minutes ago" stays true */
function shift(v, by) {
  if (typeof v === "number") return Math.abs(v - BUILT) < 90 * 86400 ? v + by : v;
  if (Array.isArray(v)) return v.map(x => shift(x, by));
  if (v && typeof v === "object") { const o = {}; for (const k in v) o[k] = shift(v[k], by); return o; }
  return v;
}
const json = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });

/* the Gallery is sorted and filtered by the server: here, by the same rules (studio.arrange in Python) */
function gallery(d, p) {
  const of = (k) => (p.get(k) || "").split(",").filter(x => x && x !== "all"), DAYS = { day: 1, week: 7, month: 30, year: 365 };
  const types = of("type"), models = of("model").map(decodeURIComponent), when = of("when").map(x => DAYS[x] || 0), q = (p.get("q") || "").toLowerCase().split(/\s+/).filter(Boolean);
  const since = when.length ? Date.now() / 1000 - Math.max(...when) * 86400 : 0;
  const found = d.items.filter(i => i.mtime >= since && (!models.length || i.models.some(m => models.includes(m))) && q.every(w => [i.rel, i.prompt || "", ...i.models].join(" ").toLowerCase().includes(w)));
  const key = { name: i => i.rel.toLowerCase(), size: i => i.size, length: i => i.duration }[p.get("sort")] || (i => i.mtime), up = p.get("order") === "up" ? 1 : -1;
  const items = found.filter(i => !types.length || types.includes(i.type)).sort((a, b) => { const x = key(a), y = key(b); return x == null || y == null ? (x == null) - (y == null) : x < y ? -up : x > y ? up : 0; });
  const at = +p.get("offset") || 0, counts = {};
  for (const t of ["image", "video", "3d", "audio"]) counts[t] = found.filter(i => i.type === t).length;
  return { ...d, items: items.slice(at, at + (+p.get("limit") || 60)), count: items.length, bytes: items.reduce((n, i) => n + i.size, 0), counts };
}

async function api(url) {
  const name = url.pathname.slice(5).replace(/\//g, "_"), key = VARIANT[name];
  const tries = [];
  if (key && url.searchParams.get(key) != null) tries.push(`${name}__${key}=${safe(url.searchParams.get(key))}`);
  tries.push(name);
  for (const t of tries) {
    const r = await fetch(`${HERE}api/${t}.json`);
    if (r.ok) { const d = shift(await r.json(), Date.now() / 1000 - BUILT); return json(name === "gallery" ? gallery(d, url.searchParams) : d); }
  }
  return json({ error: "not in the demo" }, 404);
}

function picture(name) {
  let n = 0; for (const c of new TextEncoder().encode(name)) n += c;
  const a = SWATCH[n % 6], b = SWATCH[(Math.floor(n / 7) + 2) % 6], video = name.endsWith(".mp4"), w = video ? 864 : 1024, h = video ? 480 : 1024;
  const label = name.split("/").pop().split("_0")[0].replace(/_/g, " ").replace(/[<>&"]/g, "").slice(0, 60);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs>`
    + `<rect width="${w}" height="${h}" fill="#17181b"/><rect width="${w}" height="${h}" fill="url(#g)" opacity=".55"/><circle cx="${Math.round(w * 0.72)}" cy="${Math.round(h * 0.3)}" r="${Math.round(h * 0.16)}" fill="#fff" opacity=".18"/>`
    + `<path d="M0 ${h} L${Math.round(w * 0.3)} ${Math.round(h * 0.55)} L${Math.round(w * 0.55)} ${Math.round(h * 0.8)} L${Math.round(w * 0.75)} ${Math.round(h * 0.6)} L${w} ${Math.round(h * 0.85)} L${w} ${h} Z" fill="#000" opacity=".28"/>`
    + `<text x="${w / 2}" y="${Math.round(h * 0.94)}" text-anchor="middle" font-family="sans-serif" font-size="32" fill="#fff" opacity=".85">${label} · demo</text></svg>`;
  return new Response(svg, { headers: { "Content-Type": "image/svg+xml" } });
}

function chat() {
  const words = REPLY.split(" "), enc = new TextEncoder();
  let i = 0;
  const stream = new ReadableStream({
    start(ctrl) {
      const next = () => {
        if (i < words.length) {
          ctrl.enqueue(enc.encode("data: " + JSON.stringify({ choices: [{ delta: { content: words[i] + (i < words.length - 1 ? " " : "") } }] }) + "\n\n"));
          i++; setTimeout(next, 30);
        } else {
          const end = { choices: [{ delta: {}, finish_reason: "stop" }], timings: { predicted_per_second: 52.4, prompt_per_second: 900, predicted_n: words.length } };
          ctrl.enqueue(enc.encode("data: " + JSON.stringify(end) + "\n\ndata: [DONE]\n\n"));
          ctrl.close();
        }
      };
      next();
    },
  });
  return new Response(stream, { headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-store" } });
}

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.origin !== self.location.origin || url.href.startsWith(HERE)) return;  // the site's own files, and other sites
  const p = url.pathname;
  if (p.startsWith("/static/") || p.startsWith("/docs/")) return e.respondWith(fetch(HERE + p.slice(1)));
  if (p === "/manifest.webmanifest" || p === "/icon.svg") return e.respondWith(fetch(HERE + p.slice(1)));
  if (p === "/api/output" && /\.(glb|stl)$/i.test(url.searchParams.get("f") || "")) return e.respondWith(fetch(HERE + "files/" + url.searchParams.get("f")));  // the two 3D models are real files
  if (p === "/api/tool-sound") return e.respondWith(fetch(HERE + "files/voice.wav"));
  if (p === "/api/thumb" || p === "/api/output") return e.respondWith(picture(url.searchParams.get("f") || "demo"));
  if (!p.startsWith("/api/")) return;
  if (e.request.method === "POST") {
    return e.respondWith(p === "/api/chat-stream" ? chat()
      : json({ ok: true, message: "This demo runs in your browser, so buttons change nothing. Install Hikma and run “hikma demo” for one whose buttons work." }));
  }
  e.respondWith(api(url));
});
