"""Build-only AV writer for the Windows release.

Large editor handlers exceed the SDK's single batch staging limit. Use the
standard AV cache writer's bounded transactions for these handlers too.
Only the preparation EXE uses this local Cargo source override. The final
product uses the unmodified SDK to admit and execute the resulting program.
"""
import json
import shutil


def configure(stack, base, host):
    original = stack / "auto-lang/crates/av"
    private = base / "ace-av"
    # Keep every dependency on the same source as the production application.
    shutil.copytree(original, private, dirs_exist_ok=True)
    manifest = (original / "Cargo.toml").read_text(encoding='utf8')
    manifest = manifest.replace('path = "../', 'path = "' + original.parent.as_posix() + '/')
    (private / 'Cargo.toml').write_text(manifest, encoding='utf8')
    folder = private / 'src/age_package/live_session'
    source = (folder / 'lazy.rs').read_text(encoding='utf8')
    widget = (folder / 'cache.rs').read_text(encoding='utf8')
    # Reuse the SDK's regular framed-batch implementation identically. The
    # manifest and all ABC verification remain the stock implementation.
    start = source.index('        if !pending.is_empty() {',source.index('    fn save_bundle('))
    end = source.index('        for (idx, (name, owner_schema, owner_module',start)
    body_start = widget.index('        fn flush_batch(')
    body_end = widget.index('        let mut unit_entries =',body_start)
    constants = ''.join('        ' + l + '\n' for l in widget.splitlines() if l.startswith('const MAX_BATCH_'))
    assert constants.count('const ') == 2
    body = widget[body_start:body_end].replace('&cache.store,','cache.store_ref(),').replace('widget unit','lazy unit')
    body = body.replace('            batch.clear();', '''            if ids.len() != batch.len() {
                return Err("incomplete lazy handler batch".into());
            }
            batch.clear();''')
    replaced = constants + '''
        let cache = &store;
        let mut units_written = 0usize;
        let expected = pending.len();
''' + body + '''        if units_written != expected {
            return Err("incomplete lazy handler cache".into());
        }
        if std::env::var_os("AUTO_AV_CACHE_DIAG").is_some() {
            eprintln!("[ace-prep] persisted lazy handler {entry_name}, new_units={units_written}");
        }
'''
    (folder / 'lazy.rs').write_text(source[:start] + replaced + source[end:],encoding='utf8')
    cargo = host / 'Cargo.toml'
    cargo.write_text(cargo.read_text(encoding='utf8').replace('name = "auto-edit"', 'name = "auto-edit-av-prep"'), encoding='utf8')
    config = host / '.cargo/config.toml'
    config.parent.mkdir(exist_ok=True)
    config.write_text('paths = [' + json.dumps(private.as_posix()) + ']\n',encoding='utf8')
    return "auto-edit-av-prep"
