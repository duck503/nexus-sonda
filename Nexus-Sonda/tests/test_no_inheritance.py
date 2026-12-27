"""Guard: flashing never inherits anything from the old volume of the target drive.

The user picks a drive to flash a PSBBN image on and is warned that its data is erased, so the new exFAT must have exactly the
label and folders of the template, of the image's own exFAT or of the profile, never a mix with what the drive held before
(a folder left over from an old test used to be carried into every later flash).

A real flash needs a block device (the engine refuses regular files as targets), so this is a static check on the engine: it
walks the syntax tree of lib/goldendisk.py, where comments and strings cannot trigger or hide anything. The behaviour itself is
covered by the loop-device end-to-end tests in maintainer/linux/test_rex_e2e.py (lab only).
"""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "lib" / "goldendisk.py"
READERS = {"read_existing_part3_tree", "_read_existing_part3_tree"}


def _names(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            yield node.id, node.lineno
        elif isinstance(node, ast.Attribute):
            yield node.attr, node.lineno
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                yield a.name, node.lineno
                if a.asname:
                    yield a.asname, node.lineno
        elif isinstance(node, ast.arg):
            yield node.arg, node.lineno


def test_engine_does_not_read_the_old_volume_of_the_target():
    tree = ast.parse(ENGINE.read_text(encoding="utf-8"))
    hits = [(n, ln) for n, ln in _names(tree) if n in READERS]
    assert not hits, f"goldendisk.py reads the old volume of the target drive again: {hits}"


def test_engine_has_no_inherited_label_or_folders():
    tree = ast.parse(ENGINE.read_text(encoding="utf-8"))
    hits = [(n, ln) for n, ln in _names(tree) if n.lower().startswith(("inh_", "inherit"))]
    assert not hits, f"inheritance variables are back in goldendisk.py: {hits}"


def test_the_tree_reader_itself_is_still_available_for_images_and_templates():
    # The image's own exFAT and .bin templates are still read; only the target drive is never read for its layout.
    import sys
    sys.path.insert(0, str(ROOT / "lib"))
    from ssr import exfat
    assert callable(exfat.read_exfat_tree) and callable(exfat.load_exfat_template)
