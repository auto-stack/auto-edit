# autoedit.diff-filters

Beyond Compare style `diff.filter/v1` resource plugin for AutoEdit:
- `ws-trim`: ignores leading and trailing whitespace differences
- `line-comments`: marks `//` and `#` comment-only changes as unimportant
- `iso-timestamp`: marks ISO-8601 timestamp differences as unimportant

## Pack & Install
```powershell
auto-ape pack-pkg pac.at . autoedit.diff-filters-1.0.0.apepkg
auto-ape --host autoedit install <AUTO_APE_ROOT> autoedit.diff-filters-1.0.0.apepkg
```
