#!/usr/bin/env node
/* Checks the 3D file reader (src/hikma/static/js/model3d.js) on files built here and on the demo's two models.
   Usage: node scripts/check-model3d.mjs */
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const { ModelError, computeNormals, dimensions, kindOf, mat4, parseGLB, parseModel, parseSTL } = await import(join(ROOT, "src/hikma/static/js/model3d.js"));

/* a GLB from a description and its binary part */
function glb(doc, bin = new Uint8Array(0)) {
  let text = new TextEncoder().encode(JSON.stringify(doc));
  const pad = (a, fill) => { const o = new Uint8Array(a.length + (4 - a.length % 4) % 4).fill(fill); o.set(a); return o; };
  text = pad(text, 32); bin = pad(bin, 0);
  const out = new Uint8Array(12 + 8 + text.length + (bin.length ? 8 + bin.length : 0)), dv = new DataView(out.buffer);
  dv.setUint32(0, 0x46546c67, true); dv.setUint32(4, 2, true); dv.setUint32(8, out.length, true);
  dv.setUint32(12, text.length, true); dv.setUint32(16, 0x4e4f534a, true); out.set(text, 20);
  if (bin.length) { dv.setUint32(20 + text.length, bin.length, true); dv.setUint32(24 + text.length, 0x004e4942, true); out.set(bin, 28 + text.length); }
  return out.buffer;
}
const bytes = (...arrays) => { const o = new Uint8Array(arrays.reduce((n, a) => n + a.byteLength, 0)); let at = 0; for (const a of arrays) { o.set(new Uint8Array(a.buffer, a.byteOffset, a.byteLength), at); at += a.byteLength; } return o; };
const near = (a, b, why) => assert.ok(a.length === b.length && [...a].every((v, i) => Math.abs(v - b[i]) < 1e-5), `${why}: ${[...a]} is not ${b}`);
const tests = [];
const test = (name, fn) => tests.push([name, fn]);

/* one triangle in the XY plane, facing +Z */
const TRI = new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]);
const triDoc = (more = {}) => ({
  asset: { version: "2.0" }, scenes: [{ nodes: [0] }], nodes: [{ mesh: 0 }],
  meshes: [{ primitives: [{ attributes: { POSITION: 0 }, indices: 1, material: 0 }] }],
  materials: [{ pbrMetallicRoughness: { baseColorFactor: [1, 0.5, 0.25, 1] } }],
  buffers: [{ byteLength: 42 }],
  bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: 36 }, { buffer: 0, byteOffset: 36, byteLength: 6 }],
  accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: "VEC3" }, { bufferView: 1, componentType: 5123, count: 3, type: "SCALAR" }],
  ...more,
});
const triBin = () => bytes(TRI, new Uint16Array([0, 1, 2]));

test("a GLB triangle is read with its colour, and gets a normal when it has none", () => {
  const m = parseGLB(glb(triDoc(), triBin()));
  assert.equal(m.tris, 1); assert.equal(m.meshes.length, 1);
  near(m.meshes[0].positions, [...TRI], "positions");
  near(m.meshes[0].normals, [0, 0, 1, 0, 0, 1, 0, 0, 1], "normals");
  assert.deepEqual([...m.meshes[0].indices], [0, 1, 2]);
  assert.ok(m.meshes[0].indices instanceof Uint32Array);
  assert.deepEqual(m.meshes[0].color, [1, 0.5, 0.25, 1]);
  assert.deepEqual([m.min, m.max], [[0, 0, 0], [1, 1, 0]]);
  assert.equal(m.meshes[0].unlit, false); assert.equal(m.meshes[0].image, null); assert.equal(m.note, null);
});

test("where a node puts its mesh is applied, parents first", () => {
  const doc = triDoc({ scenes: [{ nodes: [1] }], nodes: [{ mesh: 0, rotation: [0, 0, Math.SQRT1_2, Math.SQRT1_2] }, { children: [0], translation: [10, 0, 0], scale: [2, 2, 2] }] });
  const m = parseGLB(glb(doc, triBin()));  // turned a quarter around Z, then doubled, then moved 10 along X
  near(m.meshes[0].positions, [10, 0, 0, 10, 2, 0, 8, 0, 0], "positions");
  near(m.meshes[0].normals.slice(0, 3), [0, 0, 1], "normal");
  const viaMatrix = parseGLB(glb(triDoc({ nodes: [{ mesh: 0, matrix: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 5, 6, 7, 1] }] }), triBin()));
  near(viaMatrix.meshes[0].positions.slice(0, 3), [5, 6, 7], "matrix");
});

test("colours at the corners, packed numbers and interleaved data are read", () => {
  // one view holding position (3 floats) and colour (4 bytes, normalised) for each corner: a stride of 16
  const inter = new DataView(new ArrayBuffer(48));
  for (let i = 0; i < 3; i++) {
    for (let k = 0; k < 3; k++) inter.setFloat32(i * 16 + k * 4, TRI[i * 3 + k], true);
    [255, 0, 51, 255].forEach((v, k) => inter.setUint8(i * 16 + 12 + k, v));
  }
  const doc = triDoc({
    meshes: [{ primitives: [{ attributes: { POSITION: 0, COLOR_0: 1 }, material: 0 }] }],
    materials: [{ extensions: { KHR_materials_unlit: {} } }], extensionsUsed: ["KHR_materials_unlit"],
    buffers: [{ byteLength: 48 }], bufferViews: [{ buffer: 0, byteLength: 48, byteStride: 16 }],
    accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: "VEC3" }, { bufferView: 0, byteOffset: 12, componentType: 5121, normalized: true, count: 3, type: "VEC4" }],
  });
  const m = parseGLB(glb(doc, new Uint8Array(inter.buffer))).meshes[0];
  near(m.positions, [...TRI], "positions");
  near(m.colors, [1, 0, 0.2, 1, 0, 0.2, 1, 0, 0.2], "colours without their alpha");
  assert.equal(m.indices, null); assert.equal(m.unlit, true);
  assert.deepEqual(m.color, [0.5, 0.51, 0.53, 1]);  // no colour of its own: a neutral grey
});

test("the picture of a material comes with its kind, also a WebP one", () => {
  const png = new Uint8Array([137, 80, 78, 71, 1, 2, 3, 4]);
  const doc = triDoc({
    meshes: [{ primitives: [{ attributes: { POSITION: 0, TEXCOORD_0: 2 }, indices: 1, material: 0 }] }],
    materials: [{ pbrMetallicRoughness: { baseColorTexture: { index: 0 } } }],
    textures: [{ source: 0 }], images: [{ bufferView: 3, mimeType: "image/png" }],
    buffers: [{ byteLength: 76 }],
    bufferViews: [{ buffer: 0, byteOffset: 0, byteLength: 36 }, { buffer: 0, byteOffset: 36, byteLength: 6 }, { buffer: 0, byteOffset: 44, byteLength: 24 }, { buffer: 0, byteOffset: 68, byteLength: 8 }],
    accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: "VEC3" }, { bufferView: 1, componentType: 5123, count: 3, type: "SCALAR" }, { bufferView: 2, componentType: 5126, count: 3, type: "VEC2" }],
  });
  const bin = bytes(TRI, new Uint16Array([0, 1, 2, 0]), new Float32Array([0, 0, 1, 0, 0, 1]), png);
  const m = parseGLB(glb(doc, bin)).meshes[0];
  assert.deepEqual([...m.image.bytes], [...png]); assert.equal(m.image.mime, "image/png");
  near(m.uvs, [0, 0, 1, 0, 0, 1], "texture coordinates");
  doc.textures = [{ extensions: { EXT_texture_webp: { source: 0 } } }]; doc.images[0].mimeType = "image/webp"; doc.extensionsRequired = ["EXT_texture_webp"];
  assert.equal(parseGLB(glb(doc, bin)).meshes[0].image.mime, "image/webp");
});

test("what cannot be shown is said in words", () => {
  const says = (buf, re) => assert.throws(() => parseGLB(buf), (e) => e instanceof ModelError && re.test(e.message));
  says(new TextEncoder().encode("this is not a model at all").buffer, /not a GLB/);
  says(glb(triDoc({ extensionsRequired: ["KHR_draco_mesh_compression"] }), triBin()), /Draco/);
  says(glb(triDoc({ extensionsRequired: ["EXT_meshopt_compression"] }), triBin()), /meshopt/);
  says(glb(triDoc()), /other files/);  // no binary part
  says(glb(triDoc({ meshes: [{ primitives: [{ attributes: { POSITION: 0 }, mode: 1 }] }] }), triBin()), /no surface/);
  says(glb({ asset: { version: "2.0" } }), /no surface/);
  const mixed = triDoc({ meshes: [{ primitives: [{ attributes: { POSITION: 0 }, indices: 1 }, { attributes: { POSITION: 0 }, mode: 0 }] }] });
  assert.match(parseGLB(glb(mixed, triBin())).note, /Lines and points/);
  assert.throws(() => parseModel(new ArrayBuffer(8), "splat.spz"), ModelError);
});

test("an STL file is read in both its forms and stood upright", () => {
  const bin = new DataView(new ArrayBuffer(84 + 50));
  bin.setUint32(80, 1, true);
  [0, 0, 0, 10, 0, 0, 0, 20, 0].forEach((v, i) => bin.setFloat32(84 + 12 + i * 4, v, true));  // flat on the table (Z is up in STL)
  const a = parseSTL(bin.buffer);
  assert.equal(a.tris, 1);
  near(a.meshes[0].positions, [0, 0, 0, 10, 0, 0, 0, 0, -20], "positions with Y up");
  near(a.meshes[0].normals.slice(0, 3), [0, 1, 0], "it faces up");
  const text = "solid part\n facet normal 0 0 1\n  outer loop\n   vertex 0 0 0\n   vertex 1e1 0 0\n   vertex 0 2.0e+1 0\n  endloop\n endfacet\nendsolid part\n";
  const b = parseSTL(new TextEncoder().encode(text).buffer);
  near(b.meshes[0].positions, [...a.meshes[0].positions], "the text form gives the same");
  assert.deepEqual(dimensions(a), [10, 20, 0]);
  assert.throws(() => parseSTL(new TextEncoder().encode("hello").buffer), ModelError);
  // a binary file whose first bytes say "solid" is still binary
  new Uint8Array(bin.buffer).set(new TextEncoder().encode("solid"), 0);
  assert.equal(parseSTL(bin.buffer).tris, 1);
});

test("normals are smooth where corners are shared and flat where they are not", () => {
  const roof = new Float32Array([0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 1, 0]);  // two faces sharing the edge from corner 0 to corner 1
  const n = computeNormals(roof, new Uint32Array([0, 2, 1, 0, 1, 3]));
  near(n.slice(0, 3), [0, Math.SQRT1_2, Math.SQRT1_2], "shared corner");
  near(n.slice(6, 9), [0, 1, 0], "own corner");
});

test("the camera's sums are right", () => {
  near(mat4.multiply(mat4.fromTRS([1, 2, 3]), mat4.fromTRS([0, 0, 0], [0, 0, 0, 1], [2, 2, 2])), [2, 0, 0, 0, 0, 2, 0, 0, 0, 0, 2, 0, 1, 2, 3, 1], "move times scale");
  const cam = mat4.orbit([0, 0, 0], 5, 0, 0);  // straight on, from +Z
  near(cam.view, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, -5, 1], "view");
  near(cam.right, [1, 0, 0], "right"); near(cam.up, [0, 1, 0], "up");
  const side = mat4.orbit([1, 0, 0], 2, Math.PI / 2, 0).view;  // from +X: the target lands 2 in front of the eye
  near([side[0] * 1 + side[12], side[1] * 1 + side[13], side[2] * 1 + side[14]], [0, 0, -2], "target in view");
  assert.equal(kindOf("a/B.GLB"), "glb"); assert.equal(kindOf("part.stl"), "stl"); assert.equal(kindOf("x.obj"), null);
});

test("the demo's two models can be read", () => {
  const code = "import sys, base64, json; sys.path.insert(0, 'src'); from hikma import demo; print(json.dumps({n: base64.b64encode(demo.model_file(n)).decode() for n in demo.MODELS_3D}))";
  const files = JSON.parse(execFileSync("python3", ["-c", code], { cwd: ROOT, maxBuffer: 1 << 26 }).toString());
  for (const [name, b64] of Object.entries(files)) {
    const raw = Buffer.from(b64, "base64"), m = parseModel(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength), name);
    assert.ok(m.tris > 20, `${name} has ${m.tris} triangles`);
    assert.ok(m.meshes.every(x => x.normals.length === x.positions.length && x.normals.every(Number.isFinite)), name);
    if (name.endsWith(".stl")) assert.deepEqual(dimensions(m), [60, 40, 50]);
    else assert.ok(m.meshes[0].colors && Math.abs(m.min[1] + 0.6) < 1e-6, "the vase has colours and stands where its node puts it");
  }
});

let failed = 0;
for (const [name, fn] of tests) {
  try { fn(); } catch (e) { failed++; console.error(`FAILED: ${name}\n  ${String(e.message).split("\n").join("\n  ")}`); }
}
if (failed) { console.error(`${failed} of ${tests.length} checks of the 3D reader failed`); process.exit(1); }
console.log(`${tests.length} checks of the 3D reader pass`);
