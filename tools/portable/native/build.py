"""Build the Windows Iced/AV executable outside the source tree.

python tools/portable/native/build.py --stack D:/autostack --out D:/build/edit
Requires Rust MSVC, Windows SDK and a matching AutoUI/AutoLang checkout.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

here = Path(__file__).resolve().parent
repo = here.parents[2]
parser = argparse.ArgumentParser()
parser.add_argument("--stack", type=Path, default=repo.parent)
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--prepared-cache", type=Path, help="Fresh isolated AV compiler cache from this exact build")
parser.add_argument("--cache-writer", action="store_true", help="Build an isolated cache preparation executable")
args = parser.parse_args()
if args.cache_writer and args.prepared_cache:
    parser.error("Start the cache writer with an empty cache")
stack, out = args.stack.resolve(), args.out.resolve()
host = out / "host"
src = host / "src"
src.mkdir(parents=True, exist_ok=True)
ui = stack / "auto-ui"
bps = stack / "auto-lang/packages/blueprints"
app = repo / "specs/auto-edit"
pac = (app / "pac.at").read_text(encoding="utf-8")
version = re.search(r'^version: "(\d+\.\d+\.\d+)"', pac, re.M)[1]
pac = re.sub(r"(?ms)^dep bps \{.*?^\}", "", pac)
pac = re.sub(r"^render: .+$", 'render: "vm"', pac, flags=re.M)
files = {"auto-edit/pac.at": pac.encode()}
for name in ("auto-edit", "stylekit"):
    root = repo / "specs" / name
    for path in sorted((root / "src").rglob("*.at")):
        files[path.relative_to(repo / "specs").as_posix()] = path.read_bytes()
files["stylekit/pac.at"] = (repo / "specs/stylekit/pac.at").read_bytes()
files["auto-edit/src/front/app.at"] = files["auto-edit/src/front/app.at"].replace(
    b"../../../../../auto-ui/packages/", b"../../../packages/")
for component in ("file-dialog", "command-palette", "pagination"):
    for path in sorted((ui / "packages" / component).glob("*.at")):
        files[path.relative_to(ui).as_posix()] = path.read_bytes()
# Resolve this one imported function at build time. Keep the original
# implementation and avoid invoking project-wide import discovery at boot.
tree_util = (bps / "navigation/filetree/tree_util.at").read_text(encoding="utf-8")
toggle = re.search(r"(?ms)^pub fn toggle_id\(.*?^\}", tree_util)[0]
store = "auto-edit/src/front/editor_store.at"
files[store] = files[store].replace(b"use bps.navigation.filetree.tree_util: toggle_id", b"")
files[store] += b"\n" + toggle.encode() + b"\n"

lines = []
for name, data in files.items():
    path = src / "embedded" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    lines.append(f'    ("{name}", include_bytes!("embedded/{name}")),')
(src / "modules.rs").write_text("&[\n" + "\n".join(lines) + "\n]\n", encoding="utf-8")
shutil.copyfile(here / "main.rs", src / "main.rs")
with zipfile.ZipFile(src / "program.zip", "w", compression=zipfile.ZIP_DEFLATED) as program:
    if args.prepared_cache:
        # Only portable compiler output. Never ship user state, process locks,
        # staging, logs or absolute-path app-fast manifests.
        cache = args.prepared_cache.resolve()
        chunks = sorted((cache / "blocks/blobs/ch").glob("chk*"))
        if not chunks:
            raise ValueError("No prepared AV bytecode")
        for path in [cache / "AC783-STORE.marker", cache / "journal.db", *chunks]:
            name = path.relative_to(cache).as_posix()
            if path.is_symlink() or (path.parent != cache and not re.fullmatch(r"chk[0-9a-f]{64}", path.name)):
                raise ValueError(name)
            data = path.read_bytes()
            if re.search(rb"[a-zA-Z]:[\\/](?:Users|autostack)[\\/]", data, re.I):
                raise ValueError(f"Non-portable path in {name}")
            program.writestr(name, data)
runtime = json.dumps((ui / "crates/auto-ui-runtime").as_posix(), ensure_ascii=False)
(host / "Cargo.toml").write_text(f'''[package]
name = "auto-edit"
version = "{version}"
edition = "2021"
[dependencies]
auto-ui-runtime = {{ path = {runtime}, features = ["ace-bridge"] }}
tempfile = "3"
zip = "3"
[patch.crates-io]
iced_widget = {{ path = "{ui.as_posix()}/crates/patches/iced_widget" }}
iced_wgpu = {{ path = "{ui.as_posix()}/crates/patches/iced_wgpu" }}
[workspace]
''', encoding="utf-8")
shutil.copyfile(ui / "Cargo.lock", host / "Cargo.lock")
rc = shutil.which("rc.exe") or sorted(Path(os.environ["ProgramFiles(x86)"]).glob(
    "Windows Kits/10/bin/*/x64/rc.exe"))[-1]
shutil.copyfile(here / "auto-edit.ico", host / "auto-edit.ico")
ver = version.replace(".", ",") + ",0"
(host / "app.rc").write_text(f'''1 ICON "auto-edit.ico"
1 VERSIONINFO
FILEVERSION {ver}
PRODUCTVERSION {ver}
BEGIN
  BLOCK "StringFileInfo" BEGIN
    BLOCK "040904B0" BEGIN
      VALUE "ProductName", "AutoEdit"
      VALUE "FileDescription", "AutoEdit"
      VALUE "FileVersion", "{version}"
      VALUE "ProductVersion", "{version}"
    END
  END
  BLOCK "VarFileInfo" BEGIN
    VALUE "Translation", 0x0409, 1200
  END
END
''', encoding="ascii")
subprocess.run([rc, "/nologo", "app.rc"], cwd=host, check=True)
binary = "auto-edit"
if args.cache_writer:
    from prepare_writer import configure
    binary = configure(stack, out, host)
elif (host / ".cargo/config.toml").exists():
    raise ValueError("Use a separate output directory for the final executable")
target = Path(os.environ.get("CARGO_TARGET_DIR", out / "target")).resolve()
subprocess.run(["cargo", "rustc", "--release", "--target-dir", target, "--",
                "-C", "link-arg=/STACK:268435456", "-C", f"link-arg={host / 'app.res'}"],
               cwd=host, check=True)
shutil.copyfile(target / "release" / (binary + ".exe"), out / (binary + ".exe"))
print(out / (binary + ".exe"))
