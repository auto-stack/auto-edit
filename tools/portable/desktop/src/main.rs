//! Offline AutoEdit. The checked AV frontend and backend run in this process.
#![cfg_attr(all(windows, not(debug_assertions)), windows_subsystem = "windows")]

use std::env;
use std::fs;
use std::path::Path;

static SOURCES: &[(&str, &[u8])] = include!(concat!(env!("OUT_DIR"), "/assets.rs"));
const ENTRY: &str = "auto-edit/specs/auto-edit/src/front/app.at";

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = env::args_os().skip(1);
    let arg = args.next();
    if args.next().is_some() {
        return Err("usage: auto-edit [--self-check | FILE | DIRECTORY]".into());
    }
    let mut builder = tempfile::Builder::new();
    builder.prefix("auto-edit-");
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        builder.permissions(fs::Permissions::from_mode(0o700));
    }
    let project = builder.tempdir()?;
    for (name, data) in SOURCES {
        let path = project.path().join(name);
        fs::create_dir_all(path.parent().unwrap())?;
        fs::write(path, data)?;
    }
    let entry = project.path().join(ENTRY);
    if !entry.is_file() {
        return Err("embedded editor entry missing".into());
    }
    if arg.as_deref() == Some(std::ffi::OsStr::new("--self-check")) {
        for required in [
            "auto-edit/specs/auto-edit/pac.at",
            "auto-edit/specs/auto-edit/src/back/api.at",
            "auto-edit/specs/auto-edit/src/front/components/package.at",
            "auto-lang/packages/blueprints/navigation/filetree/tree_util.at",
            "auto-ui/packages/file-dialog/package.at",
            "auto-ui/packages/pagination/package.at",
            "auto-ui/packages/command-palette/package.at",
        ] {
            if !project.path().join(required).is_file() {
                return Err(format!("incomplete application resources: missing {required}").into());
            }
        }
        let count = auto_ui_runtime::ui::code_editor::core::ape::check_autoedit_distribution()?;
        if count != 23 {
            return Err(format!("incomplete language bundle ({count}/23)").into());
        }
        println!(
            "AutoEdit checked AV, {} source files, {count} language packages",
            SOURCES.len()
        );
        return Ok(());
    }

    env::set_var("AUTO_UI_ENGINE", "ace");
    env::set_var("AUTO_UI_BACK_TOPOLOGY", "merged");
    if let Some(path) = arg {
        let path = env::current_dir()?.join(Path::new(&path));
        if path.is_dir() {
            env::remove_var("AUTO_OPEN_PATH");
            env::set_var("AUTO_PROJECT_DIR", path);
        } else {
            if let Some(dir) = path.parent() {
                env::set_var("AUTO_PROJECT_DIR", dir);
            }
            env::set_var("AUTO_OPEN_PATH", path);
        }
    } else if env::var_os("AUTO_PROJECT_DIR").is_none() {
        env::set_var("AUTO_PROJECT_DIR", env::current_dir()?);
    }
    auto_ui_tools::run_vm::run_ace_entry_file(entry.to_str().ok_or("non-UTF-8 temp path")?)
        .map_err(|e| e.to_string())?;
    Ok(())
}

fn main() {
    if let Err(err) = run() {
        eprintln!("AutoEdit: {err}");
        std::process::exit(1);
    }
}
