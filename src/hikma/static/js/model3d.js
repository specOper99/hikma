/* Hikma dashboard · model3d.js: reading 3D files (GLB, STL) into plain triangle lists.

   No page and no graphics here, so it also runs under Node for its tests (scripts/check-model3d.mjs).
   A model is { meshes, tris, min, max, note }. A mesh is { positions, normals, uvs, colors, indices, color, unlit, image }:
   Float32Arrays of x,y,z (and u,v and r,g,b), a Uint32Array of indices or null, a base colour [r,g,b,a] and, if the
   material has a picture, { bytes, mime }. Node transforms are already applied, and Y is up. */

export class ModelError extends Error {}

/* ---- small matrix helpers (column-major 4x4, as in glTF and WebGL) ---- */
export const mat4 = {
  identity: () => new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]),
  multiply(a, b) {
    const o = new Float32Array(16);
    for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) o[c * 4 + r] = a[r] * b[c * 4] + a[4 + r] * b[c * 4 + 1] + a[8 + r] * b[c * 4 + 2] + a[12 + r] * b[c * 4 + 3];
    return o;
  },
  fromTRS(t = [0, 0, 0], q = [0, 0, 0, 1], s = [1, 1, 1]) {
    const [x, y, z, w] = q, x2 = x + x, y2 = y + y, z2 = z + z;
    const xx = x * x2, xy = x * y2, xz = x * z2, yy = y * y2, yz = y * z2, zz = z * z2, wx = w * x2, wy = w * y2, wz = w * z2;
    return new Float32Array([
      (1 - (yy + zz)) * s[0], (xy + wz) * s[0], (xz - wy) * s[0], 0,
      (xy - wz) * s[1], (1 - (xx + zz)) * s[1], (yz + wx) * s[1], 0,
      (xz + wy) * s[2], (yz - wx) * s[2], (1 - (xx + yy)) * s[2], 0,
      t[0], t[1], t[2], 1]);
  },
  perspective(fovY, aspect, near, far) {
    const f = 1 / Math.tan(fovY / 2), o = new Float32Array(16);
    o[0] = f / aspect; o[5] = f; o[10] = (far + near) / (near - far); o[11] = -1; o[14] = 2 * far * near / (near - far);
    return o;
  },
  /* the camera looks at `target` from `distance` away, turned by yaw (around the up axis) and pitch */
  orbit(target, distance, yaw, pitch) {
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    const eye = [target[0] + distance * cp * sy, target[1] + distance * sp, target[2] + distance * cp * cy];
    const f = [-cp * sy, -sp, -cp * cy], r = [cy, 0, -sy], u = [-sp * sy, cp, -sp * cy];
    const dot = (a) => -(a[0] * eye[0] + a[1] * eye[1] + a[2] * eye[2]);
    return { view: new Float32Array([r[0], u[0], -f[0], 0, r[1], u[1], -f[1], 0, r[2], u[2], -f[2], 0, dot(r), dot(u), -dot(f), 1]), right: r, up: u };
  },
};

function transform(m, positions, normals) {
  const p = positions, n = normals;
  for (let i = 0; i < p.length; i += 3) {
    const x = p[i], y = p[i + 1], z = p[i + 2];
    p[i] = m[0] * x + m[4] * y + m[8] * z + m[12]; p[i + 1] = m[1] * x + m[5] * y + m[9] * z + m[13]; p[i + 2] = m[2] * x + m[6] * y + m[10] * z + m[14];
  }
  if (n) for (let i = 0; i < n.length; i += 3) {  // rotation and even scaling: good enough for lighting, and renormalised
    const x = n[i], y = n[i + 1], z = n[i + 2];
    const a = m[0] * x + m[4] * y + m[8] * z, b = m[1] * x + m[5] * y + m[9] * z, c = m[2] * x + m[6] * y + m[10] * z, l = Math.hypot(a, b, c) || 1;
    n[i] = a / l; n[i + 1] = b / l; n[i + 2] = c / l;
  }
}

/* normals for a mesh that has none: smooth where corners share a vertex, flat where they do not */
export function computeNormals(positions, indices) {
  const n = new Float32Array(positions.length), count = indices ? indices.length : positions.length / 3;
  for (let i = 0; i + 2 < count; i += 3) {
    const a = (indices ? indices[i] : i) * 3, b = (indices ? indices[i + 1] : i + 1) * 3, c = (indices ? indices[i + 2] : i + 2) * 3;
    const ux = positions[b] - positions[a], uy = positions[b + 1] - positions[a + 1], uz = positions[b + 2] - positions[a + 2];
    const vx = positions[c] - positions[a], vy = positions[c + 1] - positions[a + 1], vz = positions[c + 2] - positions[a + 2];
    const x = uy * vz - uz * vy, y = uz * vx - ux * vz, z = ux * vy - uy * vx;  // length = twice the area: big faces count more
    for (const k of [a, b, c]) { n[k] += x; n[k + 1] += y; n[k + 2] += z; }
  }
  for (let i = 0; i < n.length; i += 3) { const l = Math.hypot(n[i], n[i + 1], n[i + 2]) || 1; n[i] /= l; n[i + 1] /= l; n[i + 2] /= l; }
  return n;
}

function finish(meshes, note) {
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  let tris = 0;
  for (const m of meshes) {
    tris += (m.indices ? m.indices.length : m.positions.length / 3) / 3;
    for (let i = 0; i < m.positions.length; i += 3) for (let k = 0; k < 3; k++) {
      const v = m.positions[i + k];
      if (v < min[k]) min[k] = v;
      if (v > max[k]) max[k] = v;
    }
  }
  if (!tris || !Number.isFinite(min[0])) throw new ModelError("This file has no surface to show.");
  return { meshes, tris: Math.floor(tris), min, max, note: note || null };
}

/* ---- GLB (binary glTF 2.0) ---- */
const SIZES = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 };
const TYPES = { 5120: [Int8Array, 127], 5121: [Uint8Array, 255], 5122: [Int16Array, 32767], 5123: [Uint16Array, 65535], 5125: [Uint32Array, 1], 5126: [Float32Array, 1] };
const CANNOT = { KHR_draco_mesh_compression: "Draco", EXT_meshopt_compression: "meshopt" };

export function parseGLB(buf) {
  const dv = new DataView(buf);
  if (buf.byteLength < 20 || dv.getUint32(0, true) !== 0x46546c67) throw new ModelError("This is not a GLB file.");
  if (dv.getUint32(4, true) !== 2) throw new ModelError("This GLB file is of a version this viewer does not read.");
  let json = null, bin = null;
  for (let at = 12; at + 8 <= buf.byteLength;) {
    const len = dv.getUint32(at, true), type = dv.getUint32(at + 4, true);
    if (type === 0x4e4f534a) json = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, at + 8, len)));
    else if (type === 0x004e4942 && !bin) bin = { at: at + 8, len };
    at += 8 + len;
  }
  if (!json) throw new ModelError("This GLB file is damaged: it has no description of its contents.");
  const packed = (json.extensionsRequired || []).find(e => CANNOT[e]);
  if (packed) throw new ModelError(`This file's geometry is packed with ${CANNOT[packed]}, which this viewer does not read. Download it to open it in another program.`);

  const view = (i) => {
    const v = (json.bufferViews || [])[i];
    if (!v || !bin || (v.buffer || 0) !== 0) throw new ModelError("This GLB file keeps its data in other files, which this viewer does not read.");
    return { at: bin.at + (v.byteOffset || 0), len: v.byteLength, stride: v.byteStride || 0 };
  };
  /* an accessor as floats (float = true: for positions, normals, colours, texture coordinates) or as it is (indices) */
  const read = (i, float) => {
    const a = json.accessors[i];
    if (a.sparse || a.bufferView == null) throw new ModelError("This file stores its geometry in a way this viewer does not read.");
    const [T, top] = TYPES[a.componentType] || [], n = SIZES[a.type];
    if (!T || !n) throw new ModelError("This file stores its geometry in a way this viewer does not read.");
    const v = view(a.bufferView), step = v.stride || T.BYTES_PER_ELEMENT * n, at = v.at + (a.byteOffset || 0);
    let src;
    if (step === T.BYTES_PER_ELEMENT * n && at % T.BYTES_PER_ELEMENT === 0) src = new T(buf, at, a.count * n);
    else {  // interleaved or not aligned: copy value by value
      src = new T(a.count * n);
      const get = { 5120: "getInt8", 5121: "getUint8", 5122: "getInt16", 5123: "getUint16", 5125: "getUint32", 5126: "getFloat32" }[a.componentType];
      for (let k = 0; k < a.count; k++) for (let c = 0; c < n; c++) src[k * n + c] = dv[get](at + k * step + c * T.BYTES_PER_ELEMENT, true);
    }
    if (!float) return { data: src, n };
    const out = new Float32Array(src.length);
    if (T === Float32Array || !a.normalized) out.set(src);
    else for (let k = 0; k < src.length; k++) out[k] = Math.max(src[k] / top, -1);
    return { data: out, n };
  };
  const picture = (texInfo) => {
    const tex = texInfo && (json.textures || [])[texInfo.index];
    if (!tex) return null;
    const img = (json.images || [])[tex.extensions?.EXT_texture_webp?.source ?? tex.source];
    if (!img || img.bufferView == null) return null;  // a picture in another file: show the plain colour
    const v = view(img.bufferView);
    return { bytes: new Uint8Array(buf, v.at, v.len), mime: img.mimeType || "image/png" };
  };

  const meshes = [];
  let skipped = 0;
  const addMesh = (mesh, world) => {
    for (const pr of mesh.primitives || []) {
      if ((pr.mode ?? 4) !== 4 || pr.attributes?.POSITION == null) { skipped++; continue; }
      if (pr.extensions && Object.keys(pr.extensions).some(e => CANNOT[e])) throw new ModelError("This file's geometry is packed in a way this viewer does not read. Download it to open it in another program.");
      const positions = new Float32Array(read(pr.attributes.POSITION, true).data);  // a copy: the transform below changes it
      const indices = pr.indices != null ? Uint32Array.from(read(pr.indices, false).data) : null;
      let normals = pr.attributes.NORMAL != null ? new Float32Array(read(pr.attributes.NORMAL, true).data) : null;
      const uvs = pr.attributes.TEXCOORD_0 != null ? read(pr.attributes.TEXCOORD_0, true).data : null;
      let colors = null;
      if (pr.attributes.COLOR_0 != null) {
        const c = read(pr.attributes.COLOR_0, true);
        colors = c.n === 3 ? c.data : Float32Array.from({ length: c.data.length / 4 * 3 }, (_, k) => c.data[(k / 3 | 0) * 4 + k % 3]);
      }
      transform(world, positions, normals);
      if (!normals) normals = computeNormals(positions, indices);
      const mat = (json.materials || [])[pr.material] || {}, pbr = mat.pbrMetallicRoughness || {};
      meshes.push({ positions, normals, uvs, colors, indices, color: pbr.baseColorFactor || [0.5, 0.51, 0.53, 1],
        unlit: !!mat.extensions?.KHR_materials_unlit, image: uvs ? picture(pbr.baseColorTexture) : null });
    }
  };
  const nodes = json.nodes || [], seen = new Set();
  const walk = (i, parent) => {
    const node = nodes[i];
    if (!node || seen.has(i)) return;  // a damaged file may point a node at itself
    seen.add(i);
    const world = mat4.multiply(parent, node.matrix ? Float32Array.from(node.matrix) : mat4.fromTRS(node.translation, node.rotation, node.scale));
    if (node.mesh != null && json.meshes?.[node.mesh]) addMesh(json.meshes[node.mesh], world);
    for (const c of node.children || []) walk(c, world);
  };
  const scene = (json.scenes || [])[json.scene || 0];
  for (const root of scene ? scene.nodes || [] : nodes.map((_, i) => i)) walk(root, mat4.identity());
  return finish(meshes, skipped ? "Lines and points in this file are not shown." : null);
}

/* ---- STL (binary or text). No colours; units are millimetres by convention; Z is up, so it is turned to Y up ---- */
export function parseSTL(buf) {
  const dv = new DataView(buf);
  let positions;
  const count = buf.byteLength >= 84 ? dv.getUint32(80, true) : 0;
  if (count && 84 + count * 50 === buf.byteLength) {  // binary: the size says so, whatever the first bytes are
    positions = new Float32Array(count * 9);
    for (let t = 0; t < count; t++) for (let k = 0; k < 9; k++) positions[t * 9 + k] = dv.getFloat32(84 + t * 50 + 12 + k * 4, true);
  } else {
    const text = new TextDecoder().decode(buf);
    if (!/^\s*solid/.test(text)) throw new ModelError("This is not an STL file.");
    const nums = [];
    for (const m of text.matchAll(/vertex\s+(\S+)\s+(\S+)\s+(\S+)/g)) nums.push(+m[1], +m[2], +m[3]);
    positions = Float32Array.from(nums.slice(0, nums.length - nums.length % 9));
  }
  if (positions.some(v => !Number.isFinite(v))) throw new ModelError("This STL file is damaged.");
  for (let i = 0; i < positions.length; i += 3) { const y = positions[i + 1]; positions[i + 1] = positions[i + 2]; positions[i + 2] = -y; }
  return finish([{ positions, normals: computeNormals(positions, null), uvs: null, colors: null, indices: null, color: [0.5, 0.51, 0.53, 1], unlit: false, image: null }]);
}

export const kindOf = (name) => /\.stl$/i.test(name) ? "stl" : /\.glb$/i.test(name) ? "glb" : null;
export function parseModel(buf, name) {
  const kind = kindOf(name);
  if (!kind) throw new ModelError("This kind of 3D file cannot be shown here. Download it to open it in another program.");
  return kind === "stl" ? parseSTL(buf) : parseGLB(buf);
}

/* width, depth and height as the model stands (Y is up), rounded for people */
export function dimensions(model) {
  const d = [model.max[0] - model.min[0], model.max[2] - model.min[2], model.max[1] - model.min[1]];
  return d.map(v => v >= 100 ? Math.round(v) : v >= 10 ? Math.round(v * 10) / 10 : Math.round(v * 100) / 100);
}
