/* Hikma dashboard · first.js
   Asks for what the page at this address needs, before the code that will use it has arrived: its modules, which the
   browser would find one after the other, and the first answers of the server. A plain script in the head, like theme.js.
   scripts/check-imports.mjs keeps the lists here and in index.html equal to what the modules import. */
(() => {
  const PARTS = {
    overview: [],
    models: ["pages/admin.js", "pages/newer.js", "pages/beside.js", "pages/chat.js", "pages/keys.js", "pages/ops.js", "pages/crashes.js", "pages/setup.js"],
    system: ["pages/admin.js", "pages/newer.js", "pages/beside.js", "pages/chat.js", "pages/keys.js", "pages/ops.js", "pages/crashes.js", "pages/setup.js"],
    processes: ["pages/ops.js", "pages/crashes.js"],
    hardware: ["pages/ops.js", "pages/crashes.js"],
    logs: ["pages/ops.js", "pages/crashes.js"],
    schedule: ["pages/ops.js", "pages/crashes.js"],
    health: ["pages/health.js", "pages/setup.js"],
    activity: ["pages/health.js", "pages/setup.js"],
    chat: ["pages/chat.js"],
    create: ["pages/create.js", "pages/now.js", "pages/gallery.js", "pages/compare.js"],
    gallery: ["pages/gallery.js", "pages/compare.js"],
    stats: ["pages/stats.js", "pages/keys.js"],
    tools: ["pages/tools.js", "pages/now.js"],
    now: ["pages/now.js"],
  };
  const at = location.hash.slice(1).split("?")[0], page = at in PARTS ? at : "overview";
  for (const f of PARTS[page] || []) document.head.append(Object.assign(document.createElement("link"), { rel: "modulepreload", href: "/static/js/" + f }));
  const ask = (path) => {
    const answer = fetch("/api/" + path, { cache: "no-store" }).then(r => { if (!r.ok) throw new Error(r.status); return r.json(); });
    answer.catch(() => {});  // who uses it sees the fault
    return answer;
  };
  globalThis.hikmaFirst = { status: ask("status"), glance: page === "overview" ? ask("glance") : null };
})();
