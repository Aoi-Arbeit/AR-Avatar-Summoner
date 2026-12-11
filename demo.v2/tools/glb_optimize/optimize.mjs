// Post-process Blender exports: strip ".001" material suffixes, Draco-compress geometry (spec 6-1).
// usage: node optimize.mjs <inDir> <outDir>
import fs from 'node:fs';
import path from 'node:path';
import { NodeIO } from '@gltf-transform/core';
import { ALL_EXTENSIONS, KHRDracoMeshCompression } from '@gltf-transform/extensions';
import { prune, dedup } from '@gltf-transform/functions';
import draco3d from 'draco3dgltf';

const [inDir, outDir] = process.argv.slice(2);
fs.mkdirSync(outDir, { recursive: true });
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({
  'draco3d.encoder': await draco3d.createEncoderModule(),
  'draco3d.decoder': await draco3d.createDecoderModule(),
});
for (const f of fs.readdirSync(inDir).filter((f) => f.endsWith('.glb'))) {
  const doc = await io.read(path.join(inDir, f));
  for (const m of doc.getRoot().listMaterials()) m.setName(m.getName().replace(/\.\d+$/, ''));
  await doc.transform(dedup(), prune());
  const hasMesh = doc.getRoot().listMeshes().length > 0;
  if (hasMesh) {
    doc.createExtension(KHRDracoMeshCompression).setRequired(true).setEncoderOptions({
      method: KHRDracoMeshCompression.EncoderMethod.EDGEBREAKER,
      encodeSpeed: 5, decodeSpeed: 5,
      quantizationBits: { POSITION: 14, NORMAL: 10, TEXCOORD: 12, COLOR: 8, GENERIC: 12 },
    });
  }
  await io.write(path.join(outDir, f), doc);
  const a = fs.statSync(path.join(inDir, f)).size, b = fs.statSync(path.join(outDir, f)).size;
  console.log(`${f.padEnd(18)} ${(a / 1024).toFixed(0).padStart(6)} KB -> ${(b / 1024).toFixed(0).padStart(6)} KB`);
}
