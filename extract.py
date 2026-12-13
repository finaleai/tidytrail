"""Copy selected file types into a separate library without modifying originals."""

import os
import re
import shutil
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from tidytrail import GROUPS, is_special, move_exclusive, signature, valid_name, validate_folder

DEFAULT_OUTPUT = "TidyTrail 提取"
TYPES = {
    "PDF": ("PDF", "pdf"),
    "Images": ("图片", GROUPS["Images"] + " jfif ico heif dng cr2 cr3 nef arw"),
    "Documents": ("其他文档", GROUPS["Documents"].removeprefix("pdf ")),
    "Data": ("表格与数据", GROUPS["Data"]),
    "Videos": ("视频", GROUPS["Videos"]),
    "Audio": ("音频", GROUPS["Audio"]),
    "Archives": ("压缩包", GROUPS["Archives"]),
}


def filters(selected, extra=""):
    result = {"." + ext: group for group in selected for ext in TYPES[group][1].split()}
    for token in re.split(r"[\s,，;；、]+", extra.strip()):
        if not token:
            continue
        token = token.lower().removeprefix(".")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_+-]{0,31}", token):
            raise ValueError("请填写扩展名，例如 dwg, psd, log")
        result.setdefault("." + token, "Custom")
    if not result:
        raise ValueError("请至少勾选一种类型，或填写自定义扩展名。")
    return result


@dataclass(frozen=True)
class Entry:
    source: Path
    target: Path
    stamp: tuple
    exists: bool = False


@dataclass
class Plan:
    root: Path
    output: Path
    entries: list
    errors: list

    @property
    def pending(self):
        return [item for item in self.entries if not item.exists]


def safe_dir(path):
    info = path.lstat()
    return stat.S_ISDIR(info.st_mode) and not is_special(info)


def ensure_dir(path, create=False):
    if path.is_symlink() or path.is_junction():
        raise ValueError(f"不能使用链接或联接目录：{path}")
    if create:
        path.mkdir(exist_ok=True)
    if os.path.lexists(path) and not safe_dir(path):
        raise ValueError(f"目录不可用或已被占用：{path}")


def same_bytes(source, target):
    with source.open("rb") as left, target.open("rb") as right:
        while True:
            block = left.read(1024 * 1024)
            if block != right.read(1024 * 1024):
                return False
            if not block:
                return True


def choose_target(source, stamp, folder, reserved, cache):
    number = 1
    while True:
        name = source.name if number == 1 else f"{source.stem} ({number}){source.suffix}"
        number += 1
        target = folder / name
        if target in reserved:
            continue
        if not os.path.lexists(target):
            return Entry(source, target, stamp)
        existing = signature(target)
        if existing is None or existing[2] != stamp[2]:
            continue
        pair = (source, target)
        if cache.get(pair) == (stamp, existing) or same_bytes(source, target):
            cache[pair] = (stamp, existing)
            return Entry(source, target, stamp, True)


def scan(root, output, kinds, recursive=True, cache=None):
    root = validate_folder(root)
    output = Path(os.path.abspath(output))
    ensure_dir(output)
    output = output.resolve()
    if output == root or root.is_relative_to(output):
        raise ValueError("输出位置不能是来源目录或它的上级目录。请选择独立目录或来源的子目录。")
    if not output.parent.is_dir():
        raise ValueError("输出位置的上级目录不存在，请重新选择。")
    plan = Plan(root, output, [], [])
    reserved = set()
    if cache is None:
        cache = {}

    for directory, folders, files in root.walk(on_error=plan.errors.append):
        descend = []
        if recursive:
            for name in sorted(folders, key=str.casefold):
                child = directory / name
                if child == output or not valid_name(name) or name == DEFAULT_OUTPUT:
                    continue
                try:
                    if safe_dir(child):
                        descend.append(name)
                except OSError as exc:
                    plan.errors.append(exc)
        folders[:] = descend
        for name in sorted(files, key=str.casefold):
            source = directory / name
            group = kinds.get(source.suffix.lower())
            if not group or not valid_name(name):
                continue
            try:
                stamp = signature(source)
                if stamp is None:
                    continue
                folder = output / group
                ensure_dir(folder)
                item = choose_target(source, stamp, folder, reserved, cache)
                reserved.add(item.target)
                plan.entries.append(item)
            except (OSError, ValueError) as exc:
                plan.errors.append(exc)
    return plan


def copy_one(plan, item):
    """Write to a private temporary file, then publish it without replacing anything."""
    if item.exists:
        raise ValueError("已提取")
    source, target = item.source, item.target
    if (not source.is_relative_to(plan.root) or source.resolve(strict=True) != source
            or signature(source) != item.stamp):
        raise ValueError(f"来源文件已变更，请重新预览：{source.name}")
    if target.parent.parent != plan.output or plan.output.resolve() != plan.output:
        raise ValueError("输出路径已变化，请重新选择。")
    ensure_dir(plan.output, create=True)
    ensure_dir(target.parent, create=True)
    if os.path.lexists(target):
        raise FileExistsError(f"目标已存在，请刷新预览：{target.name}")
    temp = None
    try:
        with source.open("rb") as original, tempfile.NamedTemporaryFile(
                dir=target.parent, prefix=".tidytrail-", suffix=".part", delete=False) as stream:
            temp = Path(stream.name)
            shutil.copyfileobj(original, stream, 1024 * 1024)
        if temp.stat().st_size != item.stamp[2] or signature(source) != item.stamp:
            raise ValueError(f"复制期间文件有变动：{source.name}")
        os.utime(temp, ns=(temp.stat().st_atime_ns, item.stamp[3]))
        move_exclusive(temp, target)
        temp = None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def transfer(plan, entries, cache):
    results = []
    for item in entries:
        try:
            copy_one(plan, item)
            cache[(item.source, item.target)] = (item.stamp, signature(item.target))
        except (OSError, ValueError) as exc:
            results.append((item, str(exc)))
        else:
            results.append((item, None))
    return results


def stable_entries(previous, current):
    """Automatic mode waits for two consecutive identical observations."""
    seen = {(item.source, item.stamp) for item in previous.entries}
    return [item for item in current.pending if (item.source, item.stamp) in seen]
