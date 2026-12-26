#!/usr/bin/env node
/* Checks the 3D file reader (src/hikma/static/js/model3d.js) on files built here and on the demo's two models.
   Usage: node scripts/check-model3d.mjs */
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { gzipSync } from "node:zlib";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const { ModelError, SPLATS_MOST, computeNormals, dimensions, kindOf, mat4, nice, parseGLB, parseModel, parseSPZ, parseSTL, pick, readModel, solidity, splatOrder, turnOver } = await import(join(ROOT, "src/hikma/static/js/model3d.js"));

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
  assert.equal(kindOf("a/B.GLB"), "glb"); assert.equal(kindOf("part.stl"), "stl"); assert.equal(kindOf("x.obj"), null); assert.equal(kindOf("idol.SPZ"), "spz");
  const from = mat4.orbit([0, 0, 0], 5, 0, 0);
  near(from.eye, [0, 0, 5], "where the eye is"); near(from.forward, [0, 0, -1], "where it looks");
});

/* a splat file as it is before gzip: version 2 keeps a turn in three bytes, version 3 in four */
function spz(version, splats, { frac = 12, sh = 0, count = splats.length } = {}) {
  const n = splats.length, turn = version >= 3 ? 4 : 3, out = new Uint8Array(16 + n * (9 + 1 + 3 + 3 + turn)), dv = new DataView(out.buffer);
  dv.setUint32(0, 0x5053474e, true); dv.setUint32(4, version, true); dv.setUint32(8, count, true); out[12] = sh; out[13] = frac;
  const P = 16, A = P + n * 9, C = A + n, S = C + n * 3, R = S + n * 3;
  splats.forEach((g, i) => {
    g.at.forEach((v, c) => { const x = Math.round(v * (1 << frac)) & 0xffffff; out.set([x & 255, x >> 8 & 255, x >> 16 & 255], P + i * 9 + c * 3); });
    out[A + i] = g.alpha;
    g.rgb.forEach((v, c) => { out[C + i * 3 + c] = Math.round((((v - 0.5) / 0.282095) * 0.15 + 0.5) * 255); });
    g.size.forEach((v, c) => { out[S + i * 3 + c] = Math.round((Math.log(v) + 10) * 16); });
    const q = g.turn || [0, 0, 0, 1];
    if (turn === 3) q.slice(0, 3).forEach((v, c) => { out[R + i * 3 + c] = Math.round(v * 127.5 + 127.5); });
    else {  // the largest part is left out and named in the top two bits
      const largest = q.reduce((b, v, k) => Math.abs(v) > Math.abs(q[b]) ? k : b, 0), flip = q[largest] < 0;
      let comp = largest;
      for (let k = 0; k < 4; k++) if (k !== largest) comp = comp * 1024 + ((q[k] < 0) !== flip ? 512 : 0) + Math.round(511 * Math.abs(q[k]) / Math.SQRT1_2);
      dv.setUint32(R + i * 4, comp >>> 0, true);
    }
  });
  return out;
}
const QUARTER_Z = [0, 0, Math.SQRT1_2, Math.SQRT1_2];  // a quarter turn around Z: what was along X lies along Y
const TWO = [{ at: [0.5, -0.25, 1], alpha: 200, rgb: [1, 0.5, 0], size: [0.1, 0.01, 0.01] }, { at: [-1, 0, -2], alpha: 51, rgb: [0.2, 0.2, 0.9], size: [0.1, 0.01, 0.01], turn: QUARTER_Z }];

test("a splat file is read: places, colours, opacity and each blob's shape", () => {
  for (const version of [2, 3]) {
    const m = parseSPZ(spz(version, TWO)), s = m.splats;
    assert.equal(s.count, 2); assert.equal(m.tris, 0); assert.deepEqual(m.meshes, []);
    near(s.positions, [0.5, -0.25, 1, -1, 0, -2], `places (version ${version})`);
    assert.deepEqual([...s.colors].map((v, i) => i % 4 === 3 ? v : Math.round(v / 8)), [32, 16, 0, 200, 6, 6, 29, 51], "colours, in eighths");
    const close = (a, b, why) => assert.ok(a.every((v, i) => Math.abs(v - b[i]) < 3e-4), `${why}: ${a} is not ${b}`);
    close([...s.cov.slice(0, 6)], [0.01, 0, 0, 1e-4, 0, 1e-4], `long along X (version ${version})`);
    close([...s.cov.slice(6, 12)], [1e-4, 0, 0, 0.01, 0, 1e-4], `turned: long along Y (version ${version})`);
    assert.ok(m.min[0] >= -1 && m.max[0] <= 0.5 && m.min[2] >= -2 && m.max[2] <= 1);
  }
  const big = spz(2, [{ at: [-300.5, 0, 0], alpha: 255, rgb: [0.5, 0.5, 0.5], size: [1, 1, 1] }], { frac: 8 });
  near(parseSPZ(big).splats.positions, [-300.5, 0, 0], "a negative place with fewer fraction bits");
});

test("a splat file that stands on its head is turned over, and back", () => {
  const EIGHTH_Z = [0, 0, Math.sin(Math.PI / 8), Math.cos(Math.PI / 8)];  // long along the line x = y
  const m = parseSPZ(spz(3, [{ at: [0.5, -0.25, 1], alpha: 200, rgb: [1, 0.5, 0], size: [0.1, 0.01, 0.01], turn: EIGHTH_Z }, { at: [-1, 2, -2], alpha: 51, rgb: [0.2, 0.2, 0.9], size: [0.1, 0.01, 0.01] }]));
  const before = { positions: [...m.splats.positions], cov: [...m.splats.cov], min: [...m.min], max: [...m.max] };
  assert.ok(before.cov[1] > 0.004, "the first blob leans towards +x +y");
  assert.equal(turnOver(m), m);
  near(m.splats.positions, [0.5, 0.25, -1, -1, -2, 2], "half a turn about x: what was above is below, what was in front is behind");
  assert.ok(Math.abs(m.splats.cov[1] + before.cov[1]) < 1e-9 && m.splats.cov[0] === before.cov[0] && m.splats.cov[3] === before.cov[3], "the blob turned with its place: it leans towards +x -y now");
  near([m.min[1], m.max[1], m.min[2], m.max[2]], [-before.max[1], -before.min[1], -before.max[2], -before.min[2]], "the box around it turned too");
  assert.equal(m.min[0], before.min[0]);
  turnOver(m);
  near(m.splats.positions, before.positions, "a second turn puts it back"); near(m.splats.cov, before.cov, "and its blobs"); near([...m.min, ...m.max], [...before.min, ...before.max], "and its box");
  const mesh = { meshes: [{}], min: [0, 0, 0], max: [1, 2, 3] };
  assert.deepEqual(turnOver(mesh).max, [1, 2, 3], "a mesh is left as it is");
});

test("a splat file that cannot be shown says why", () => {
  const says = (bytes, re) => assert.throws(() => parseSPZ(bytes), (e) => e instanceof ModelError && re.test(e.message));
  says(new Uint8Array(40), /not a splat file/);
  says(spz(1, TWO), /version 1/); says(spz(4, TWO), /version 4/);
  says(spz(2, TWO).slice(0, 40), /ends too early/);
  says(spz(2, TWO, { sh: 1 }), /ends too early/);  // says it has more colour detail than its length holds
  says(spz(2, TWO, { sh: 9 }), /damaged/);
  says(spz(2, [], { count: 0 }), /no surface/);
  says(spz(2, TWO, { count: SPLATS_MOST + 1 }), /more points/);
});

test("a packed splat file is unpacked first, and one that is not gzip is refused in words", async () => {
  const packed = gzipSync(spz(2, TWO)), buf = packed.buffer.slice(packed.byteOffset, packed.byteOffset + packed.byteLength);
  assert.equal((await readModel(buf, "idol.spz")).splats.count, 2);
  await assert.rejects(readModel(new TextEncoder().encode("not gzip at all").buffer, "idol.spz"), (e) => e instanceof ModelError && /not a splat file/.test(e.message));
  assert.equal((await readModel(new TextEncoder().encode("solid a\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendsolid").buffer, "a.stl")).tris, 1);
});

test("splats are drawn from the farthest to the nearest", () => {
  const at = new Float32Array([0, 0, 5, 0, 0, -5, 0, 0, 0, 3, 0, 1]);
  assert.deepEqual([...splatOrder(at, [0, 0, -1])], [1, 2, 3, 0]);  // looking down -Z: the one at z = -5 is the farthest
  assert.deepEqual([...splatOrder(at, [0, 0, 1])], [0, 3, 2, 1]);
  assert.deepEqual([...splatOrder(at, [1, 0, 0])].slice(0, 1), [3]);
  assert.deepEqual([...splatOrder(new Float32Array([1, 1, 1, 1, 1, 1]), [0, 1, 0])], [0, 1]);  // all at one depth
});

/* a pyramid of four faces, each seen from outside going round to the left */
const PYRAMID = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]];
const FACES = [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]];
const solid = (faces, corners = PYRAMID) => ({ meshes: [{ positions: Float32Array.from(faces.flatMap(f => f.flatMap(i => corners[i]))), indices: null }] });

test("a closed solid is told from an open, a doubled and an inside-out one", () => {
  const whole = solidity(solid(FACES));
  assert.deepEqual({ ...whole, volume: null }, { triangles: 4, open: 0, many: 0, flipped: 0, flat: 0, pieces: 1, closed: true, volume: null });
  assert.ok(Math.abs(whole.volume - 1 / 6) < 1e-6, `volume ${whole.volume}`);
  const open = solidity(solid(FACES.slice(0, 3)));
  assert.deepEqual([open.closed, open.open, open.volume], [false, 3, null]);
  const turned = solidity(solid([[0, 1, 2], ...FACES.slice(1)]));  // one face the wrong way round
  assert.deepEqual([turned.closed, turned.flipped, turned.volume], [true, 3, null]);
  const fin = solidity(solid([...FACES, [0, 1, 4]], [...PYRAMID, [0, 0, -1]]));  // a loose face on one edge
  assert.deepEqual([fin.closed, fin.many, fin.open], [false, 1, 2]);
  const two = solidity(solid([...FACES, ...FACES.map(f => f.map(i => i + 4))], [...PYRAMID, ...PYRAMID.map(([x, y, z]) => [x + 5, y, z])]));
  assert.deepEqual([two.closed, two.pieces], [true, 2]);
  assert.ok(Math.abs(two.volume - 2 / 6) < 1e-6);
  const sliver = solidity(solid([...FACES, [0, 0, 1]]));  // a face with two corners at one place adds nothing
  assert.deepEqual([sliver.closed, sliver.flat], [true, 1]);
  /* the same solid with an index list, as a GLB has it, and with a minus zero where the other face has zero */
  const indexed = { meshes: [{ positions: Float32Array.from([...PYRAMID.flat().map(v => v === 0 ? -0 : v), ...PYRAMID.flat()]), indices: Uint32Array.from([0, 2, 1, 4, 5, 7, 0, 3, 6, 1, 2, 3]) }] };
  assert.deepEqual([solidity(indexed).closed, solidity(indexed).open], [true, 0]);
  assert.equal(solidity({ meshes: [] }).closed, false);
});

test("a line into the scene finds the nearest face and its corners", () => {
  const m = solid(FACES);
  const hit = pick(m, [0.2, 0.2, 5], [0, 0, -1]);  // straight down on the sloping face x + y + z = 1
  near(hit.point, [0.2, 0.2, 0.6], "point"); assert.ok(Math.abs(hit.t - 4.4) < 1e-6);
  assert.equal(hit.corners.length, 3);
  assert.ok(hit.corners.every(c => PYRAMID.slice(1).some(p => String(p) === String(c))), "the corners of the sloping face");
  near(pick(m, [0.2, 0.2, -5], [0, 0, 1]).point, [0.2, 0.2, 0], "from below: the floor first");
  assert.equal(pick(m, [3, 3, 5], [0, 0, -1]), null);
  assert.equal(pick(m, [0.2, 0.2, 5], [0, 0, 1]), null);  // it lies behind
  assert.deepEqual([nice(123.456), nice(12.3456), nice(1.23456)], [123, 12.3, 1.23]);
  assert.deepEqual([nice(0.0799), nice(0.00423), nice(0.5), nice(0)], [0.08, 0.0042, 0.5, 0]);  // a file in metres still shows its sizes
});

test("the demo's three models can be read", async () => {
  const code = "import sys, base64, json; sys.path.insert(0, 'src'); from hikma import demo; print(json.dumps({n: base64.b64encode(demo.model_file(n)).decode() for n in demo.MODELS_3D}))";
  const files = JSON.parse(execFileSync("python3", ["-c", code], { cwd: ROOT, maxBuffer: 1 << 26 }).toString());
  for (const [name, b64] of Object.entries(files)) {
    const raw = Buffer.from(b64, "base64"), m = await readModel(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength), name);
    if (name.endsWith(".spz")) {
      assert.equal(m.splats.count, 7900);
      assert.ok(m.max[1] > 0.3 && m.min[1] < -0.3 && m.splats.colors[0] > m.splats.colors[2], "the pomegranate stands upright and is red");
      continue;
    }
    assert.ok(m.tris >= 20, `${name} has ${m.tris} triangles`);
    assert.ok(m.meshes.every(x => x.normals.length === x.positions.length && x.normals.every(Number.isFinite)), name);
    if (name.endsWith(".stl")) {
      assert.deepEqual(dimensions(m), [60, 40, 50]);
      const s = solidity(m);  // a part to print: one closed solid of 25.5 cm³
      assert.deepEqual([s.closed, s.open, s.many, s.flipped, s.pieces, Math.round(s.volume)], [true, 0, 0, 0, 1, 25500]);
    } else assert.ok(m.meshes[0].colors && Math.abs(m.min[1] + 0.6) < 1e-6, "the vase has colours and stands where its node puts it");
  }
});

let failed = 0;
for (const [name, fn] of tests) {
  try { await fn(); } catch (e) { failed++; console.error(`FAILED: ${name}\n  ${String(e.message).split("\n").join("\n  ")}`); }
}
if (failed) { console.error(`${failed} of ${tests.length} checks of the 3D reader failed`); process.exit(1); }
console.log(`${tests.length} checks of the 3D reader pass`);
