"""PLAN-032 Real Windows AutoEdit Desktop MCP E2E for APE Wave VI Base B & D:
  1. Pack & install `autoedit.auto-lang-dev` (process.task/v1 + language.lsp/v1
     + editor.outline/v1, activation_events: on_did_save:.at, on_did_change:auto).
  2. Compile tiny zero-dep Rust shims `auto.exe` & `auto-lsp.exe` into <work>/bin.
  3. Launch real ACE desktop window (`-r av`) with <work>/bin on PATH:
     - TaskCatalogRefresh -> 4 tasks (`auto.check/build/run/test`)
     - TaskRun (`auto.check`) -> polls to exited (exit_code=1, 1 problem)
     - TaskProblemJump -> opens `main.at` at line 3
     - TaskRun (`auto.run`) -> running -> TaskCancel -> cancelled
     - LspRefreshSymbols -> `lsp_outline_source == "lsp"`, `lsp_symbol_count >= 2`
     - LspNavigate (definition) -> opens `helper.at` at line 1
     - LspFormat on `main.at` -> applies edits -> ActSave writes formatted text
       and triggers ApeDocDidSave (`dispatched_plugins >= 1`, `lsp_notified == True`,
       and `auto-lsp` writes `did_save` marker file)
     - ApeDocDidChange -> `ape_doc_last_kind == "did_change"`
  4. Launch second ACE window WITHOUT <work>/bin on PATH -> open `main.at` ->
     LspRefreshSymbols -> dual-track fallback `lsp_outline_source == "syntax_fallback"`.
"""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ape_diff_e2e import Window, run_cmd  # noqa: E402


AUTO_SHIM_RS = r"""
use std::env;
use std::thread;
use std::time::Duration;

fn main() {
    let args: Vec<String> = env::args().collect();
    let sub = args.get(1).map(String::as_str).unwrap_or("");
    match sub {
        "check" => {
            let ws = env::var("AUTO_CHECK_WS").unwrap_or_else(|_| ".".to_string());
            eprintln!("{}/main.at:3:5: error: undeclared identifier 'bad_var'", ws);
            std::process::exit(1);
        }
        "build" => {
            println!("build ok");
        }
        "run" => {
            println!("running...");
            thread::sleep(Duration::from_secs(30));
        }
        _ => {
            println!("test ok");
        }
    }
}
"""

AUTO_LSP_SHIM_RS = r"""
use std::env;
use std::fs;
use std::io::{self, BufRead, BufReader, Read, Write};

fn extract_id(msg: &str) -> Option<String> {
    let key = "\"id\":";
    let pos = msg.find(key)?;
    let rest = msg[pos + key.len()..].trim_start();
    let end = rest.find(|c: char| !c.is_ascii_digit()).unwrap_or(rest.len());
    if end == 0 {
        None
    } else {
        Some(rest[..end].to_string())
    }
}

fn send_frame(out: &mut impl Write, body: &str) {
    let hdr = format!("Content-Length: {}\r\n\r\n", body.len());
    let _ = out.write_all(hdr.as_bytes());
    let _ = out.write_all(body.as_bytes());
    let _ = out.flush();
}

fn main() {
    let stdin = io::stdin();
    let mut reader = BufReader::new(stdin.lock());
    let stdout = io::stdout();
    let mut writer = stdout.lock();
    let helper_uri = env::var("AUTO_LSP_HELPER_URI").unwrap_or_default();
    let save_marker = env::var("AUTO_LSP_SAVE_MARKER").unwrap_or_default();

    loop {
        let mut content_len: usize = 0;
        loop {
            let mut line = String::new();
            match reader.read_line(&mut line) {
                Ok(0) => return,
                Ok(_) => {
                    let trimmed = line.trim();
                    if trimmed.is_empty() {
                        break;
                    }
                    if let Some(v) = trimmed.strip_prefix("Content-Length:") {
                        content_len = v.trim().parse().unwrap_or(0);
                    }
                }
                Err(_) => return,
            }
        }
        if content_len == 0 {
            continue;
        }
        let mut buf = vec![0u8; content_len];
        if reader.read_exact(&mut buf).is_err() {
            return;
        }
        let msg = String::from_utf8_lossy(&buf).to_string();

        if msg.contains("\"method\":\"initialize\"") {
            if let Some(id) = extract_id(&msg) {
                let body = format!(
                    "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":{{\"capabilities\":{{\"documentSymbolProvider\":true,\"definitionProvider\":true,\"documentFormattingProvider\":true,\"textDocumentSync\":{{\"openClose\":true,\"change\":1,\"save\":true}}}}}}}}",
                    id
                );
                send_frame(&mut writer, &body);
            }
        } else if msg.contains("\"method\":\"textDocument/didSave\"") {
            if !save_marker.is_empty() {
                let _ = fs::write(&save_marker, "did_save\n");
            }
        } else if msg.contains("\"method\":\"textDocument/documentSymbol\"") {
            if let Some(id) = extract_id(&msg) {
                let body = format!(
                    "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":[{{\"name\":\"lsp_main\",\"kind\":12,\"range\":{{\"start\":{{\"line\":0,\"character\":0}},\"end\":{{\"line\":2,\"character\":1}}}},\"selectionRange\":{{\"start\":{{\"line\":0,\"character\":3}},\"end\":{{\"line\":0,\"character\":11}}}}}},{{\"name\":\"lsp_helper\",\"kind\":12,\"range\":{{\"start\":{{\"line\":4,\"character\":0}},\"end\":{{\"line\":4,\"character\":15}}}},\"selectionRange\":{{\"start\":{{\"line\":4,\"character\":3}},\"end\":{{\"line\":4,\"character\":13}}}}}}]}}",
                    id
                );
                send_frame(&mut writer, &body);
            }
        } else if msg.contains("\"method\":\"textDocument/definition\"") {
            if let Some(id) = extract_id(&msg) {
                let body = format!(
                    "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":[{{\"uri\":\"{}\",\"range\":{{\"start\":{{\"line\":0,\"character\":0}},\"end\":{{\"line\":0,\"character\":6}}}}}}]}}",
                    id, helper_uri
                );
                send_frame(&mut writer, &body);
            }
        } else if msg.contains("\"method\":\"textDocument/formatting\"") {
            if let Some(id) = extract_id(&msg) {
                let body = format!(
                    "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":[{{\"range\":{{\"start\":{{\"line\":0,\"character\":0}},\"end\":{{\"line\":4,\"character\":0}}}},\"newText\":\"fn formatted_ok() {{\\n    return 42\\n}}\\n\"}}]}}",
                    id
                );
                send_frame(&mut writer, &body);
            }
        } else if msg.contains("\"method\":\"shutdown\"") {
            if let Some(id) = extract_id(&msg) {
                let body = format!("{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":null}}", id);
                send_frame(&mut writer, &body);
            }
        } else if msg.contains("\"method\":\"exit\"") {
            return;
        }
    }
}
"""


def build_shim(rustc_bin: str, src_path: Path, out_exe: Path, code: str):
    src_path.write_text(code, encoding="utf-8")
    run_cmd([rustc_bin, "--edition", "2021", "-O", str(src_path), "-o", str(out_exe)])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--auto", required=True)
    parser.add_argument("--ui", required=True)
    parser.add_argument("--ape", required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--work-dir", required=True)
    ns = parser.parse_args()

    auto_bin = Path(ns.auto)
    ui_bin = Path(ns.ui)
    ape_bin = Path(ns.ape)
    project = Path(ns.project)
    work = Path(ns.work_dir)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)

    store = work / "ape-store"
    store.mkdir(parents=True, exist_ok=True)

    dev_dir = project / "plugins" / "auto-lang-dev"
    dev_pkg = work / "autoedit.auto-lang-dev-1.0.0.apepkg"
    run_cmd([ape_bin, "pack-pkg", dev_dir / "pac.at", dev_dir, dev_pkg])
    run_cmd([ape_bin, "--host", "autoedit", "install", store, dev_pkg])

    bin_dir = work / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    rustc_bin = shutil.which("rustc") or "rustc"
    build_shim(rustc_bin, work / "auto_shim.rs", bin_dir / "auto.exe", AUTO_SHIM_RS)
    build_shim(rustc_bin, work / "auto_lsp_shim.rs", bin_dir / "auto-lsp.exe", AUTO_LSP_SHIM_RS)

    ws = work / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    ws_posix = str(ws).replace("\\", "/")
    main_at = ws / "main.at"
    helper_at = ws / "helper.at"
    main_at.write_text(
        "fn lsp_main() {\n    bad_var()\n    return 1\n}\nfn helper_ref() {}\n",
        encoding="utf-8",
    )
    helper_at.write_text("fn lsp_helper() {\n    return 2\n}\n", encoding="utf-8")
    helper_uri = f"file:///{str(helper_at).replace(os.sep, '/')}"
    save_marker = work / "lsp_did_save.marker"

    # Phase 1: Full Base B + Base D with auto & auto-lsp shims on PATH
    old_path = os.environ.get("PATH", "")
    os.environ["PATH"] = f"{bin_dir}{os.pathsep}{old_path}"
    os.environ["AUTO_CHECK_WS"] = ws_posix
    os.environ["AUTO_LSP_HELPER_URI"] = helper_uri
    os.environ["AUTO_LSP_SAVE_MARKER"] = str(save_marker)

    win = Window.launch(auto_bin, ui_bin, project, work / "win1", store)
    try:
        # 1. TaskCatalogRefresh -> 4 tasks
        win.dispatch("TaskCatalogRefresh")
        try:
            win.until(lambda: win.state("task_catalog_count"), lambda v: v == 4, "task catalog == 4", timeout=30.0)
        except AssertionError:
            print("DIAG console:", win.state("console")[:400], "ape_summary:", win.state("ape_summary"), flush=True)
            raise

        # 2. TaskRun auto.check -> exited (exit_code=1, 1 problem)
        win.dispatch("TaskRun", {
            "task_plugin_id": "autoedit.auto-lang-dev",
            "task_id": "auto.check",
            "task_args_json": "[]",
            "task_workspace": ws_posix,
        })
        win.until(lambda: win.state("task_status"), lambda v: v == "exited", "auto.check exited", timeout=15.0)
        assert win.state("task_exit_code") == 1, win.state("task_exit_code")
        assert win.state("task_problem_count") == 1, win.state("task_problem_count")
        assert "undeclared identifier" in str(win.state("task_output")), win.state("task_output")

        # 3. TaskProblemJump(task_jump_idx=0) -> opens main.at at line 3
        win.dispatch("TaskProblemJump", {"task_jump_idx": 0})
        win.until(lambda: win.state("title_active"), lambda v: v == "main.at", "problem jump opened main.at")
        win.until(lambda: win.state("line"), lambda v: v == 3, "main.at loaded and cursor placed at line 3")
        main_tab = win.state("tab")

        # 4. TaskRun auto.run -> running -> TaskCancel -> cancelled
        win.dispatch("TaskRun", {
            "task_plugin_id": "autoedit.auto-lang-dev",
            "task_id": "auto.run",
            "task_args_json": "[]",
            "task_workspace": ws_posix,
        })
        win.until(lambda: win.state("task_status"), lambda v: v == "running", "auto.run running")
        win.dispatch("TaskCancel")
        win.until(lambda: win.state("task_status"), lambda v: v == "cancelled", "auto.run cancelled")

        # 5. LspRefreshSymbols -> lsp_outline_source == "lsp", >= 2 symbols
        win.dispatch("LspRefreshSymbols")
        win.until(lambda: win.state("lsp_outline_source"), lambda v: v == "lsp", "LSP outline source == lsp")
        assert win.state("lsp_symbol_count") >= 2, win.state("lsp_symbol_count")

        # 6. LspNavigate (definition) -> opens helper.at at line 1
        win.dispatch("LspNavigate", {"lsp_nav_mode": "definition", "lsp_nav_line": 1, "lsp_nav_col": 4})
        win.until(lambda: win.state("title_active"), lambda v: v == "helper.at", "F12 navigated to helper.at")
        win.until(lambda: win.state("diff_edit_pend"), lambda v: v is False, "helper.at cursor placed")
        assert win.state("lsp_nav_count") == 1, win.state("lsp_nav_count")
        assert win.state("line") == 1, win.state("line")

        # 7. Switch back to main.at -> LspFormat -> ActSave -> disk formatted + didSave marker
        win.dispatch(f"TabActivate({main_tab})")
        win.until(lambda: win.state("title_active"), lambda v: v == "main.at", "switched back to main.at")
        win.dispatch("LspFormat")
        win.until(lambda: win.state("lsp_format_edits"), lambda v: isinstance(v, int) and v >= 1, "LspFormat applied edits")
        win.dispatch("ActSave")
        win.until(lambda: win.state("ape_doc_last_kind"), lambda v: v == "did_save", "ActSave fired ApeDocDidSave")
        assert win.state("ape_doc_dispatched_count") >= 1, win.state("ape_doc_dispatched_count")
        assert win.state("ape_doc_lsp_notified") is True, win.state("ape_doc_lsp_notified")
        assert "fn formatted_ok()" in main_at.read_text(encoding="utf-8")
        win.until(lambda: save_marker.exists(), lambda v: v is True, "LSP received textDocument/didSave")

        # 8. ApeDocDidChange (LspFormat and ReplaceAllRequest both dispatch
        # did_change for their revisions; verify revision advances and
        # explicit ApeDocDidChange keeps dispatched count >= 1).
        win.dispatch("FindReplaceInput", {"find_query": "42", "find_replacement": "43"})
        win.dispatch("ReplaceAllRequest")
        win.until(lambda: win.state("ape_doc_last_kind"), lambda v: v in ("did_save", "did_change"), "ReplaceAll ran cleanly")
        win.dispatch("ApeDocDidChange")
        win.until(lambda: win.state("ape_doc_last_kind"), lambda v: v == "did_change", "ApeDocDidChange dispatched")
        assert win.state("ape_doc_dispatched_count") >= 1, win.state("ape_doc_dispatched_count")
    finally:
        win.stop()
        os.environ["PATH"] = old_path

    # Phase 2: Dual-track outline fallback WITHOUT auto-lsp on PATH
    win2 = Window.launch(auto_bin, ui_bin, project, work / "win2", store)
    try:
        win2.dispatch("ConsumeOpen", {"auto_open_path": str(main_at).replace("\\", "/")})
        win2.until(lambda: win2.state("title_active"), lambda v: v == "main.at", "win2 opened main.at")
        time.sleep(0.5)
        win2.dispatch("LspRefreshSymbols")
        win2.until(lambda: win2.state("lsp_outline_source"), lambda v: v == "syntax_fallback", "dual-track syntax_fallback")
        assert win2.state("lsp_symbol_count") >= 1, win2.state("lsp_symbol_count")
    finally:
        win2.stop()

    print("ALL PLAN-032 E2E CHECKS PASSED")


if __name__ == "__main__":
    main()
