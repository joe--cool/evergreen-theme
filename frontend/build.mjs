import { build } from "esbuild";
import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";

const outdir = "../static/explorer-editor";
const result = await build({
  entryPoints: ["editor.js"],
  outdir,
  bundle: true,
  format: "esm",
  splitting: true,
  minify: true,
  target: "es2022",
  metafile: true,
});

const packages = new Set();
for (const input of Object.keys(result.metafile.inputs)) {
  const match = input.match(/(?:^|\/)node_modules\/(?:@[^/]+\/)?[^/]+/g);
  if (match) packages.add(match.join("").replace(/^\//, ""));
}

const notices = [];
for (const path of [...packages].sort()) {
  const manifest = JSON.parse(await readFile(join(path, "package.json"), "utf8"));
  const license = await readFile(join(path, "LICENSE"), "utf8");
  notices.push(`${manifest.name} ${manifest.version}\n${license}`);
}
await writeFile(join(outdir, "THIRD-PARTY-NOTICES.txt"), notices.join("\n\n"));
