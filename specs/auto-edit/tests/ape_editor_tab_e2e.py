"""PLAN-031 Real Windows AutoEdit Desktop MCP E2E for APE Wave VI-A2:
  1. Pack & install `autoedit.diff-csv-table` (`ui.editor_tab/v1`, `payload: "source"`)
     into an isolated AUTO_APE_ROOT.
  2. Open CSV table diff tab 1 (`a1.csv <-> b1.csv`) -> verify `active_tab_kind == "plugin_tab"`,
     3 data rows (same / modified / added), `plugin_tab_count == 1`.
  3. Open CSV table diff tab 2 (`a2.csv <-> b2.csv`) -> verify distinct `active_plugin_tab_id`,
     `plugin_tab_count == 2`, independent row counts.
  4. Switch to tab 1, toggle `PluginTabToggleOnlyDiff` -> `plugin_tab_only_diff == True` and
     `plugin_tab_row_count == 2`; switch back to tab 2 -> `plugin_tab_only_diff == False`
     (per-instance state isolation).
  5. On tab 1, click modified row (`PluginTabRowClick(1)`) -> opens `b1.csv` as file tab
     at line 3 while keeping both plugin tabs alive (`plugin_tab_count == 2`).
  6. Close tab 1 (`CloseTab`) -> `plugin_tab_count == 1`, tab 2 still works.
"""

import argparse
from pathlib import Path
import shutil

from ape_diff_e2e import Window, run_cmd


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

    csv_dir = project / "plugins" / "diff-csv-table"
    csv_pkg = work / "autoedit.diff-csv-table-1.0.0.apepkg"
    run_cmd([ape_bin, "pack-pkg", csv_dir / "pac.at", csv_dir, csv_pkg])
    run_cmd([ape_bin, "--host", "autoedit", "install", store, csv_pkg])

    fix = work / "fixtures"
    fix.mkdir(parents=True, exist_ok=True)
    a1 = fix / "a1.csv"
    b1 = fix / "b1.csv"
    a1.write_text("id,name,score\n1,alice,90\n2,bob,80\n", encoding="utf-8")
    b1.write_text("id,name,score\n1,alice,90\n2,bob,95\n3,carol,88\n", encoding="utf-8")

    a2 = fix / "a2.csv"
    b2 = fix / "b2.csv"
    a2.write_text("k,v\nx,1\n", encoding="utf-8")
    b2.write_text("k,v\nx,2\n", encoding="utf-8")

    win = Window.launch(auto_bin, ui_bin, project, work / "win", store)
    try:
        # 1. Open plugin tab 1 (a1.csv <-> b1.csv)
        win.dispatch("PluginTabOpenCsvDiff", {
            "plugin_diff_a": str(a1).replace("\\", "/"),
            "plugin_diff_b": str(b1).replace("\\", "/"),
        })
        try:
            win.until(lambda: win.state("active_tab_kind"), lambda v: v == "plugin_tab", "tab 1 active")
        except AssertionError as err:
            raise AssertionError(
                f"{err} plugin_tab_err={win.state('plugin_tab_err')!r} "
                f"status={win.state('plugin_tab_status')!r} "
                f"ptab_cnt={win.state('plugin_tab_count')!r} "
                f"tab_cnt={win.state('tab_count')!r} "
                f"active_ptid={win.state('active_plugin_tab_id')!r}"
            ) from err
        tab1_id = win.state("active_plugin_tab_id")
        assert tab1_id != ""
        assert win.state("plugin_tab_count") == 1, win.state("plugin_tab_count")
        assert win.state("plugin_tab_row_count") == 3, win.state("plugin_tab_row_count")
        tab1_idx = win.state("tab")

        # 2. Open plugin tab 2 (a2.csv <-> b2.csv)
        win.dispatch("PluginTabOpenCsvDiff", {
            "plugin_diff_a": str(a2).replace("\\", "/"),
            "plugin_diff_b": str(b2).replace("\\", "/"),
        })
        win.until(lambda: win.state("plugin_tab_count"), lambda v: v == 2, "tab 2 opened")
        tab2_id = win.state("active_plugin_tab_id")
        assert tab2_id != "" and tab2_id != tab1_id
        assert win.state("plugin_tab_row_count") == 1, win.state("plugin_tab_row_count")
        tab2_idx = win.state("tab")

        # 3. Switch to tab 1, toggle only_diff -> 2 rows; tab 2 remains untouched
        win.dispatch(f"TabActivate({tab1_idx})")
        win.until(lambda: win.state("active_plugin_tab_id"), lambda v: v == tab1_id, "switched to tab 1")
        win.dispatch("PluginTabToggleOnlyDiff")
        win.until(lambda: win.state("plugin_tab_only_diff"), lambda v: v is True, "tab 1 only_diff=true")
        assert win.state("plugin_tab_row_count") == 2, win.state("plugin_tab_row_count")

        win.dispatch(f"TabActivate({tab2_idx})")
        win.until(lambda: win.state("active_plugin_tab_id"), lambda v: v == tab2_id, "switched to tab 2")
        assert win.state("plugin_tab_only_diff") is False
        assert win.state("plugin_tab_row_count") == 1

        # 4. Switch back to tab 1, click first changed row (line 3 of b1.csv) -> opens file tab without closing plugin tabs
        win.dispatch(f"TabActivate({tab1_idx})")
        win.until(lambda: win.state("active_plugin_tab_id"), lambda v: v == tab1_id, "back to tab 1")
        win.dispatch("PluginTabRowClick(0)")
        win.until(lambda: win.state("active_tab_kind"), lambda v: v == "file", "jumped to file tab")
        win.until(lambda: win.state("diff_edit_pend"), lambda v: v is False, "b1.csv loaded and cursor placed")
        assert win.state("line") == 3, f"expected line 3 in b1.csv, got {win.state('line')}"
        assert win.state("plugin_tab_count") == 2, "plugin tabs must remain open"

        # 5. Close plugin tab 1 -> plugin_tab_count == 1
        win.dispatch(f"CloseTab({tab1_idx})")
        win.until(lambda: win.state("plugin_tab_count"), lambda v: v == 1, "tab 1 closed cleanly")
        print("ALL PLAN-031 E2E CHECKS PASSED", flush=True)
    finally:
        win.stop()


if __name__ == "__main__":
    main()
