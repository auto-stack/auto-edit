#![windows_subsystem = "windows"]

use std::{env, fs, path::PathBuf, process::ExitCode};

// The AV package reader needs a tree for relative imports. Only this build's
// checked modules are materialized, in a private directory owned by this run.
static MODULES: &[(&str, &[u8])] = include!("modules.rs");

fn install_program(root: &std::path::Path) -> Result<(), Box<dyn std::error::Error>> {
    let target = root.join(concat!("av-", env!("CARGO_PKG_VERSION")));
    if !target.is_dir() {
        let mut program = zip::ZipArchive::new(std::io::Cursor::new(
            include_bytes!("program.zip").as_slice(),
        ))?;
        if !program.is_empty() {
            let stage = tempfile::tempdir_in(root)?;
            program.extract(stage.path())?;
            if let Err(err) = fs::rename(stage.path(), &target) {
                if !target.is_dir() {
                    return Err(err.into());
                }
            }
        }
    }
    env::set_var("AUTO_AV_CACHE_DIR", target);
    Ok(())
}

fn run() -> Result<(), String> {
    let args = env::args_os().nth(1);
    if args.as_deref() == Some("--version".as_ref()) {
        println!("AutoEdit {}", env!("CARGO_PKG_VERSION"));
        return Ok(());
    }
    let io = |e: std::io::Error| e.to_string();
    // Keep the canonical import paths stable so AV can reuse its verified
    // bytecode cache. A concurrent instance never shares mutable files.
    let cache = env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_else(env::temp_dir)
        .join("AutoEdit")
        .join("runtime");
    fs::create_dir_all(&cache).map_err(io)?;
    if env::var_os("AUTO_AV_CACHE_DIR").is_none() {
        install_program(&cache).map_err(|err| err.to_string())?;
    }
    let dir = tempfile::Builder::new()
        .prefix(env!("CARGO_PKG_VERSION"))
        .rand_bytes(0)
        .tempdir_in(&cache)
        .or_else(|_| {
            tempfile::Builder::new()
                .prefix("instance-")
                .tempdir_in(&cache)
        })
        .map_err(io)?;
    for &(relative, bytes) in MODULES {
        let file = dir.path().join(relative);
        fs::create_dir_all(file.parent().unwrap()).map_err(io)?;
        fs::write(file, bytes).map_err(io)?;
    }
    let entry = dir.path().join("auto-edit/src/front/app.at");
    let mut workspace = env::current_dir().map_err(io)?;
    if let Some(arg) = args {
        let path = workspace.join(PathBuf::from(arg));
        if path.is_dir() {
            workspace = path;
        } else {
            env::set_var("AUTO_OPEN_PATH", &path);
            if let Some(parent) = path.parent() {
                workspace = parent.to_path_buf();
            }
        }
    }
    env::set_var("AUTO_PROJECT_DIR", workspace);
    env::set_var("AUTO_OS_APP_ID", "auto-edit");
    env::set_var("AUTO_UI_ENGINE", "ace");
    // A driver probe can block before the first Iced frame. Use the native
    // software compositor by default, including on systems without a GPU.
    if env::var_os("ICED_BACKEND").is_none() {
        env::set_var("ICED_BACKEND", "tiny-skia");
    }
    env::set_var("AUTO_VM_TITLE", "AutoEdit");
    if env::var_os("AUTO_VM_WINDOW").is_none() {
        env::set_var("AUTO_VM_WINDOW", "1180x760");
    }
    env::set_var("AUTO_UI_BACK_TOPOLOGY", "merged");
    env::set_var("AUTO_UI_AV_WINDOW", "independent");
    env::remove_var(auto_ui_runtime::ui::ace_state_bridge::CHECKED_BACK_SPLIT_ENV);
    auto_ui_runtime::native_proxy::install_vm_sys_kill_gate_from_env()
        .map_err(|error| error.to_string())?;
    auto_ui_runtime::ui::ace_app_storage::bind(&entry);
    auto_ui_runtime::run_ace_node_desktop_app_entry_with_access(&entry, None)?;
    Ok(())
}

fn main() -> ExitCode {
    if let Err(error) = run() {
        eprintln!("AutoEdit: {error}");
        #[cfg(windows)]
        {
            #[link(name = "user32")]
            extern "system" {
                fn MessageBoxW(hwnd: usize, text: *const u16, title: *const u16, flags: u32)
                    -> i32;
            }
            let text: Vec<_> = error.encode_utf16().chain([0]).collect();
            let caption: Vec<_> = "AutoEdit".encode_utf16().chain([0]).collect();
            unsafe {
                MessageBoxW(0, text.as_ptr(), caption.as_ptr(), 0x10);
            }
        }
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}
