// Input to AutoPacs is the single native executable. Neither language
// signing material nor unrelated files in dist/portable may enter the ZIP.
import { execFileSync } from "node:child_process";
import { copyFileSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const opts = ["output-dir", "commit", "tag", "os", "arch", "packager", "pacs-root", "language-dist"];
const { values: args } = parseArgs({
  options: Object.fromEntries(opts.map(key => [key, { type: "string" }])),
});
const os = ({ win32: "windows", linux: "linux" })[process.platform];
const arch = ({ arm64: "aarch64", x64: "x86_64" })[process.arch];
if (!os || !arch || (args.os && args.os !== os) || (args.arch && args.arch !== arch)) {
  throw new Error("AutoEdit portable packaging requires a matching native build host");
}
const commit = execFileSync("git", ["rev-parse", "HEAD"], { cwd: root, encoding: "utf8" }).trim();
if (!args.tag || !args["output-dir"] || args.commit !== commit) {
  throw new Error("Pass --tag, --output-dir and --commit matching the checkout");
}
const pacs = resolve(args["pacs-root"] ?? join(root, "../auto-pacs"));
const { packagePayload, verifyPayload } = await import(pathToFileURL(join(pacs, "scripts/package-payload.mjs")).href);
const entrypoint = os === "windows" ? "auto-edit.exe" : "auto-edit";
const python = process.env.PYTHON ?? (os === "windows" ? "python" : "python3");
const config = {
  pac: join(root, "specs/auto-edit/pac.at"),
  repository: "https://github.com/auto-stack/auto-edit",
  os, arch, commit, tag: args.tag, entrypoint,
  outputDir: resolve(args["output-dir"]),
  packager: args.packager ?? process.env.PACS_PACKAGER,
  emitFilemap: true,
};
const inputDir = mkdtempSync(join(tmpdir(), "auto-edit-payload-"));
try {
  const exe = join(inputDir, entrypoint);
  copyFileSync(join(root, "dist/portable", entrypoint), exe);
  const languages = resolve(args["language-dist"] ?? join(root, "tools/portable/build/language-packs"));
  execFileSync(python, ["-B", join(root, "tools/portable/embedded_catalog.py"), exe, languages],
    { stdio: "inherit" });
  packagePayload({ ...config, inputDir });
  console.log(JSON.stringify(verifyPayload(config)));
} finally {
  rmSync(inputDir, { recursive: true, force: true });
}
