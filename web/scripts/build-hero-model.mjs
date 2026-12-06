// Builds web/public/hero/car.glb, the hero's 3D car, from a downloaded model.
// The sketch shader needs only shapes and base colours, so textures are dropped; the mesh is welded,
// simplified and Meshopt-compressed. FBX/OBJ/Blender exports: convert to .glb first, e.g.
//   assimp export model.fbx /tmp/model.glb -f glb2
// Usage: node scripts/build-hero-model.mjs <input.glb> [--ratio 0.5] [--error 0.001]
import { NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import { dedup, meshopt, prune, quantize, simplify, weld } from "@gltf-transform/functions";
import draco3d from "draco3dgltf";
import { MeshoptEncoder, MeshoptSimplifier } from "meshoptimizer";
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
  console.error("usage: node scripts/build-hero-model.mjs <input.glb> [--ratio 0.5] [--error 0.001]");
  process.exit(2);
}
const out = join(dirname(fileURLToPath(import.meta.url)), "..", "public", "hero", "car.glb");

await MeshoptEncoder.ready;
const io = new NodeIO()
  .registerExtensions(ALL_EXTENSIONS)
  .registerDependencies({
    "draco3d.decoder": await draco3d.createDecoderModule(),
    "meshopt.encoder": MeshoptEncoder,
  });
const doc = await io.read(input);

for (const texture of doc.getRoot().listTextures()) texture.dispose();
for (const material of doc.getRoot().listMaterials()) {
  material.setBaseColorTexture(null).setNormalTexture(null).setOcclusionTexture(null).setEmissiveTexture(null).setMetallicRoughnessTexture(null);
}
for (const ext of doc.getRoot().listExtensionsUsed()) {
  if (["KHR_draco_mesh_compression", "KHR_texture_transform", "KHR_texture_basisu", "EXT_texture_webp"].includes(ext.extensionName)) ext.dispose();
}
await doc.transform(
  prune(),
  dedup(),
  weld(),
  simplify({ simplifier: MeshoptSimplifier, ratio: opt("ratio", 0.5), error: opt("error", 0.001) }),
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
