# autoedit.diff-json-toml

Key-order-insensitive semantic diff provider (`diff.provider/v1`, `canonical_lines` mode) for `.json` and `.toml` files.

- Canonicalizes nested JSON objects/arrays and TOML `[section]` + `key = value` entries into sorted key-path lines.
- Preserves exact 1-based `orig_line_a` / `orig_line_b` mappings so `DiffEditJumpA/B` jumps to the real line in the original file.
- Emits structured `diagnostics` on syntax errors so AutoEdit automatically falls back to native text diff.

## Pack & Install
```powershell
auto-ape pack-pkg pac.at . autoedit.diff-json-toml-1.0.0.apepkg
auto-ape --host autoedit install <AUTO_APE_ROOT> autoedit.diff-json-toml-1.0.0.apepkg
```
