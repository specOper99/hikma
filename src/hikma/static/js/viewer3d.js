/* Hikma dashboard · viewer3d.js: a 3D model on the page, turned and zoomed with the mouse, touch or keys.

   The model is drawn by the browser of whoever looks at it, with WebGL: the server only sends the file, so a preview
   costs the AI jobs nothing. Nothing is drawn while nobody moves the model. */
import { html, useEffect, useRef, useState } from "./preact.js";
import { GB, I, lsGet, lsSet, rgb } from "./lib.js";
import { ModelError, dimensions, kindOf, mat4, nice, pick, readModel, solidity, splatOrder, turnOver } from "./model3d.js";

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
/* Splats: each is a soft ellipse on the screen. Its place, shape (six numbers) and colour are read from a picture of
   numbers, three texels a splat; the only thing sent again when the view turns is the order to draw them in. */
const SPLAT_W = 2048;
const SVS = `#version 300 es
precision highp float; precision highp sampler2D;
uniform sampler2D uData; uniform mat4 uProj; uniform mat4 uView; uniform vec2 uViewport; uniform float uFocal;
in vec2 aCorner; in uint aIndex;
out vec4 vColor; out vec2 vAt;
void main() {
  int i = int(aIndex) * 3;
  vec4 a = texelFetch(uData, ivec2(i % ${SPLAT_W}, i / ${SPLAT_W}), 0);
  vec4 b = texelFetch(uData, ivec2((i + 1) % ${SPLAT_W}, (i + 1) / ${SPLAT_W}), 0);
  vec4 c = texelFetch(uData, ivec2((i + 2) % ${SPLAT_W}, (i + 2) / ${SPLAT_W}), 0);
  vec4 cam = uView * vec4(a.xyz, 1.0);
  vec4 clip = uProj * cam;
  gl_Position = vec4(0.0, 0.0, 2.0, 1.0);  // off the screen, unless it is shown below
  if (cam.z > -1e-6 || abs(clip.x) > 1.3 * clip.w || abs(clip.y) > 1.3 * clip.w) return;
  mat3 shape = mat3(b.x, b.y, b.z, b.y, c.x, c.y, b.z, c.y, c.z);
  /* how a small step in space moves the point on the screen, in pixels */
  mat3 J = mat3(-uFocal / cam.z, 0.0, 0.0, 0.0, -uFocal / cam.z, 0.0, uFocal * cam.x / (cam.z * cam.z), uFocal * cam.y / (cam.z * cam.z), 0.0);
  mat3 T = J * mat3(uView);
  mat3 onScreen = T * shape * transpose(T);
  float xx = onScreen[0][0] + 0.3, yy = onScreen[1][1] + 0.3, xy = onScreen[0][1];  // never thinner than a pixel
  float mid = 0.5 * (xx + yy), spread = length(vec2(0.5 * (xx - yy), xy));
  float wide = mid + spread, thin = max(mid - spread, 0.05);
  vec2 dir = abs(xy) < 1e-7 ? (xx >= yy ? vec2(1.0, 0.0) : vec2(0.0, 1.0)) : normalize(vec2(xy, wide - xx));
  vec2 major = min(sqrt(2.0 * wide), 1024.0) * dir, minor = min(sqrt(2.0 * thin), 1024.0) * vec2(dir.y, -dir.x);
  float blue = floor(a.w / 65536.0), green = floor((a.w - blue * 65536.0) / 256.0);
  vColor = vec4(vec3(a.w - blue * 65536.0 - green * 256.0, green, blue) / 255.0, b.w);
  vAt = aCorner;
  gl_Position = vec4(clip.xy / clip.w + (aCorner.x * major + aCorner.y * minor) * 2.0 / uViewport, 0.0, 1.0);
}`;
const SFS = `#version 300 es
precision mediump float;
in vec4 vColor; in vec2 vAt; out vec4 o;
void main() {
  float d = -dot(vAt, vAt);
  if (d < -4.0) discard;
  float alpha = min(0.99, exp(d) * vColor.a);
  o = vec4(vColor.rgb * alpha, alpha);
}`;
const stage = (backdrop) => rgb("--m3d-" + (backdrop === "light" ? "light" : "dark")).map(c => c / 255);  // app.css has the colours
const FOV = 35 * Math.PI / 180;

function link(gl, vs, fs) {
  const make = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
  const p = gl.createProgram();
  gl.attachShader(p, make(gl.VERTEX_SHADER, vs)); gl.attachShader(p, make(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new ModelError("This browser cannot draw 3D models.");
  return p;
}
function program(gl) {
  const p = link(gl, VS, FS);
  const at = (n) => gl.getAttribLocation(p, n), un = (n) => gl.getUniformLocation(p, n);
  return { p, aPos: at("aPos"), aNormal: at("aNormal"), aUV: at("aUV"), aColor: at("aColor"),
    uProj: un("uProj"), uView: un("uView"), uTex: un("uTex"), uColor: un("uColor"), uHasTex: un("uHasTex"), uUnlit: un("uUnlit") };
}

/* a mesh without its index list, for the rare browser that cannot take long ones */
function unrolled(m) {
  const pick = (src, n) => {
    if (!src) return null; const o = new Float32Array(m.indices.length * n);
    for (let i = 0; i < m.indices.length; i++) for (let k = 0; k < n; k++) o[i * n + k] = src[m.indices[i] * n + k];
    return o;
  };
  return { ...m, positions: pick(m.positions, 3), normals: pick(m.normals, 3), uvs: pick(m.uvs, 2), colors: pick(m.colors, 3), indices: null };
}

/* the splats of a file, ready to draw: { draw(proj, cam, w, h), load (again, after the model was turned over), free } */
function splatDrawer(gl, splats) {
  const n = splats.count, rows = Math.ceil(n * 3 / SPLAT_W);
  if (rows > gl.getParameter(gl.MAX_TEXTURE_SIZE))
    throw new ModelError("This splat file has more points than this browser draws. Download it to open it in another program.");
  const p = link(gl, SVS, SFS), un = (name) => gl.getUniformLocation(p, name);
  const u = { proj: un("uProj"), view: un("uView"), viewport: un("uViewport"), focal: un("uFocal"), data: un("uData") };
  const data = new Float32Array(SPLAT_W * rows * 4), tex = gl.createTexture();
  let sorted = null;  // the direction the splats were last put in order for
  const load = () => {
    for (let i = 0; i < n; i++) {
      const o = i * 12, c = splats.colors, q = splats.cov;
      data.set(splats.positions.subarray(i * 3, i * 3 + 3), o);
      data[o + 3] = c[i * 4] + c[i * 4 + 1] * 256 + c[i * 4 + 2] * 65536;
      data[o + 4] = q[i * 6]; data[o + 5] = q[i * 6 + 1]; data[o + 6] = q[i * 6 + 2]; data[o + 7] = c[i * 4 + 3] / 255;
      data[o + 8] = q[i * 6 + 3]; data[o + 9] = q[i * 6 + 4]; data[o + 10] = q[i * 6 + 5];
    }
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, SPLAT_W, rows, 0, gl.RGBA, gl.FLOAT, data);
    sorted = null;
  };
  load();
  for (const f of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER]) gl.texParameteri(gl.TEXTURE_2D, f, gl.NEAREST);
  for (const side of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, side, gl.CLAMP_TO_EDGE);
  const vao = gl.createVertexArray(), quad = gl.createBuffer(), idx = gl.createBuffer();
  gl.bindVertexArray(vao);
  gl.bindBuffer(gl.ARRAY_BUFFER, quad);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-2, -2, 2, -2, -2, 2, 2, 2]), gl.STATIC_DRAW);
  const corner = gl.getAttribLocation(p, "aCorner"), index = gl.getAttribLocation(p, "aIndex");
  gl.enableVertexAttribArray(corner); gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
  const order = new Uint32Array(n);
  gl.bindBuffer(gl.ARRAY_BUFFER, idx);
  gl.bufferData(gl.ARRAY_BUFFER, order, gl.DYNAMIC_DRAW);
  gl.enableVertexAttribArray(index); gl.vertexAttribIPointer(index, 1, gl.UNSIGNED_INT, 0, 0); gl.vertexAttribDivisor(index, 1);
  gl.bindVertexArray(null);
  /* the order changes only when the camera turns; a large file is put in order again after a larger turn */
  const same = n > 500000 ? 0.9995 : 1 - 1e-9;
  return {
    load,
    draw(proj, cam, w, h) {
      const f = cam.forward;
      if (!sorted || sorted[0] * f[0] + sorted[1] * f[1] + sorted[2] * f[2] < same) {
        splatOrder(splats.positions, f, order);
        gl.bindBuffer(gl.ARRAY_BUFFER, idx); gl.bufferSubData(gl.ARRAY_BUFFER, 0, order);
        sorted = [...f];
      }
      gl.disable(gl.DEPTH_TEST); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      gl.useProgram(p);
      gl.uniformMatrix4fv(u.proj, false, proj); gl.uniformMatrix4fv(u.view, false, cam.view);
      gl.uniform2f(u.viewport, w, h); gl.uniform1f(u.focal, h / 2 / Math.tan(FOV / 2));
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex); gl.uniform1i(u.data, 0);
      gl.bindVertexArray(vao);
      gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, n);
      gl.bindVertexArray(null);
    },
    free() { gl.deleteTexture(tex); gl.deleteBuffer(quad); gl.deleteBuffer(idx); gl.deleteVertexArray(vao); },
  };
}

/* the model on a canvas: returns { draw, view, reset, turned, textures (a promise), free, ray, project } */
export function scene(canvas, model) {
  const opts = { antialias: true, alpha: false, powerPreference: "low-power" };
  const gl2 = canvas.getContext("webgl2", opts), gl = gl2 || canvas.getContext("webgl", opts);
  if (!gl) throw new ModelError("This browser cannot draw 3D models: WebGL is off or missing.");
  if (gl.isContextLost()) throw new ModelError("The browser stopped drawing this model. Close it and open it again.");
  if (model.splats && !gl2) throw new ModelError("This browser cannot draw splat files. Download the file to open it in another program.");
  const long = !!gl2 || !!gl.getExtension("OES_element_index_uint");
  const splats = model.splats ? splatDrawer(gl, model.splats) : null;
  const sh = splats ? null : program(gl);
  const buffer = (target, data) => { const b = gl.createBuffer(); gl.bindBuffer(target, b); gl.bufferData(target, data, gl.STATIC_DRAW); return b; };
  const pending = [];
  const parts = model.meshes.map(m0 => {
    const m = m0.indices && !long && m0.positions.length / 3 > 65535 ? unrolled(m0) : m0;
    const part = { pos: buffer(gl.ARRAY_BUFFER, m.positions), nor: buffer(gl.ARRAY_BUFFER, m.normals), uv: m.uvs && buffer(gl.ARRAY_BUFFER, m.uvs),
      col: m.colors && buffer(gl.ARRAY_BUFFER, m.colors),
      idx: m.indices && buffer(gl.ELEMENT_ARRAY_BUFFER, long ? m.indices : Uint16Array.from(m.indices)), idxType: long ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT,
      count: m.indices ? m.indices.length : m.positions.length / 3, color: m.color, unlit: m.unlit, tex: null };
    if (m.image && part.uv) pending.push((async () => {
      const blob = new Blob([m.image.bytes], { type: m.image.mime });
      const most = Math.min(gl.getParameter(gl.MAX_TEXTURE_SIZE), 4096);
      let bmp = await createImageBitmap(blob, { premultiplyAlpha: "none", colorSpaceConversion: "none" });
      if (Math.max(bmp.width, bmp.height) > most) {
        const k = most / Math.max(bmp.width, bmp.height), big = bmp;
        bmp = await createImageBitmap(blob, { premultiplyAlpha: "none", colorSpaceConversion: "none", resizeWidth: Math.round(big.width * k),
          resizeHeight: Math.round(big.height * k), resizeQuality: "high" });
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

  const middle = () => [0, 1, 2].map(k => (model.min[k] + model.max[k]) / 2);
  let centre = middle();
  const radius = Math.max(Math.hypot(...[0, 1, 2].map(k => model.max[k] - model.min[k])) / 2, 1e-6);
  const home = () => ({ target: [...centre], distance: radius / Math.sin(FOV / 2) * 1.08, yaw: 0.6, pitch: 0.32 });
  const view = home();
  const attrib = (loc, buf, n, fill) => {
    if (loc < 0) return;
    if (buf) { gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, n, gl.FLOAT, false, 0, 0); }
    else { gl.disableVertexAttribArray(loc); gl.vertexAttrib3f(loc, ...fill); }
  };
  const stages = {};
  let seen = null;  // the camera and the projection of the last draw
  function draw(backdrop = "dark") {
    if (gl.isContextLost()) return;
    const w = canvas.width, h = canvas.height, bg = stages[backdrop] ||= stage(backdrop);
    view.pitch = Math.max(-1.55, Math.min(1.55, view.pitch));
    view.distance = Math.max(radius * 0.05, Math.min(radius * 30, view.distance));
    const cam = mat4.orbit(view.target, view.distance, view.yaw, view.pitch);
    const far = view.distance + Math.hypot(...[0, 1, 2].map(k => view.target[k] - centre[k])) + radius;  // the far side of the model, wherever it was moved
    const proj = mat4.perspective(FOV, w / Math.max(h, 1), Math.max(far - 2 * radius, radius * 0.004), far);
    seen = { cam, proj };
    gl.viewport(0, 0, w, h);
    gl.clearColor(bg[0], bg[1], bg[2], 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.disable(gl.CULL_FACE);  // generated meshes are often open or inside out: both sides are drawn
    if (splats) { splats.draw(proj, cam, w, h); return cam; }
    gl.enable(gl.DEPTH_TEST);
    gl.useProgram(sh.p);
    gl.uniformMatrix4fv(sh.uProj, false, proj);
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
    /* the splats of the model were turned over: draw them as they are now, seen from the first place */
    turned() { splats?.load(); centre = middle(); Object.assign(view, home()); },
    /* move the point the camera looks at, by a drag of dx, dy pixels */
    pan(dx, dy) {
      const cam = mat4.orbit(view.target, view.distance, view.yaw, view.pitch), k = 2 * Math.tan(FOV / 2) * view.distance / Math.max(canvas.clientHeight, 1);
      for (let i = 0; i < 3; i++) view.target[i] += (-dx * cam.right[i] + dy * cam.up[i]) * k;
    },
    /* the line into the scene under a point of the canvas (in its own CSS pixels) */
    ray(px, py) {
      const cam = mat4.orbit(view.target, view.distance, view.yaw, view.pitch), t = Math.tan(FOV / 2), cw = Math.max(canvas.clientWidth, 1),
        ch = Math.max(canvas.clientHeight, 1);
      const x = (2 * px / cw - 1) * t * cw / ch, y = (1 - 2 * py / ch) * t;
      const d = [0, 1, 2].map(k => cam.forward[k] + cam.right[k] * x + cam.up[k] * y), l = Math.hypot(...d);
      return { origin: cam.eye, dir: d.map(v => v / l) };
    },
    /* where a point of the model is on the canvas, in CSS pixels, as it was last drawn; null behind the camera */
    project(pt) {
      if (!seen) return null;
      const v = seen.cam.view, p = seen.proj;
      const x = v[0] * pt[0] + v[4] * pt[1] + v[8] * pt[2] + v[12], y = v[1] * pt[0] + v[5] * pt[1] + v[9] * pt[2] + v[13], z = v[2] * pt[0] + v[6] * pt[1]
        + v[10] * pt[2] + v[14];
      if (z > -1e-9) return null;
      return [(p[0] * x / -z * 0.5 + 0.5) * canvas.clientWidth, (0.5 - p[5] * y / -z * 0.5) * canvas.clientHeight];
    },
    free() {
      splats?.free();
      for (const p of parts) { for (const b of [p.pos, p.nor, p.uv, p.col, p.idx]) b && gl.deleteBuffer(b); p.tex && gl.deleteTexture(p.tex); }
      gl.getExtension("WEBGL_lose_context")?.loseContext();  // give the memory back now: a browser allows only a few of these at once
    },
  };
}

/* where this browser keeps that its splat files stand on their heads */
const SPLATS_OVER = "hikma.splatsOver";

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
  const canvas = useRef(), over = useRef(), sc = useRef(null),
    state = useRef({ backdrop: "dark", turning: false, raf: 0, measuring: false, points: [], model: null });
  const [load, setLoad] = useState({ part: 0 }), [info, setInfo] = useState(null), [error, setError] = useState(null);
  const [backdrop, setBackdrop] = useState("dark"), [turning, setTurning] = useState(false);
  const [measuring, setMeasuring] = useState(false), [length, setLength] = useState(null), [over2, setOver2] = useState(false);
  const kind = kindOf(name || src);

  /* the two measured points and the line between them, put where the model was just drawn */
  const marks = () => {
    const svg = over.current, s = sc.current, pts = state.current.points;
    if (!svg || !s) return;
    const at = pts.map(p => s.project(p)), [line, ...dots] = svg.children;
    dots.forEach((d, i) => { d.style.display = at[i] ? "" : "none"; if (at[i]) { d.setAttribute("cx", at[i][0]); d.setAttribute("cy", at[i][1]); } });
    line.style.display = at[0] && at[1] ? "" : "none";
    if (at[0] && at[1]) {
      line.setAttribute("x1", at[0][0]); line.setAttribute("y1", at[0][1]); line.setAttribute("x2", at[1][0]);
      line.setAttribute("y2", at[1][1]);
    }
  };

  const paint = () => {  // at most one draw for each screen frame, and none when nothing changed
    const st = state.current;
    if (st.raf || !sc.current) return;
    st.raf = requestAnimationFrame(() => {
      st.raf = 0;
      if (!sc.current) return;
      if (st.turning) sc.current.view.yaw += 0.008;
      sc.current.draw(st.backdrop);
      marks();
      if (st.turning) paint();
    });
  };
  useEffect(() => { state.current.backdrop = backdrop; state.current.turning = turning; paint(); }, [backdrop, turning]);
  const measure = () => {  // set at once, not after the next drawing of the page: the very next press may be a point
    const st = state.current;
    st.measuring = !st.measuring;
    if (!st.measuring) { st.points = []; setLength(null); }
    setMeasuring(st.measuring); paint();
  };

  useEffect(() => {
    const stop = new AbortController(), cv = canvas.current, st = state.current;
    let gone = false;
    st.measuring = false; st.points = []; st.model = null; setMeasuring(false); setLength(null);  // another file: nothing is measured yet
    for (const el of over.current?.children || []) el.style.display = "none";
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
        const model = await readModel(buf, name || src);
        if (gone) return;
        const upside = !!model.splats && !!lsGet(SPLATS_OVER, false);
        if (upside) turnOver(model);
        setOver2(upside);
        sc.current = scene(cv, model);
        st.model = model; st.points = [];
        sizes.observe(cv);
        fit();
        setInfo({ tris: model.tris, points: model.splats?.count, dims: kind === "stl" ? dimensions(model) : null, note: model.note });
        setLoad(null);
        /* a part to print: is it a closed solid? Counted after the first look, so the model shows at once */
        if (kind === "stl" && model.tris <= 4_000_000) setTimeout(() => { if (!gone) setInfo(i => i && { ...i, solid: solidity(model) }); }, 60);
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
    /* in measuring, a press that did not drag marks the point of the surface under it; near a corner, the corner itself */
    const mark = (e) => {
      const s = sc.current, box = cv.getBoundingClientRect(), px = e.clientX - box.left, py = e.clientY - box.top;
      if (!s || !st.model) return;
      const r = s.ray(px, py), hit = pick(st.model, r.origin, r.dir);
      if (!hit) return;
      let point = hit.point, near = 10;
      for (const c of hit.corners) { const at = s.project(c), d = at ? Math.hypot(at[0] - px, at[1] - py) : Infinity; if (d < near) { near = d; point = c; } }
      st.points = st.points.length === 2 ? [point] : [...st.points, point];
      setLength(st.points.length === 2 ? Math.hypot(...[0, 1, 2].map(k => st.points[1][k] - st.points[0][k])) : null);
      paint();
    };
    const down = (e) => {
      try { cv.setPointerCapture(e.pointerId); } catch { /* a pointer the browser no longer knows: the drag still works inside the canvas */ }
      fingers.set(e.pointerId, { x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, move: e.button !== 0 || e.shiftKey });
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
    const up = (e) => {
      const f = fingers.get(e.pointerId);
      if (f && e.type === "pointerup" && st.measuring && fingers.size === 1 && !f.move && Math.hypot(e.clientX - f.x0, e.clientY - f.y0) < 5) mark(e);
      fingers.delete(e.pointerId); last = null;
    };
    const wheel = (e) => {
      if (!sc.current) return; e.preventDefault();
      sc.current.view.distance *= Math.exp((e.deltaMode === 1 ? e.deltaY * 30 : e.deltaY) * 0.0012); paint();
    };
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
    const again = () => { if (st.measuring) return; sc.current?.reset(); paint(); };
    const menu = (e) => e.preventDefault();
    const lost = (e) => { e.preventDefault(); setError("The browser stopped drawing this model. Close it and open it again."); };
    const on = [["pointerdown", down], ["pointermove", move], ["pointerup", up], ["pointercancel", up], ["keydown", key], ["dblclick", again],
      ["contextmenu", menu], ["webglcontextlost", lost]];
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
  /* a splat file that stands on its head. The browser remembers it, since the files of one maker all stand the same way,
     and the Gallery card gets the picture of the model as it stands now */
  const turnIt = () => {
    const s = sc.current, st = state.current;
    if (!s || !st.model?.splats || s.lost()) return;
    turnOver(st.model); s.turned();
    lsSet(SPLATS_OVER, !over2); setOver2(!over2);
    s.draw(st.backdrop);  // the snapshot must be taken in the same step as a draw
    const pic = onPicture && snapshot(canvas.current);
    if (pic) onPicture(pic, true);
  };
  const pct = load ? Math.round(load.part * 100) : 0, solid = info?.solid;
  const sound = solid && solid.closed && !solid.flipped;
  /* the canvas is new for each file: a canvas keeps one drawing context for life, and the last model's was given back */
  return html`<div class=${"m3d " + backdrop + (measuring ? " measuring" : "")}>
    <canvas key=${src} ref=${canvas} tabindex="0" aria-label=${"3D model: " + (name || "")} hidden=${!!error}></canvas>
    <svg class="m3d-over" ref=${over} aria-hidden="true"><line style="display:none" /><circle r="5" style="display:none" />
      <circle r="5" style="display:none" /></svg>
    ${load && !error && html`<div class="m3d-wait" role="status"><${I} n="box" s=${34} />
      <p>${load.reading ? "Reading the model…" : "Loading the model…"}</p>
      ${!load.reading && html`<div class="m3d-bar"><i style=${`width:${pct}%`}></i></div>
        <small class="mono" translate="no">${size ? `${pct}% · ${GB(size)}` : `${pct}%`}</small>`}</div>`}
    ${error && html`<div class="m3d-wait" role="alert"><${I} n="box" s=${34} /><p>${error}</p></div>`}
    ${info && !error && html`<div class="m3d-bar2">
      <span class="m3d-info">${info.points ? html`<span class="mono">${info.points.toLocaleString("en")}</span> points` : html`<span class="mono">
        ${info.tris.toLocaleString("en")}</span> triangles`}
        ${info.dims && html` · <span class="mono" title="Width × depth × height, in the units of the file (usually millimetres)">
        ${info.dims.join(" × ")}</span>`}
        ${solid && html`<span class=${"tag " + (sound ? "ok" : "warn")}>
          ${sound ? "Closed solid" : solid.closed ? "Faces point inwards" : "Not a closed solid"}</span>`}
        ${sound && solid.volume >= 10 && html`<span title="The volume, if the file is in millimetres">
          <span class="mono">${nice(solid.volume / 1000)}</span> cm³</span>`}</span>
      <span class="m3d-hint">${!measuring ? "Drag to turn, scroll or pinch to zoom, right-drag to move" : length != null
        ? html`<span>Distance:</span> <b class="mono">${nice(length)}</b> <span>in the units of the file</span>` : "Click two points on the model"}</span>
      <span class="m3d-acts">
        ${!info.points && html`<button class="btn sm" aria-pressed=${measuring} onClick=${measure}><${I} n="ruler" />Measure</button>`}
${info.points && html`<button class="btn sm" aria-pressed=${over2} title="For a file that stands on its head. This browser remembers it for every splat file."
  onClick=${turnIt}><${I} n="arrow-up" />Turn over</button>`}
        <button class="btn sm" aria-pressed=${turning} onClick=${() => setTurning(t => !t)}><${I} n="refresh-cw" />Turn</button>
        <button class="btn sm" onClick=${() => setBackdrop(b => b === "dark" ? "light" : "dark")}><${I} n=${backdrop === "dark" ? "sun" : "moon"} />
          ${backdrop === "dark" ? "Light background" : "Dark background"}</button>
        <button class="btn sm" onClick=${reset}><${I} n="maximize-2" />Reset view</button></span></div>`}
    ${info?.note && !error && html`<p class="m3d-note">${info.note}</p>`}
    ${solid && !sound && !error && html`<p class="m3d-note">
      ${solid.closed ? html`<span>This part is closed, but some of its faces point inwards.</span>` : html`<span>This part is not a closed solid.</span>`}
      ${solid.open > 0 && html` <span>${solid.open === 1 ? "1 edge is open." : `${solid.open.toLocaleString("en")} edges are open.`}</span>`}
        ${solid.many > 0 && html` <span>
        ${solid.many === 1 ? "1 edge belongs to more than two faces." : `${solid.many.toLocaleString("en")} edges belong to more than two faces.`}</span>`}
      <span> A slicer may repair it, or print it wrongly.</span></p>`}
    ${kind === "stl" && info?.dims && Math.max(...info.dims) < 1 && !error
      && html`<p class="m3d-note">No side of this part is as long as one unit. Slicers read the units as millimetres: check its size before printing.</p>`}
    ${sound && solid.pieces > 1 && !error && html`<p class="m3d-note">${`It is made of ${solid.pieces} separate pieces.`}</p>`}
  </div>`;
}
