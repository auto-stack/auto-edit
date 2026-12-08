# APE Wave VI Base C：`editor.syntax/v2` + `editor.folding/v1` + `editor.decoration/v1`（modules/ape-syntax-fold-decor）

> 来源：PLAN-033 交付（`specs/auto-edit/plugins/syntax-fold-decor/` + `editor_store.at` / `app.at` 接线）+
> `ape_syntax_fold_decor_e2e.py`（11/11 PASS）+ `ape_auto_lang_dev_e2e.py`（18/18 PASS）+
> `ape_editor_tab_e2e.py`（10/10 PASS）+ `ape_diff_e2e.py`（14/14 PASS）。

## 1. 第一方插件 `autoedit.syntax-fold-decor`

位于 `specs/auto-edit/plugins/syntax-fold-decor/`（`ape.plugin/v2`，`host: "autoedit"`）：
- `editor.syntax/v2`（`syntax_v2.json`）：关键词、行注释 `//`、块注释 `/* ... */` 视口增量高亮，跨视口切片传递 `carry_state` / `next_state`（`"block_comment"`）。
- `editor.folding/v1`（`folding.json`）：`// #region` 与 `// #endregion` 标记对折叠区覆写（`strategy: "marker_pair"`）。
- `editor.decoration/v1`（`decorations.json`）：`TODO`（`gutter_badge`, `warning`）、`FIXME`（`gutter_badge`, `error`）、`NOTE`（`line_end`, `info`）。

## 2. `EditorStore` 与 `App` 接线契约

- `ApeSyntaxViewportRefresh`：调用 `code_editor_ape_syntax_viewport(.tabs[.tab].key, .ape_syn2_start_line, .ape_syn2_end_line, .ape_syn2_carry_state)`，先以 `raw.contains("\"next_state\":null")` 守卫 `next_state`（为 `null` 时置 `""`），并统计 `tokens` 至 `ape_syn2_token_count`。
- `ApeFoldingRefresh` / `ApeFoldToggleFirst`：调用 `code_editor_ape_folding` 刷新 `ape_fold_count` / `ape_fold_first_start` / `ape_fold_first_end`，并通过 `code_editor_fold_toggle` 与 `code_editor_fold_hidden_count` 更新 `.fold_hidden`。
- `ApeDecorationsRefresh`：调用 `code_editor_ape_decorations` 按视口 `[ape_decor_start_line, ape_decor_end_line]` 统计 `ape_decor_count`、`ape_decor_first_text`、`ape_decor_first_line`。
- `ApeViewRefreshAll`：一次刷新三项视口视图扩展。插件经 `auto-ape revoke` 撤销后，`ApeFoldingRefresh` 与 `ApeDecorationsRefresh` 自动清空折叠与装饰并回填错误状态。
