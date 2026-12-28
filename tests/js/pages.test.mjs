// What the pages offer and draw, without a browser: js/actions.js, js/components.js, js/pages/chat.js, js/model3d.js.
import assert from "node:assert/strict";
import { test } from "node:test";
import { draw, find, js, random, text } from "./page.mjs";

const { buildActions } = await import(js("actions.js")), C = await import(js("components.js")), { Rich } = await import(js("pages/chat.js"));
const M = await import(js("model3d.js"));

const model = (id, status) => ({ id, name: `Full Name ${id} 7B`, status, size: 5e9, quant: "Q4_K_M" });
const status = (more) => ({ mode: "chat", models: [model("a", "loaded"), model("b", "unloaded")], settings: { default_model: "a" }, comfy: { running: false }, ssh: false,
  services: [{ name: "chat", label: "Chat server", active: "active", url: "http://x" }, { name: "comfyui", label: "ComfyUI", active: "inactive" }], tools: { n: 1 }, machine: { power_profile: "balanced", power_profiles: ["balanced"] }, shares: [{ name: "chat", label: "Chat page", on: false }], ...more });
function ui() {
  const calls = [];
  const known = { calls, prefs: { ...globalThis.hikmaTheme.DEFAULTS, pins: [] }, act: (...a) => calls.push(a) };
  return new Proxy(known, { get: (o, k) => o[k] ?? ((...a) => calls.push([k, ...a])) });
}

globalThis.document = { documentElement: { dataset: {}, style: { getPropertyValue: () => "" } } };

test("every action has its own id, a title in words, a group, an icon and something to do", () => {
  const A = buildActions(status(), ui());
  assert.equal(new Set(A.map(a => a.id)).size, A.length);
  for (const a of A) assert.ok(a.title && !/undefined|null|NaN/.test(a.title + (a.hint || "")) && a.group && a.icon && typeof a.run === "function", a.id);
});
test("models are listed by their full names", () => {
  const titles = buildActions(status(), ui()).map(a => a.title);
  assert.ok(titles.includes("Unload Full Name a 7B") && titles.includes("Load Full Name b 7B"));
});
test("what cannot be taken back asks first; what can be undone does not", () => {
  const u = ui(), A = buildActions(status({ comfy_jobs: { jobs: [{ id: "j", state: "running", models: [] }, { id: "k", state: "queued", models: [] }], done: [] } }), u);
  const asks = (id) => { u.calls.length = 0; A.find(a => a.id === id).run(); return !!u.calls[0].at(-1)?.title; };
  assert.deepEqual(["model:b", "svc:chat", "comfy-stop", "mode:off"].map(asks), [true, true, true, true]);
  assert.deepEqual(["svc:comfyui", "model:a", "comfy-clear"].map(asks), [false, false, false]);
});
test("nothing that is not there is offered", () => {
  const ids = buildActions(status({ services: [], models: [], tools: { n: 0 } }), ui()).map(a => a.id);
  assert.ok(!ids.some(i => /^(svc|model|open|logs):/.test(i) || i === "mode:video" || i === "comfy-stop"));
});

test("a message from a model is text, whatever it holds", () => {
  const evil = '<img src=x onerror="alert(1)"> ```js\n<script>1</script>``` end';
  const drawn = draw(Rich({ text: evil }));
  assert.deepEqual([find(drawn, "img").length, find(drawn, "script").length, find(drawn, "pre").length], [0, 0, 1]);
  assert.equal(text(drawn), '<img src=x onerror="alert(1)"> <script>1</script> end');
  assert.ok(find(drawn, "div").every(d => d.props.translate === false), "a message is never translated");
});
test("a number field offers buttons, a slider or a box by how many steps it has", () => {
  const shown = (p) => { const d = draw(C.NumberInput({ onChange() {}, label: "N", ...p })); return [find(d, "button").length, find(d, "input").filter(i => i.props.type === "range").length]; };
  assert.deepEqual([shown({ min: 1, max: 9, step: 1 }), shown({ min: 0, max: 1, step: 0.01 }), shown({})], [[2, 0], [0, 1], [0, 0]]);
});
test("a bar stays inside its frame", () => {
  for (const [pct, w] of [[-5, "0%"], [40, "40%"], [900, "100%"]]) assert.equal(find(draw(C.bar(pct)), "i")[0].props.style.width, w);
});

test("no file, however damaged, breaks the 3D reader: it reads it or says why not", () => {
  const head = { glb: [0x67, 0x6c, 0x54, 0x46, 2, 0, 0, 0], stl: [...new TextEncoder().encode("solid x")], spz: [0x4e, 0x47, 0x53, 0x50, 2, 0, 0, 0] };
  for (let i = 0, r = random("3d"); i < 1500; i++) {
    const kind = r.pick(["glb", "stl", "spz"]), bytes = [...(r.next() < 0.8 ? head[kind] : []), ...Array.from({ length: r.whole(200) }, () => r.pick([0, 1, 2, 255, 0x4a, r.whole(256)]))];
    try { const m = M.parseModel(new Uint8Array(bytes).buffer, "x." + kind); assert.ok(m); } catch (e) { assert.ok(e instanceof M.ModelError, `${kind}: ${e.stack}`); }
  }
});
