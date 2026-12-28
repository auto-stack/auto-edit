"""V-06. Local cross-file navigation with sibling projects and a separate launch directory."""
import argparse
import json
from pathlib import Path
import re
import tempfile
import time

from ape_lsp_optin_e2e import TestWindow, check, digest, display_server, launch
from desktop_mcp import find_button_by_text


def fixtures(folder, duplicate, line):
    def write(path, text):
        path.write_bytes(text.replace("\n", "\r\n").encode())
        return path

    a = folder / "工程 A"
    b = folder / "工程 B"
    for root in (a, b):
        root.mkdir()
    sample = write(a / "main.py", 'def caller():\n    # 你好😀\n    helper()\n    print("中文😀"); helper()\n')
    declaration = 'def helper():\n    return 42\n\nclass Box:\n    def method(self):\n        return 7\n'
    write(b / "lib.py", "# B\n" + declaration)
    if duplicate:
        write(a / "alpha.py", "# A\n\n" + declaration)
    target = write(a / "lib.py", "# 跨文件😀\n" + "# filler\n" * (line - 2) + declaration)
    return sample, target


class Navigation(TestWindow):
    def frame(self, name, line):
        def probe():
            state = self.state()
            frame = json.loads(self.win.call("autoui_editor_state", code_editor_key=state["active_key"]))["paint"]
            self.report["last_paint"] = frame
            if frame.get("source") == "apg_cst" and frame.get("painted_runs", 0) > 0:
                if frame["start_line"] <= line - 1 < frame["end_line"]:
                    return frame
        self.report["paint"][name] = self.until(probe, name + " viewport", 7)
        self.image(name)

    def snapshot(self, name):
        text = self.win.call("autoui_snapshot")
        (self.out / (name + ".txt")).write_text(text)
        buttons = re.findall(r'button #\w+ "([^"]+\.py  [0-9]+:[0-9]+)"', text)
        self.report.setdefault("buttons", {})[name] = buttons
        if name == "hover":
            check('"function helper()"' in text, "hover not visible")
        if name == "nested":
            for title in ("helper", "Box", "    method"):
                check(find_button_by_text(text, title), f"missing nested symbol {title!r}")
        self.image(name)
        return buttons

    def navigate(self, target):
        duplicate = self.args.case == "duplicate"
        line = self.args.line
        target_label = f"lib.py  {line}:5"
        choices = ["alpha.py  3:5", target_label] if duplicate else [target_label]
        state = self.expect("startup", lambda s: s.get("path_active") == str(self.sample)
                            and s.get("lang_active") == "ape:.py" and s.get("lsp_phase") == "off")
        check(state["ws_dir"] == str(self.sample.parent), "wrong project")
        self.frame("startup", 1)
        self.click("语言服务")
        self.click("文档符号")
        self.expect("outline", lambda s: s["lsp_outline_source"] == "tier_a" and s["lsp_symbol_count"] == 1)
        self.focus(326, 116)
        self.key("Right")
        self.expect("call", lambda s: s["line"] == 3 and 5 <= s["col"] <= 10)
        self.click("悬停信息")
        hover = self.expect("hover", lambda s: s["lsp_nav_mode"] == "hover" and s["lsp_hover"])
        check(hover["lsp_hover"] == "function helper()", "wrong hover")
        check(self.snapshot("hover") == choices[:1], "wrong hover target")
        self.click("查找引用")
        refs = self.expect("references", lambda s: s["lsp_nav_mode"] == "references")
        check(self.snapshot("references") == choices + ["main.py  3:5", "main.py  4:19"],
              "incorrect CRLF, Unicode or sibling project references")
        self.click("转到定义")
        if duplicate:
            self.expect("choices", lambda s: s["lsp_nav_mode"] == "definition")
            check(self.snapshot("choices") == choices, "incorrect duplicate definitions")
            self.click(choices[1])
        self.expect("target", lambda s: s["path_active"] == str(target) and s["line"] == line
                    and s["col"] == 5 and s["active_key"] != state["active_key"], 4)
        self.image("target_opened")
        self.click("文档符号")
        final = self.expect("nested", lambda s: s["lsp_outline_source"] == "tier_a" and s["lsp_symbol_count"] >= 3)
        self.snapshot("nested")
        rows = json.loads(final["outline_json"])
        check([(r["title"], r["level"], r["line"], r["column"]) for r in rows] ==
              [("helper", 1, line-1, 4), ("Box", 1, line+2, 6), ("method", 2, line+3, 8)], rows)
        check(refs["lsp_nav_count"] == 3 + int(duplicate), "wrong reference count")
        for obs in self.report["states"]:
            check(obs["observed"]["lsp_phase"] == "off" and not obs["observed"]["lsp_pid"], "unexpected LSP")
        self.no_process()
        self.frame("target", line)


def main():
    start = time.monotonic()
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--binary", type=Path, required=True)
    cli.add_argument("--artifacts", type=Path, required=True)
    cli.add_argument("--case", choices=("unique", "duplicate"), required=True)
    cli.add_argument("--line", type=int, choices=(11, 71), default=71)
    cli.add_argument("--trace-all", action="store_true")
    args = cli.parse_args()
    args.binary = args.binary.resolve(strict=True)
    args.artifacts = args.artifacts.absolute()
    args.artifacts.mkdir(parents=True, exist_ok=True)
    args.lsp = None
    out = Path(tempfile.mkdtemp(prefix=args.case+"-", dir=args.artifacts))
    sample, target = fixtures(out, args.case == "duplicate", args.line)
    cwd = out / "launcher"
    cwd.mkdir()
    report = dict(case=args.case, target=str(target), line=args.line, ok=False, states=[], operations=[], paint={},
                  script_sha256=digest(Path(__file__)))
    try:
        with display_server() as display, launch(args, out, sample, display, report, start_dir=cwd) as (win, proc):
            test = Navigation(args, sample, out, display, win, proc, report, start + (60 if args.trace_all else 9.45))
            try:
                test.navigate(target)
            finally:
                try:
                    test.image("end")
                finally:
                    test.close()
        report.update(ok=True, functional=True)
    except Exception as exc:
        report["error"] = f"{type(exc).__name__}: {exc}"
    report["seconds"] = time.monotonic() - start
    if report["seconds"] > 10:
        report.update(ok=False, over_budget=True)
        report.setdefault("error", "10-second wall-clock limit exceeded")
    (out / "case.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(out, report["seconds"], report["ok"], report.get("error", ""))
    raise SystemExit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
