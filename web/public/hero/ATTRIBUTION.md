# Hero 3D model

`car.glb` is the landing hero's 3D car, drawn in the browser as a pencil sketch
(`src/pages/site/hero3d/`). Until it is added, the hero shows the 2D sketch
(`/drive/nexon-ev-rear-sketch.webp`).

- Source: Tata Nexon 2020, CGTrader free model
  (https://www.cgtrader.com/free-3d-models/car/suv/tata-nexon-2020)
- Licence: CGTrader Royalty Free License (no AI). The website serves the file, so visitors can download it.
- Built with `node scripts/build-hero-model.mjs <model.glb>`: textures dropped (the sketch uses shapes only),
  mesh simplified and Meshopt-compressed. Convert FBX/OBJ first: `assimp export model.fbx model.glb -f glb2`.
- Pose and note anchors: `src/pages/site/hero3d/car.ts`.
