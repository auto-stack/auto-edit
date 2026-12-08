# autoedit.diff-csv-table

First-party APE `ui.editor_tab/v1` plugin (`PLAN-031`) for column-aligned CSV/TSV table diffing.

- **Extension Point**: `ui.editor_tab/v1` (`payload: "source"`, `permissions: ["ui.render"]`)
- **Features**:
  - Column-aligned CSV/TSV diff rendered via `UiNode::Table`
  - Per-instance `"only_diff"` toggle via `code_editor_ape_tab_event`
  - Original 1-based `source_line` / `source_line_b` jump-back coordinates
