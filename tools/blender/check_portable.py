"""Check a self-contained Blender edit after extracting it to a fresh folder.

  blender --background --disable-autoexec edit.blend --python-exit-code 1 --python tools/blender/check_portable.py

The .blend belongs at the root of the folder. Check every unpacked path Blender reports,
including the sequencer's own sound paths, plus individual image strip frames. Read only.
For flat edits with ordinary files. Linked libraries, tiled textures and simulation caches
need separate checks in the application that created them.
"""
import os
from pathlib import Path, PureWindowsPath


def problem(root, raw):
    """Resolve Blender's // prefix from the saved edit, independent of the working directory."""
    if not raw.startswith('//'):
        return 'absolute or missing Blender // prefix'
    name = raw[2:].replace('\\', '/')
    if PureWindowsPath(name).anchor:
        return 'absolute path after //'
    try:
        path = (root / name).resolve()
        if root not in path.parents:
            return 'outside project'
        if not path.is_file():
            return 'missing file'
        if not path.stat().st_size:
            return 'empty file'
    except (OSError, RuntimeError) as e:
        return str(e)
    return None


def bundled(raw, asset_folders):
    """Blender 5 can list its own brush library in a saved edit. Every installation brings that file along."""
    tail = raw.replace('\\', '/').partition('/datafiles/assets/')[2]
    return bool(tail) and '..' not in tail.split('/') and any((folder / tail).is_file() for folder in asset_folders)


def references(bpy):
    # Checking only bpy.data.sounds misses the absolute path kept by a sound strip.
    # packed=True tells blend_paths to skip files already inside the .blend.
    yield from bpy.utils.blend_paths(absolute=False, packed=True)
    for scene in bpy.data.scenes:
        editor = scene.sequence_editor
        if not editor:
            continue
        strips = editor.strips_all if hasattr(editor, 'strips_all') else editor.sequences_all
        for strip in strips:
            if strip.type == 'IMAGE':
                for element in strip.elements:
                    yield os.path.join(strip.directory, element.filename)


def main():
    import bpy

    if not bpy.data.filepath:
        raise RuntimeError('Open the saved edit before running this check')
    root = Path(bpy.data.filepath).resolve().parent
    # LOCAL is a portable Blender, SYSTEM a Linux package
    own = [Path(folder) / 'datafiles' / 'assets'
           for folder in map(bpy.utils.resource_path, ('LOCAL', 'SYSTEM')) if folder]
    paths = sorted(raw for raw in set(references(bpy)) if not bundled(raw, own))
    bad = 0
    for raw in paths:
        issue = problem(root, raw)
        if issue:
            print(f'FAIL {issue}: {raw}', flush=True)
            bad += 1
    print(f'{len(paths)} external paths checked, {bad} problems', flush=True)
    if bad:
        raise RuntimeError('Repair the paths in the source edit, save and test a fresh copy')


if __name__ == '__main__':
    main()
