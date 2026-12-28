// AutoPacs calls this from a detached product checkout. Keep the spec's
// relative dependencies valid without editing the product or other repos.
import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, mkdtempSync, rmSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

const root = dirname(dirname(fileURLToPath(import.meta.url)));
const { values } = parseArgs({ options: { "autostack-root": { type: "string" } } });
const stack = resolve(values["autostack-root"] ?? process.env.AUTOSTACK_ROOT ?? dirname(root));
const python = process.env.PYTHON ?? (process.platform === "win32" ? "python" : "python3");
const env = {
  ...process.env,
  AUTOSTACK_ROOT: stack,
};
delete env.AUTO_RUST_WORKSPACE;
let tmp;
try {
  if (dirname(root) !== stack) {
    tmp = mkdtempSync(join(stack, ".auto-edit-"));
    const project = join(tmp, "specs/auto-edit");
    mkdirSync(project, { recursive: true });
    for (const name of ["specs/stylekit", "specs/auto-edit/pac.at", "specs/auto-edit/src",
      "tools/portable/desktop/Cargo.toml", "tools/portable/desktop/Cargo.lock",
      "tools/portable/desktop/build.rs", "tools/portable/desktop/src"]) {
      cpSync(join(root, name), join(tmp, name), { recursive: true });
    }
    env.PERF_PROJECT = project;
  } else {
    env.PERF_PROJECT = join(root, "specs/auto-edit");
  }
  execFileSync(python, ["-B", join(root, "tools/portable/build_portable.py")],
    { cwd: root, env, stdio: "inherit" });
} finally {
  if (tmp) rmSync(tmp, { recursive: true, force: true });
}
