# autoedit.auto-lang-dev

First-party APE Wave VI Base B/D self-hosting pack for AutoLang (`.at`):

- `process.task/v1` (`tasks.json`): `auto.check`, `auto.build`, `auto.run`, `auto.test` with `problem_matcher: "auto"`.
- `language.lsp/v1` (`lsp.json`): `auto-lsp` stdio LSP session for symbols, go-to-definition, formatting, and `did_open`/`did_change`/`did_save`/`did_close`.
- `editor.outline/v1` (`outline.json`): syntax fallback outline rules when `auto-lsp` is unavailable.
- `activation_events`: `on_did_save:.at`, `on_did_change:auto`.
