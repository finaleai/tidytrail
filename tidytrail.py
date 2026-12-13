"""Sort one directory by file type, with a preview and a reversible journal."""

import argparse
import json
import os
import stat
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4


GROUPS = {
    "Images": "jpg jpeg png gif webp svg heic bmp tif tiff avif",
    "Documents": "pdf doc docx odt ppt pptx rtf txt md epub",
    "Data": "csv tsv xls xlsx ods json parquet",
    "Audio": "mp3 m4a wav flac aac ogg",
    "Videos": "mp4 mov mkv webm avi m4v",
    "Archives": "zip tar gz bz2 xz 7z rar",
}
CATEGORY = {f".{ext}": group for group, exts in GROUPS.items() for ext in exts.split()}


@dataclass(frozen=True)
class Move:
    name: str
    group: str
    signature: tuple[int, int, int, int]


def is_special(info):
    flags = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(
        flags & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_REPARSE_POINT)
    )


def signature(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or is_special(info):
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def valid_name(name):
    if not isinstance(name, str) or not name or name.startswith((".", "~$")):
        return False
    if any(c in name for c in "/\\:\0"):
        return False
    if hasattr(os.path, "isreserved"):
        return not os.path.isreserved(name)
    return not Path(name).is_reserved()


def discover(root):
    for path in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
        group = CATEGORY.get(path.suffix.lower())
        if not group or not valid_name(path.name):
            continue
        stamp = signature(path)
        if stamp is not None:
            yield Move(path.name, group, stamp)


def write_journal(root, moves):
    # Persist the plan before moving anything so an interrupted run is recoverable.
    path = root / f".tidytrail-{uuid4().hex}.json"
    with path.open("x", encoding="utf-8") as stream:
        json.dump([asdict(move) for move in moves], stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    return path


def read_journal(root, filename):
    if (Path(filename).name != filename or not filename.startswith(".tidytrail-")
            or not filename.endswith(".json") or ":" in filename):
        raise ValueError("Expected a .tidytrail-*.json filename in the target folder")
    path = root / filename
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("Expected a regular journal file")
    rows = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("Invalid journal")
    moves = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid journal entry")
        name, group, stamp = (row.get(key) for key in ("name", "group", "signature"))
        if (not valid_name(name) or not isinstance(group, str) or group not in GROUPS
                or not isinstance(stamp, list) or len(stamp) != 4
                or not all(type(value) is int for value in stamp)):
            raise ValueError("Invalid journal entry")
        moves.append(Move(name, group, tuple(stamp)))
    return moves


def move_exclusive(source, target):
    if os.name == "nt":
        # Windows rename fails if the destination already exists.
        source.rename(target)
    else:
        # POSIX rename can replace a file. Link first to reserve the name.
        target.hardlink_to(source)
        source.unlink()


def check(root, move, undo):
    folder = root / move.group
    if os.path.lexists(folder):
        info = folder.lstat()
        if not stat.S_ISDIR(info.st_mode) or is_special(info):
            raise ValueError("unsafe category folder")
    source, target = root / move.name, folder / move.name
    if undo:
        source, target = target, source
    if os.path.lexists(target):
        raise ValueError("destination occupied")
    if signature(source) != move.signature:
        raise ValueError("file changed or replaced")
    return source, target


def validate_folder(root):
    root = root.resolve(strict=True)
    if not root.is_dir() or root == root.parent:
        raise ValueError("Choose a folder below the filesystem root")
    return root


def execute(root, ready, undo):
    """Only move the files in the confirmed preview, checking each again."""
    for move in ready:
        try:
            source, target = check(root, move, undo)
            target.parent.mkdir(exist_ok=True)
            move_exclusive(source, target)
        except (OSError, ValueError) as error:
            yield move, error
        else:
            yield move, None


def run(root, apply=False, undo=None):
    root = validate_folder(root)
    moves = read_journal(root, undo) if undo else list(discover(root))
    print(("APPLY" if apply else "PREVIEW") + (" UNDO" if undo else " SORT"))
    ready = []
    for move in moves:
        try:
            source, target = check(root, move, undo)
            print(f"  {source.relative_to(root)} -> {target.relative_to(root)}")
            ready.append(move)
        except (OSError, ValueError) as error:
            print(f"  SKIP {move.name!r}: {error}")
    print(f"{len(ready)} planned, {len(moves) - len(ready)} skipped")
    if not apply or not ready:
        return 0
    if not undo:
        journal = write_journal(root, ready)
        print(f"Undo journal: {journal.name}")
    done = 0
    for move, error in execute(root, ready, undo):
        if error:
            print(f"  FAILED {move.name!r}: {error}", file=sys.stderr)
        else:
            done += 1
    print(f"{done} moved, {len(ready) - done} failed")
    return int(done != len(ready))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="folder to organize (non-recursive)")
    parser.add_argument("--apply", action="store_true", help="perform the previewed operations")
    parser.add_argument("--undo", metavar="JOURNAL", help="reverse a run using its journal filename")
    args = parser.parse_args()
    try:
        return run(args.folder, args.apply, args.undo)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    # Keep non-ASCII filenames readable when redirecting Windows output.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
