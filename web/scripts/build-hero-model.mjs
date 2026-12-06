// Builds web/public/hero/car.glb, the hero's 3D car, from a downloaded model.
// The sketch shader needs only shapes and base colours, so textures are dropped; the mesh is welded,
// simplified and Meshopt-compressed. FBX/OBJ/Blender exports: convert to .glb first, e.g.
//   assimp export model.fbx /tmp/model.glb -f glb2
// Usage: node scripts/build-hero-model.mjs <input.glb> [--max 60000] [--error 0.002]
//   --max   most triangles any one part keeps (dense wheels are simplified hardest)
//   --error the simplifier's allowed deviation, as a share of the part's size
import { NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import { dedup, meshopt, prune, quantize, simplifyPrimitive, weld } from "@gltf-transform/functions";
import draco3d from "draco3dgltf";
import { MeshoptDecoder, MeshoptEncoder, MeshoptSimplifier } from "meshoptimizer";
import { mkdirSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const args = process.argv.slice(2);
const input = args.find((a) => !a.startsWith("--"));
const opt = (name, fallback) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? Number(args[i + 1]) : fallback;
};
if (!input) {
  console.error("usage: node scripts/build-hero-model.mjs <input.glb> [--max 60000] [--error 0.002]");
  process.exit(2);
}
const out = join(dirname(fileURLToPath(import.meta.url)), "..", "public", "hero", "car.glb");

await Promise.all([MeshoptEncoder.ready, MeshoptDecoder.ready, MeshoptSimplifier.ready]);
const io = new NodeIO()
  .registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({
    "draco3d.decoder": await draco3d.createDecoderModule(),
    "meshopt.encoder": MeshoptEncoder,
    "meshopt.decoder": MeshoptDecoder,
  });
const doc = await io.read(input);

for (const texture of doc.getRoot().listTextures()) texture.dispose();
for (const material of doc.getRoot().listMaterials()) {
  material.setBaseColorTexture(null).setNormalTexture(null).setOcclusionTexture(null).setEmissiveTexture(null).setMetallicRoughnessTexture(null);
}
for (const ext of doc.getRoot().listExtensionsUsed()) {
  if (["KHR_draco_mesh_compression", "KHR_texture_transform", "KHR_texture_basisu", "EXT_texture_webp"].includes(ext.extensionName)) ext.dispose();
}
// The sketch shader draws the rest pose: drop rigs and morph targets.
for (const node of doc.getRoot().listNodes()) node.setSkin(null);
for (const skin of doc.getRoot().listSkins()) skin.dispose();
for (const mesh of doc.getRoot().listMeshes())
  for (const prim of mesh.listPrimitives()) {
    for (const sem of prim.listSemantics()) if (/^(JOINTS|WEIGHTS|TEXCOORD|COLOR|TANGENT)_/.test(sem)) prim.setAttribute(sem, null);
    for (const t of prim.listTargets()) prim.removeTarget(t);
  }
for (const a of doc.getRoot().listAnimations()) a.dispose();

const triangles = (mesh) => mesh.listPrimitives().reduce((n, p) => n + (p.getIndices()?.getCount() ?? p.getAttribute("POSITION").getCount()) / 3, 0);
await doc.transform(prune(), dedup(), weld());
// Each part is simplified towards at most --max triangles, never past --error.
const max = opt("max", 60000);
for (const mesh of doc.getRoot().listMeshes()) {
  const t = triangles(mesh);
  if (t <= max) continue;
  for (const prim of mesh.listPrimitives()) simplifyPrimitive(prim, { simplifier: MeshoptSimplifier, ratio: max / t, error: opt("error", 0.002) });
}
await doc.transform(
  prune(),
  quantize(),
  meshopt({ encoder: MeshoptEncoder, level: "medium" }),
  prune(),
);
mkdirSync(dirname(out), { recursive: true });
await io.write(out, doc);
const tris = doc
  .getRoot()
  .listMeshes()
  .flatMap((m) => m.listPrimitives())
  .reduce((n, p) => n + (p.getIndices()?.getCount() ?? p.getAttribute("POSITION")?.getCount() ?? 0) / 3, 0);
console.log(`hero model: ${out} · ${(statSync(out).size / 1024).toFixed(0)} KB · ${Math.round(tris)} triangles · ${doc.getRoot().listMaterials().length} materials`);
