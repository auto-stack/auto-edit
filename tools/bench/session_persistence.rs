// Compile after the generated AC or A2R desktop source in place of its window entry.
fn main() -> auto_ui_runtime::ui::AppResult<()> {
    use auto_ui_runtime::ui::code_editor::core::*;
    use std::{env, fs, path::Path};

    let root = env::current_dir()?;
    for key in ["APPDATA", "LOCALAPPDATA", "AUTO_PROJECT_DIR"] {
        assert_eq!(env::var_os(key).as_deref(), Some(root.as_os_str()));
    }
    let case = env::args().nth(1).unwrap();
    let file_a = root.join("first.txt");
    let file_b = root.join("second.txt");
    let session = root.join("auto-edit-session.json");
    let selected = || {
        let data: serde_json::Value = serde_json::from_slice(&fs::read(&session).unwrap()).unwrap();
        for tab in data["tabs"].as_array().unwrap() {
            // Dynamic fields must remain JSON numbers on both desktop paths.
            assert!(tab["cline"].as_i64().unwrap() >= 1);
            assert!(tab["ccol"].as_i64().unwrap() >= 1);
        }
        let active = data["active"].as_i64().unwrap();
        if active < 0 {
            String::new()
        } else {
            data["tabs"][active as usize]["path"]
                .as_str()
                .unwrap()
                .to_owned()
        }
    };
    if case != "restart" {
        assert!(!file_a.exists() && !file_b.exists() && !session.exists());
        fs::write(&file_a, "first")?;
        fs::write(&file_b, "second")?;
    }

    install_generated_ui_host();
    let mut app = App::new();
    std::hint::black_box(app.view());
    assert_eq!(Path::new(&app.store.session_path), session);
    if case == "restart" {
        assert_eq!(Path::new(&selected()), file_a);
        assert_eq!(Path::new(&app.store.path_active), file_a);
        assert!(!app.store.session_pending);
        return Ok(());
    }
    let mut open = |file: &Path, body: &str| {
        env::set_var("AUTO_OPEN_PATH", file);
        app.on(AppMsg::ActOpen);
        env::remove_var("AUTO_OPEN_PATH");
        let key = app.store.active_key.clone();
        let _editor = code_editor(&storage_key(&key), &CodeEditorConfig::default());
        app.on(AppMsg::Tick);
        assert_eq!(code_editor_text(&key).as_deref(), Some(body));
        assert_eq!(Path::new(&selected()), file);
        assert!(!app.store.session_pending);
        app.store.tab
    };
    let a = open(&file_a, "first");
    let b = open(&file_b, "second");
    assert_eq!(a + 1, b);
    if case == "dirty-close" {
        assert!(code_editor_set_text(
            &app.store.active_key,
            "draft-only 中文"
        ));
        app.on(AppMsg::SrcChanged(b));
        assert!(app.store.draft_dirty_any);
    }

    // The trailing whitespace is valid JSON. It detects rewrites even if the
    // persisted fields would have compared equal after the round trip.
    let mut initial = fs::read(&session)?;
    initial.push(b' ');
    fs::write(&session, &initial)?;
    for i in 0..99 {
        let tab = if i % 2 == 0 { a } else { b };
        app.on(AppMsg::TabActivate(tab));
        assert_eq!(app.store.tab, tab);
        assert!(app.store.session_pending);
        assert_eq!(fs::read(&session)?, initial);
    }
    assert_eq!(Path::new(&selected()), file_b);
    match case.as_str() {
        "pulse" => {
            for _ in 0..15 {
                app.on(AppMsg::__DesktopPulse);
            }
            assert!(app.store.session_pending);
            assert_eq!(fs::read(&session)?, initial);
            // More input must not postpone the scheduled snapshot.
            app.on(AppMsg::TabNext);
            assert_eq!(app.store.tab, b);
            app.on(AppMsg::TabPrev);
            assert_eq!(app.store.tab, a);
            app.on(AppMsg::__DesktopPulse);
            assert!(!app.store.session_pending);
            assert_eq!(Path::new(&selected()), file_a);
        }
        "split" => {
            app.on(AppMsg::ActOpenSharedView);
            assert!(app.store.split_open);
            assert!(!app.store.session_pending);
            assert_eq!(Path::new(&selected()), file_a);
            app.on(AppMsg::TabActivate(b));
            assert!(!app.store.session_pending);
            assert_eq!(Path::new(&selected()), file_b);
        }
        "structure" => {
            app.on(AppMsg::ActNew);
            assert!(!app.store.session_pending);
            assert_eq!(selected(), "");
        }
        "clean-close" => {
            // Process.exit(0) may return control only to the parent harness.
            fs::write("calling-close", b"")?;
            app.on(AppMsg::CloseRequest);
            assert!(!app.store.session_pending && !app.store.quit_confirm_open);
            assert_eq!(Path::new(&selected()), file_a);
        }
        "dirty-close" => {
            assert!(!app.store.draft_dirty_any);
            assert!(app.store.draft_warn.is_empty());
            app.on(AppMsg::CloseRequest);
            assert!(app.store.quit_confirm_open && !app.store.session_pending);
            assert_eq!(Path::new(&selected()), file_a);
            assert!(!fs::read_to_string(&session)?.contains("draft-only"));
            assert_eq!(fs::read(&file_b)?, b"second");
        }
        "failed-write" => {
            fs::rename(&session, root.join("last-session.json"))?;
            fs::create_dir(&session)?;
            app.on(AppMsg::Tick);
            assert_eq!(app.store.prefs_notice, "会话写入失败，正文不受影响");
            assert!(!app.store.session_pending);
            fs::remove_dir(&session)?;
            app.on(AppMsg::TabNext);
            app.on(AppMsg::Tick);
            assert!(app.store.prefs_notice.is_empty());
            assert_eq!(Path::new(&selected()), file_b);
        }
        _ => panic!("unknown case"),
    }

    let mut fresh = fs::read(&session)?;
    fresh.push(b' ');
    fs::write(&session, &fresh)?;
    app.on(AppMsg::Tick);
    assert_eq!(fs::read(&session)?, fresh);
    assert!(!app.store.session_pending);
    Ok(())
}
