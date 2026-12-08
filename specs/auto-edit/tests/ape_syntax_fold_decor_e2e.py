"""PLAN-033 Real Windows AutoEdit Desktop MCP E2E for APE Wave VI Base C:
  1. Pack & install `autoedit.syntax-fold-decor` (`editor.syntax/v2`,
     `editor.folding/v1`, `editor.decoration/v1`) into isolated AUTO_APE_ROOT.
  2. Open `demo.at` via ConsumeOpen and verify:
     - `editor.syntax/v2` viewport slice 1 (lines 1..2) -> `next_state == "block_comment"`
     - `editor.syntax/v2` viewport slice 2 (lines 2..4, `carry_state="block_comment"`)
       -> `next_state == ""` (`null` JSON guard)
     - `editor.folding/v1` `// #region`..`// #endregion` override (`0..4`)
       + `ApeFoldToggleFirst` (`fold_hidden == 4` -> `0`)
     - `editor.decoration/v1` full (`0..6` -> 2 items, first `"TODO"` at line 2)
       + viewport-sliced (`0..3` -> 1 item)
     - `auto-ape revoke` -> `ApeFoldingRefresh` & `ApeDecorationsRefresh` clear
       items (`count == 0`, `err != ""`).
"""

import argparse
from pathlib import Path
import shutil
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ape_diff_e2e import Window, run_cmd  # noqa: E402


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

    sfd_dir = project / "plugins" / "syntax-fold-decor"
    sfd_pkg = work / "autoedit.syntax-fold-decor-1.0.0.apepkg"
    run_cmd([ape_bin, "pack-pkg", sfd_dir / "pac.at", sfd_dir, sfd_pkg])
    run_cmd([ape_bin, "--host", "autoedit", "install", store, sfd_pkg])

    ws = work / "ws"
    ws.mkdir(parents=True, exist_ok=True)
    demo_at = ws / "demo.at"
    demo_at.write_text(
        "// #region demo\n"
        "fn alpha() /* open\n"
        "// TODO fix alpha\n"
        "*/\n"
        "// #endregion\n"
        "// FIXME cleanup\n",
        encoding="utf-8",
    )

    win = Window.launch(auto_bin, ui_bin, project, work / "win", store)
    try:
        win.dispatch("Tick", {"auto_open_path": str(demo_at).replace("\\", "/")})
        win.until(lambda: win.state("title_active"), lambda v: v == "demo.at", "opened demo.at")
        time.sleep(1.5)

        # 1. Syntax v2 slice 1 (1..2) -> next_state == "block_comment"
        win.dispatch("ApeSyntaxViewportRefresh", {
            "ape_syn2_start_line": 1,
            "ape_syn2_end_line": 2,
            "ape_syn2_carry_state": "",
        })
        win.until(lambda: win.state("ape_syn2_next_state"), lambda v: v == "block_comment", "syntax v2 slice 1 carry_state")
        assert win.state("ape_syn2_plugin_id") == "autoedit.syntax-fold-decor", win.state("ape_syn2_plugin_id")
        assert win.state("ape_syn2_token_count") >= 1, win.state("ape_syn2_token_count")

        # 2. Syntax v2 slice 2 (2..4, carry_state="block_comment") -> next_state == ""
        win.dispatch("ApeSyntaxViewportRefresh", {
            "ape_syn2_start_line": 2,
            "ape_syn2_end_line": 4,
            "ape_syn2_carry_state": "block_comment",
        })
        win.until(lambda: win.state("ape_syn2_next_state"), lambda v: v == "", "syntax v2 slice 2 closed block_comment")
        assert win.state("ape_syn2_token_count") >= 1, win.state("ape_syn2_token_count")

        # 3. Folding v1 override + toggle
        win.dispatch("ApeFoldingRefresh", {
            "ape_fold_start_line": 0,
            "ape_fold_end_line": 0,
        })
        win.until(lambda: win.state("ape_fold_count"), lambda v: v == 1, "folding v1 range count == 1")
        assert win.state("ape_fold_plugin_id") == "autoedit.syntax-fold-decor", win.state("ape_fold_plugin_id")
        assert win.state("ape_fold_first_start") == 0, win.state("ape_fold_first_start")
        assert win.state("ape_fold_first_end") == 4, win.state("ape_fold_first_end")

        win.dispatch("ApeFoldToggleFirst")
        win.until(lambda: win.state("fold_hidden"), lambda v: v == 4, "fold toggled hidden == 4")
        win.dispatch("ApeFoldToggleFirst")
        win.until(lambda: win.state("fold_hidden"), lambda v: v == 0, "fold untoggled hidden == 0")

        # 4. Decoration v1 full & viewport-sliced
        win.dispatch("ApeDecorationsRefresh", {
            "ape_decor_start_line": 0,
            "ape_decor_end_line": 6,
        })
        win.until(lambda: win.state("ape_decor_count"), lambda v: v == 2, "decorations full == 2")
        assert win.state("ape_decor_plugin_id") == "autoedit.syntax-fold-decor", win.state("ape_decor_plugin_id")
        assert win.state("ape_decor_first_text") == "TODO", win.state("ape_decor_first_text")
        assert win.state("ape_decor_first_line") == 2, win.state("ape_decor_first_line")

        win.dispatch("ApeDecorationsRefresh", {
            "ape_decor_start_line": 0,
            "ape_decor_end_line": 3,
        })
        win.until(lambda: win.state("ape_decor_count"), lambda v: v == 1, "decorations viewport slice == 1")

        # 5. Revoke plugin -> clears fold & decorations
        run_cmd([ape_bin, "--host", "autoedit", "revoke", store, "autoedit.syntax-fold-decor"])
        win.dispatch("ApeFoldingRefresh", {"ape_fold_start_line": 0, "ape_fold_end_line": 0})
        win.until(lambda: win.state("ape_fold_count"), lambda v: v == 0, "revoke cleared fold ranges")
        assert win.state("ape_fold_err") != "", win.state("ape_fold_err")

        win.dispatch("ApeDecorationsRefresh", {"ape_decor_start_line": 0, "ape_decor_end_line": 6})
        win.until(lambda: win.state("ape_decor_count"), lambda v: v == 0, "revoke cleared decorations")
        assert win.state("ape_decor_err") != "", win.state("ape_decor_err")
    finally:
        win.stop()

    print("ALL PLAN-033 E2E CHECKS PASSED")


if __name__ == "__main__":
    main()
