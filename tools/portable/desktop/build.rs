use std::env;
use std::fs;
use std::path::{Path, PathBuf};

fn collect(root: &Path, sources: &mut Vec<PathBuf>) {
    println!("cargo:rerun-if-changed={}", root.display());
    for entry in fs::read_dir(root).unwrap() {
        let entry = entry.unwrap();
        let path = entry.path();
        let kind = entry.file_type().unwrap();
        assert!(!kind.is_symlink(), "unexpected symlink {}", path.display());
        if kind.is_dir() {
            collect(&path, sources);
        } else if kind.is_file() && path.extension().is_some_and(|ext| ext == "at") {
            sources.push(path);
        }
    }
}

fn main() {
    println!("cargo:rerun-if-env-changed=AUTOEDIT_LANGUAGE_DIST");
    let packages = PathBuf::from(
        env::var_os("AUTOEDIT_LANGUAGE_DIST")
            .expect("prepare signed packs using tools/portable/build_portable.py"),
    );
    assert!(
        packages.join("manifest.json").is_file(),
        "missing language packs"
    );
    let editor = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(3)
        .unwrap()
        .to_owned();
    let stack = editor.parent().unwrap();
    let mut paths = vec![
        editor.join("specs/auto-edit/pac.at"),
        editor.join("specs/stylekit/pac.at"),
        stack.join("auto-lang/packages/blueprints/pac.at"),
        stack.join("auto-lang/packages/blueprints/navigation/filetree/tree_util.at"),
    ];
    collect(&editor.join("specs/auto-edit/src"), &mut paths);
    collect(&editor.join("specs/stylekit/src"), &mut paths);
    for package in ["file-dialog", "pagination", "command-palette"] {
        collect(&stack.join("auto-ui/packages").join(package), &mut paths);
    }
    paths.sort();
    let mut bindings = String::from("&[\n");
    for source in paths {
        let key = if let Ok(relative) = source.strip_prefix(&editor) {
            Path::new("auto-edit").join(relative)
        } else {
            source.strip_prefix(stack).unwrap().to_owned()
        };
        let name = key.to_str().unwrap().replace('\\', "/");
        println!("cargo:rerun-if-changed={}", source.display());
        bindings.push_str(&format!(
            "({name:?}, include_bytes!({source:?}) as &[u8]),\n"
        ));
    }
    bindings.push_str("]\n");
    fs::write(
        PathBuf::from(env::var_os("OUT_DIR").unwrap()).join("assets.rs"),
        bindings,
    )
    .unwrap();
    // Checked desktop handlers recurse past the Windows default main-thread stack.
    if env::var("CARGO_CFG_TARGET_ENV").as_deref() == Ok("msvc") {
        println!("cargo:rustc-link-arg=/STACK:536870912");
    }
}
