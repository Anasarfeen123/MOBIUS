# Hero 3D model

`car.glb` is the landing hero's 3D car, drawn in the browser as a pencil sketch
(`web/src/pages/site/hero3d/`). If it fails to load, or WebGL is unavailable, the hero
shows `car-sketch.webp`, a transparent still rendered from the same model and resting
camera pose. The page applies the current theme’s ink color to the still.

- Model: "Tata Nexon" by Nicky Reigns, BlenderKit (asset 266af5fb-dbd5-40e7-94c6-f780c6158231,
  https://www.blenderkit.com/asset-gallery-detail/9cb4ab76-c25c-44d1-be88-ad8f3cd56c20/).
  It is the 2020 Nexon body, not the 2023 Nexon.ev facelift.
- Licence: BlenderKit Royalty Free (free asset). The website serves the file, so visitors can download it.
- Built from BlenderKit's glTF download with
  `node web/scripts/build-hero-model.mjs nexon.glb --max 40000 --error 0.002`:
  rig, textures and UVs removed (the sketch uses shapes only), parts simplified to at most
  40,000 triangles each (from 3.06 million in total to 229,000), Meshopt-compressed. 2.0 MB.
  A looser `--error` tears the body's shading; keep 0.002.
- Pose and note anchors: `web/src/pages/site/hero3d/car.ts`.
