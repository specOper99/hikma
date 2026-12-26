/* Hikma dashboard · viewer3d.js: a 3D model on the page, turned and zoomed with the mouse, touch or keys.

   The model is drawn by the browser of whoever looks at it, with WebGL: the server only sends the file, so a preview
   costs the AI jobs nothing. Nothing is drawn while nobody moves the model. */
import { html, useEffect, useRef, useState } from "./preact.js";
import { GB, I } from "./lib.js";
import { ModelError, dimensions, kindOf, mat4, parseModel } from "./model3d.js";

const VS = `
attribute vec3 aPos; attribute vec3 aNormal; attribute vec2 aUV; attribute vec3 aColor;
uniform mat4 uProj; uniform mat4 uView;
varying vec3 vN; varying vec3 vP; varying vec2 vUV; varying vec3 vC;
void main() {
  vec4 p = uView * vec4(aPos, 1.0);
  vN = mat3(uView) * aNormal; vP = p.xyz; vUV = aUV; vC = aColor;
  gl_Position = uProj * p;
}`;
/* colours are lit in linear light and shown in sRGB; the lamps move with the camera, so every side can be inspected */
const FS = `
precision mediump float;
uniform sampler2D uTex; uniform vec4 uColor; uniform float uHasTex; uniform float uUnlit;
varying vec3 vN; varying vec3 vP; varying vec2 vUV; varying vec3 vC;
void main() {
  vec3 base = uColor.rgb * vC;
  if (uHasTex > 0.5) base *= pow(texture2D(uTex, vUV).rgb, vec3(2.2));
  vec3 n = normalize(vN);
  if (!gl_FrontFacing) n = -n;
  vec3 key = normalize(vec3(0.45, 0.7, 0.55)), toEye = normalize(-vP);
  float light = mix(0.22, 0.42, 0.5 + 0.5 * n.y) + 0.62 * max(dot(n, key), 0.0) + 0.16 * max(dot(n, normalize(vec3(-0.7, 0.1, 0.5))), 0.0);
  float shine = 0.06 * pow(max(dot(n, normalize(key + toEye)), 0.0), 28.0);
  vec3 c = mix(base * light + shine, base, uUnlit);
  gl_FragColor = vec4(pow(clamp(c, 0.0, 1.0), vec3(1.0 / 2.2)), 1.0);
}`;
const BACKDROPS = { dark: [0.105, 0.108, 0.118], light: [0.9, 0.895, 0.88] };
const FOV = 35 * Math.PI / 180;

function program(gl) {
  const make = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
  const p = gl.createProgram();
  gl.attachShader(p, make(gl.VERTEX_SHADER, VS)); gl.attachShader(p, make(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new ModelError("This browser cannot draw 3D models.");
  const at = (n) => gl.getAttribLocation(p, n), un = (n) => gl.getUniformLocation(p, n);
  return { p, aPos: at("aPos"), aNormal: at("aNormal"), aUV: at("aUV"), aColor: at("aColor"),
    uProj: un("uProj"), uView: un("uView"), uTex: un("uTex"), uColor: un("uColor"), uHasTex: un("uHasTex"), uUnlit: un("uUnlit") };
}

/* a mesh without its index list, for the rare browser that cannot take long ones */
function unrolled(m) {
  const pick = (src, n) => { if (!src) return null; const o = new Float32Array(m.indices.length * n); for (let i = 0; i < m.indices.length; i++) for (let k = 0; k < n; k++) o[i * n + k] = src[m.indices[i] * n + k]; return o; };
  return { ...m, positions: pick(m.positions, 3), normals: pick(m.normals, 3), uvs: pick(m.uvs, 2), colors: pick(m.colors, 3), indices: null };
}

/* the model on a canvas: returns { draw, view, reset, textures (a promise), free } */
export function scene(canvas, model) {
  const opts = { antialias: true, alpha: false, powerPreference: "low-power" };
  const gl2 = canvas.getContext("webgl2", opts), gl = gl2 || canvas.getContext("webgl", opts);
  if (!gl) throw new ModelError("This browser cannot draw 3D models: WebGL is off or missing.");
  if (gl.isContextLost()) throw new ModelError("The browser stopped drawing this model. Close it and open it again.");
  const long = !!gl2 || !!gl.getExtension("OES_element_index_uint");
  const sh = program(gl);
  const buffer = (target, data) => { const b = gl.createBuffer(); gl.bindBuffer(target, b); gl.bufferData(target, data, gl.STATIC_DRAW); return b; };
  const pending = [];
  const parts = model.meshes.map(m0 => {
    const m = m0.indices && !long && m0.positions.length / 3 > 65535 ? unrolled(m0) : m0;
    const part = { pos: buffer(gl.ARRAY_BUFFER, m.positions), nor: buffer(gl.ARRAY_BUFFER, m.normals), uv: m.uvs && buffer(gl.ARRAY_BUFFER, m.uvs), col: m.colors && buffer(gl.ARRAY_BUFFER, m.colors),
      idx: m.indices && buffer(gl.ELEMENT_ARRAY_BUFFER, long ? m.indices : Uint16Array.from(m.indices)), idxType: long ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT,
      count: m.indices ? m.indices.length : m.positions.length / 3, color: m.color, unlit: m.unlit, tex: null };
    if (m.image && part.uv) pending.push((async () => {
      const blob = new Blob([m.image.bytes], { type: m.image.mime });
      const most = Math.min(gl.getParameter(gl.MAX_TEXTURE_SIZE), 4096);
      let bmp = await createImageBitmap(blob, { premultiplyAlpha: "none", colorSpaceConversion: "none" });
      if (Math.max(bmp.width, bmp.height) > most) {
        const k = most / Math.max(bmp.width, bmp.height), big = bmp;
        bmp = await createImageBitmap(blob, { premultiplyAlpha: "none", colorSpaceConversion: "none", resizeWidth: Math.round(big.width * k), resizeHeight: Math.round(big.height * k), resizeQuality: "high" });
        big.close();
      }
      if (gl.isContextLost()) return;
      const t = gl.createTexture(), pow2 = (v) => (v & (v - 1)) === 0, mips = !!gl2 || (pow2(bmp.width) && pow2(bmp.height));
      gl.bindTexture(gl.TEXTURE_2D, t);
      gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, bmp);
      bmp.close();
      if (mips) gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, mips ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
      for (const side of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, side, mips ? gl.REPEAT : gl.CLAMP_TO_EDGE);
      part.tex = t;
    })().catch(() => {}));  // a picture the browser cannot read: the model is shown in its plain colour
    return part;
  });

  const centre = [0, 1, 2].map(k => (model.min[k] + model.max[k]) / 2);
  const radius = Math.max(Math.hypot(...[0, 1, 2].map(k => model.max[k] - model.min[k])) / 2, 1e-6);
  const home = () => ({ target: [...centre], distance: radius / Math.sin(FOV / 2) * 1.08, yaw: 0.6, pitch: 0.32 });
  const view = home();
  const attrib = (loc, buf, n, fill) => {
    if (loc < 0) return;
    if (buf) { gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, n, gl.FLOAT, false, 0, 0); }
    else { gl.disableVertexAttribArray(loc); gl.vertexAttrib3f(loc, ...fill); }
  };
  function draw(backdrop = "dark") {
    if (gl.isContextLost()) return;
    const w = canvas.width, h = canvas.height, bg = BACKDROPS[backdrop] || BACKDROPS.dark;
    view.pitch = Math.max(-1.55, Math.min(1.55, view.pitch));
    view.distance = Math.max(radius * 0.05, Math.min(radius * 30, view.distance));
    const cam = mat4.orbit(view.target, view.distance, view.yaw, view.pitch);
    const far = view.distance + Math.hypot(...[0, 1, 2].map(k => view.target[k] - centre[k])) + radius;  // the far side of the model, wherever it was moved
    gl.viewport(0, 0, w, h);
    gl.clearColor(bg[0], bg[1], bg[2], 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    gl.disable(gl.CULL_FACE);  // generated meshes are often open or inside out: both sides are drawn
    gl.useProgram(sh.p);
    gl.uniformMatrix4fv(sh.uProj, false, mat4.perspective(FOV, w / Math.max(h, 1), Math.max(far - 2 * radius, radius * 0.004), far));
    gl.uniformMatrix4fv(sh.uView, false, cam.view);
    gl.uniform1i(sh.uTex, 0);
    for (const p of parts) {
      attrib(sh.aPos, p.pos, 3); attrib(sh.aNormal, p.nor, 3); attrib(sh.aUV, p.uv, 2, [0, 0, 0]); attrib(sh.aColor, p.col, 3, [1, 1, 1]);
      gl.uniform4fv(sh.uColor, p.color); gl.uniform1f(sh.uUnlit, p.unlit ? 1 : 0); gl.uniform1f(sh.uHasTex, p.tex ? 1 : 0);
      if (p.tex) { gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, p.tex); }
      if (p.idx) { gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, p.idx); gl.drawElements(gl.TRIANGLES, p.count, p.idxType, 0); }
      else gl.drawArrays(gl.TRIANGLES, 0, p.count);
    }
    return cam;
  }
  return {
    draw, view, radius, textures: Promise.all(pending), lost: () => gl.isContextLost(),
    reset() { Object.assign(view, home()); },
    /* move the point the camera looks at, by a drag of dx, dy pixels */
    pan(dx, dy) {
      const cam = mat4.orbit(view.target, view.distance, view.yaw, view.pitch), k = 2 * Math.tan(FOV / 2) * view.distance / Math.max(canvas.clientHeight, 1);
      for (let i = 0; i < 3; i++) view.target[i] += (-dx * cam.right[i] + dy * cam.up[i]) * k;
    },
    free() {
      for (const p of parts) { for (const b of [p.pos, p.nor, p.uv, p.col, p.idx]) b && gl.deleteBuffer(b); p.tex && gl.deleteTexture(p.tex); }
      gl.getExtension("WEBGL_lose_context")?.loseContext();  // give the memory back now: a browser allows only a few of these at once
    },
  };
}

/* the file, with how much of it has arrived */
async function download(src, signal, onPart) {
  const r = await fetch(src, { signal });
  if (!r.ok) throw new ModelError("The file could not be read from the server.");
  const total = +r.headers.get("Content-Length") || 0;
  if (!r.body || !total) return r.arrayBuffer();
  const parts = [], reader = r.body.getReader();
  for (let got = 0; ;) {
    const { done, value } = await reader.read();
    if (done) return new Blob(parts).arrayBuffer();
    parts.push(value); got += value.length;
    onPart(Math.min(got / total, 1));
  }
}

/* a small JPEG of what the canvas shows now, for a Gallery card. Call it right after a draw. */
function snapshot(canvas) {
  const w = 480, h = Math.round(w * canvas.height / Math.max(canvas.width, 1)), c = document.createElement("canvas");
  if (!canvas.width || h < 40) return null;
  c.width = w; c.height = h;
  c.getContext("2d").drawImage(canvas, 0, 0, w, h);
  return c.toDataURL("image/jpeg", 0.82);
}

export function Model3D({ src, name, size, onPicture }) {
  const canvas = useRef(), sc = useRef(null), state = useRef({ backdrop: "dark", turning: false, raf: 0 });
  const [load, setLoad] = useState({ part: 0 }), [info, setInfo] = useState(null), [error, setError] = useState(null);
  const [backdrop, setBackdrop] = useState("dark"), [turning, setTurning] = useState(false);
  const kind = kindOf(name || src);

  const paint = () => {  // at most one draw for each screen frame, and none when nothing changed
    const st = state.current;
    if (st.raf || !sc.current) return;
    st.raf = requestAnimationFrame(() => {
      st.raf = 0;
      if (!sc.current) return;
      if (st.turning) sc.current.view.yaw += 0.008;
      sc.current.draw(st.backdrop);
      if (st.turning) paint();
    });
  };
  useEffect(() => { state.current.backdrop = backdrop; state.current.turning = turning; paint(); }, [backdrop, turning]);

  useEffect(() => {
    const stop = new AbortController(), cv = canvas.current, st = state.current;
    let gone = false;
    const fit = () => {
      const k = Math.min(window.devicePixelRatio || 1, 2), w = Math.max(1, Math.round(cv.clientWidth * k)), h = Math.max(1, Math.round(cv.clientHeight * k));
      if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
      paint();
    };
    const sizes = new ResizeObserver(fit);
    (async () => {
      try {
        if (!kind) throw new ModelError("This kind of 3D file cannot be shown here. Download it to open it in another program.");
        const buf = await download(src, stop.signal, (part) => setLoad({ part }));
        if (gone) return;
        setLoad({ part: 1, reading: true });
        await new Promise(r => setTimeout(r, 30));  // let the page say "Reading" before the work that blocks it
        const model = parseModel(buf, name || src);
        if (gone) return;
        sc.current = scene(cv, model);
        sizes.observe(cv);
        fit();
        setInfo({ tris: model.tris, dims: kind === "stl" ? dimensions(model) : null, note: model.note });
        setLoad(null);
        await sc.current.textures;
        if (gone || !sc.current || sc.current.lost()) return;
        sc.current.draw(st.backdrop);  // with its pictures now; the snapshot must be taken in the same step as a draw
        const pic = onPicture && snapshot(cv);
        if (pic) onPicture(pic);
      } catch (e) {
        if (gone || e.name === "AbortError") return;
        setLoad(null);
        setError(e instanceof ModelError ? e.message : "This file could not be shown. Download it to open it in another program.");
      }
    })();

    /* one finger or the left button turns; two fingers, the right button or Shift moves; pinch or the wheel zooms */
    const fingers = new Map();
    let last = null;
    const spread = () => { const [a, b] = [...fingers.values()]; return { d: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }; };
    const down = (e) => {
      cv.setPointerCapture(e.pointerId);
      fingers.set(e.pointerId, { x: e.clientX, y: e.clientY, move: e.button !== 0 || e.shiftKey });
      last = fingers.size === 2 ? spread() : null;
      if (state.current.turning) setTurning(false);
    };
    const move = (e) => {
      const f = fingers.get(e.pointerId), s = sc.current;
      if (!f || !s) return;
      const dx = e.clientX - f.x, dy = e.clientY - f.y;
      f.x = e.clientX; f.y = e.clientY;
      if (fingers.size === 1) {
        if (f.move) s.pan(dx, dy);
        else { s.view.yaw -= dx * 0.008; s.view.pitch += dy * 0.008; }
      } else if (fingers.size === 2 && last) {
        const now = spread();
        if (now.d > 0 && last.d > 0) s.view.distance *= last.d / now.d;
        s.pan(now.x - last.x, now.y - last.y);
        last = now;
      }
      paint();
    };
    const up = (e) => { fingers.delete(e.pointerId); last = null; };
    const wheel = (e) => { if (!sc.current) return; e.preventDefault(); sc.current.view.distance *= Math.exp((e.deltaMode === 1 ? e.deltaY * 30 : e.deltaY) * 0.0012); paint(); };
    const key = (e) => {
      const s = sc.current, turn = { ArrowLeft: [0.12, 0], ArrowRight: [-0.12, 0], ArrowUp: [0, 0.1], ArrowDown: [0, -0.1] }[e.key];
      if (!s) return;
      if (turn) { s.view.yaw += turn[0]; s.view.pitch += turn[1]; }
      else if (e.key === "+" || e.key === "=") s.view.distance *= 0.85;
      else if (e.key === "-") s.view.distance /= 0.85;
      else if (e.key === "0" || e.key === "Home") s.reset();
      else return;
      e.preventDefault(); paint();
    };
    const again = () => { sc.current?.reset(); paint(); };
    const menu = (e) => e.preventDefault();
    const lost = (e) => { e.preventDefault(); setError("The browser stopped drawing this model. Close it and open it again."); };
    const on = [["pointerdown", down], ["pointermove", move], ["pointerup", up], ["pointercancel", up], ["keydown", key], ["dblclick", again], ["contextmenu", menu], ["webglcontextlost", lost]];
    for (const [n, f] of on) cv.addEventListener(n, f);
    cv.addEventListener("wheel", wheel, { passive: false });
    return () => {
      gone = true; stop.abort(); sizes.disconnect(); cancelAnimationFrame(st.raf); st.raf = 0;
      for (const [n, f] of on) cv.removeEventListener(n, f);
      cv.removeEventListener("wheel", wheel);
      sc.current?.free(); sc.current = null;
    };
  }, [src]);

  const reset = () => { sc.current?.reset(); paint(); };
  const pct = load ? Math.round(load.part * 100) : 0;
  /* the canvas is new for each file: a canvas keeps one drawing context for life, and the last model's was given back */
  return html`<div class=${"m3d " + backdrop}>
    <canvas key=${src} ref=${canvas} tabindex="0" aria-label=${"3D model: " + (name || "")} hidden=${!!error}></canvas>
    ${load && !error && html`<div class="m3d-wait" role="status"><${I} n="box" s=${34} />
      <p>${load.reading ? "Reading the model…" : "Loading the model…"}</p>
      ${!load.reading && html`<div class="m3d-bar"><i style=${`width:${pct}%`}></i></div><small class="mono" translate="no">${size ? `${pct}% · ${GB(size)}` : `${pct}%`}</small>`}</div>`}
    ${error && html`<div class="m3d-wait" role="alert"><${I} n="box" s=${34} /><p>${error}</p></div>`}
    ${info && !error && html`<div class="m3d-bar2">
      <span class="m3d-info"><span class="mono">${info.tris.toLocaleString("en")}</span> triangles${info.dims && html` · <span class="mono" title="Width × depth × height, in the units of the file (usually millimetres)">${info.dims.join(" × ")}</span>`}</span>
      <span class="m3d-hint">Drag to turn, scroll or pinch to zoom, right-drag to move</span>
      <span class="m3d-acts">
        <button class="btn sm" aria-pressed=${turning} onClick=${() => setTurning(t => !t)}><${I} n="refresh-cw" />Turn</button>
        <button class="btn sm" onClick=${() => setBackdrop(b => b === "dark" ? "light" : "dark")}><${I} n=${backdrop === "dark" ? "sun" : "moon"} />${backdrop === "dark" ? "Light background" : "Dark background"}</button>
        <button class="btn sm" onClick=${reset}><${I} n="maximize-2" />Reset view</button></span></div>`}
    ${info?.note && !error && html`<p class="m3d-note">${info.note}</p>`}
  </div>`;
}
