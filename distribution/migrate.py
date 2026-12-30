"""Offline import from a previous launcher version. No deletes from the old tree."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

FILES = ('.env', 'runtime/desktop.key', 'runtime/models', 'runtime/speech.json',
         'runtime/voice-profile.json', 'runtime/desktop-ui.json',
         'runtime/pi-sessions', 'runtime/pi-session-index.json', 'runtime/pi-agent',
         'runtime/mem0', 'runtime/tool-controls', 'runtime/environment-memory',
         'runtime/desktop-tools', 'runtime/extensions.json', 'runtime/wakeword.json')


def guard(p):
    if getattr(p.lstat(), 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or p.is_symlink():
        raise ValueError('Linked profile data must be migrated manually')


def inventory(root):
    result = {}
    def visit(p):
        guard(p)
        if p.is_dir():
            for child in p.iterdir():
                visit(child)
        elif p.is_file():
            with p.open('rb') as f:
                result[p.relative_to(root).as_posix()] = hashlib.file_digest(f, 'sha256').hexdigest()
        else:
            raise ValueError('Unexpected profile file')
    guard(root)
    if (root/'runtime').exists():
        guard(root/'runtime')
    for entry in FILES:
        if (root/entry).exists():
            visit(root/entry)
    return result


def import_previous(root):
    versions = root.parents[1]
    receipt = root/'runtime/upgrade.json'
    if receipt.exists() or root.name != 'jarvis' or versions.name != 'JarvisVoice':
        return
    def version(p):
        return tuple(map(int, p.name.split('.')))
    older = [p for p in versions.iterdir() if re.fullmatch(r'\d+\.\d+\.\d+', p.name)
             and version(p) < version(root.parent) and (p/'jarvis/runtime/desktop-installed').exists()]
    if not older:
        return
    selected = max(older, key=version)
    guard(selected)
    source = selected/'jarvis'
    before = inventory(source)
    if not before:
        return
    # A partially retried copy may already contain identical files. Never overwrite a conflict.
    here = inventory(root)
    if any(before.get(key) != value for key, value in here.items()):
        raise FileExistsError('The target already has different user data')
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        stage = Path(tmp)
        for key in before:
            out = stage/key
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source/key, out)
        if inventory(stage) != before or inventory(source) != before:
            raise IOError('The previous profile changed during migration')
        for key in before.keys() - here.keys():
            dest = root/key
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.rename(stage/key, dest)
        if inventory(root) != before:
            raise IOError('Profile verification failed')
        record = stage/'receipt'
        record.write_text(json.dumps(dict(source=selected.name, files=len(before))), encoding='ascii')
        os.rename(record, receipt)


if __name__ == '__main__':
    import_previous(Path(__file__).resolve().parents[1])
