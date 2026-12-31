"""本地项目库。每个项目文件包含原图、编辑参数和结果缩略图。"""
import json
import os
import re
import shutil
import tempfile
from collections import OrderedDict
from dataclasses import dataclass, replace as updated
from threading import Lock
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

import numpy as np
from PIL import Image

from colors import SPACES
from image_pipeline import RATIOS, file_revision, project_thumbnail


def valid_name(name):
    name = name.strip()
    if (not name or len(name) > 64 or name.endswith(".") or
            any(ord(c) < 32 or c in '<>:"/\\|?*' for c in name) or
            (os.path.isreserved(name) if hasattr(os.path, "isreserved") else Path(name).is_reserved())):
        raise ValueError("名称须为 1 到 64 个字符，不能使用系统保留名、路径符号或以句点结尾。")
    return name


def available_name(folder, name, extension=".cproj"):
    name = name.strip()[:64]
    if not (folder / (name + extension)).exists():
        return name
    match = re.fullmatch(r"(.+) · 版本(\d+)", name)
    base = match[1] if match else name
    number = int(match[2]) + 1 if match else 2
    while True:
        suffix = f" · 版本{number}"
        candidate = base[:64 - len(suffix)] + suffix
        if not (folder / (candidate + extension)).exists():
            return candidate
        number += 1


@dataclass(frozen=True)
class Project:
    path: Path
    modified: float
    preview: bytes | None  # RGB 像素，空字节表示损坏，None 表示尚未解码
    settings: dict | None
    preview_size: tuple[int, int] | None = None
    revision: tuple | None = None


@dataclass(frozen=True)
class TrashEntry:
    directory: Path
    original: Path
    is_folder: bool
    deleted: float


class ProjectStore:
    ZIP_LIMIT = 2**31
    CACHE_ENTRIES = 1024
    CACHE_BYTES = 64 * 1024 * 1024

    def __init__(self, root):
        self.root = Path(root)
        self.archive = self.root / ".archive"
        self.trash = self.root / ".trash"
        self.cache = OrderedDict()
        self._cache_bytes = 0
        self._cache_lock = Lock()

    revision = staticmethod(file_revision)

    def _drop(self, path):
        item = self.cache.pop(path, None)
        if item is not None:
            self._cache_bytes -= len(item.preview or b"")

    def _invalidate(self, *paths):
        with self._cache_lock:
            for key in list(self.cache):
                if any(key.is_relative_to(path) for path in paths):
                    self._drop(key)

    def _cached(self, path, revision):
        with self._cache_lock:
            item = self.cache.get(path)
            if item is not None and item.revision == revision:
                self.cache.move_to_end(path)
                return item
            self._drop(path)
            return None

    def _remember(self, item):
        # 后台扫描与主线程按需加载封面可同时运行。仅在读写缓存时加锁。
        with self._cache_lock:
            previous = self.cache.get(item.path)
            if (previous and previous.revision == item.revision and previous.preview is not None
                    and item.preview is None):
                return
            if self.revision(item.path) != item.revision:
                return
            self._drop(item.path)
            self.cache[item.path] = item
            self._cache_bytes += len(item.preview or b"")
            while len(self.cache) > self.CACHE_ENTRIES or self._cache_bytes > self.CACHE_BYTES:
                self._drop(next(iter(self.cache)))

    def folders(self, parent=None):
        parent = parent or self.root
        if parent == self.root:
            parent.mkdir(parents=True, exist_ok=True)
        if parent == self.archive and not parent.exists():
            return []
        return sorted((p for p in parent.iterdir() if p.is_dir() and p not in (self.archive, self.trash)
                       and not p.is_symlink() and not p.is_junction()),
                      key=lambda p: (not self.pinned(p), p.name.casefold()))

    def all_folders(self, parent=None):
        for folder in self.folders(parent):
            yield folder
            yield from self.all_folders(folder)

    def label(self, folder):
        return " / ".join(folder.relative_to(self.root).parts)

    def pinned(self, folder):
        return (folder / ".pinned").is_file()

    def toggle_pin(self, folder):
        marker = folder / ".pinned"
        if self.pinned(folder):
            marker.unlink()
        else:
            marker.touch(exist_ok=False)

    def folder_path(self, parent, name):
        path = parent / valid_name(name)
        if path in (self.archive, self.trash):
            raise ValueError("该名称用于系统目录，请换一个名称。")
        return path

    def create_folder(self, name):
        folder = self.folder_path(self.root, name)
        self.root.mkdir(parents=True, exist_ok=True)
        folder.mkdir()
        return folder

    def _check_location(self, path):
        if (not path.is_relative_to(self.root) or ".." in path.parts or path in (self.root, self.archive)
                or path.is_relative_to(self.trash)):
            raise ValueError("无法操作此位置。")
        for part in (path, *path.parents):
            if part == self.root:
                break
            if part.is_symlink() or part.is_junction():
                raise ValueError("无法操作目录链接。")
        if not path.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("路径超出项目库。")

    def move_to_trash(self, path):
        self._check_location(path)
        folder = path.is_dir()
        if not folder and (path.suffix.lower() != ".cproj" or not path.is_file()):
            raise ValueError("项目不存在或已被移走。")
        if self.trash.is_symlink() or self.trash.is_junction():
            raise ValueError("回收站位置无效。")
        self.trash.mkdir(exist_ok=True)
        directory = self.trash / uuid4().hex
        directory.mkdir()
        info = directory / "info.json"
        try:
            info.write_text(json.dumps({"original": path.relative_to(self.root).as_posix(),
                                        "folder": folder}, ensure_ascii=False), encoding="utf8")
            path.rename(directory / "item")
        except OSError:
            info.unlink(missing_ok=True)
            directory.rmdir()
            raise
        self._invalidate(path)

    def _trash_entry(self, directory):
        if (directory.parent != self.trash or not re.fullmatch(r"[a-f0-9]{32}", directory.name)
                or self.trash.is_symlink() or self.trash.is_junction() or directory.is_symlink()
                or directory.is_junction()):
            raise ValueError("无效的回收站条目。")
        info = directory / "info.json"
        item = directory / "item"
        if info.is_symlink() or info.stat().st_size > 65536 or item.is_symlink() or item.is_junction():
            raise ValueError("回收站条目异常。")
        data = json.loads(info.read_text(encoding="utf8"))
        original = self.root / data["original"]
        self._check_location(original)
        folder = data["folder"]
        if not isinstance(folder, bool):
            raise ValueError("回收站条目类型无效。")
        if folder and not item.is_dir():
            raise ValueError("回收站条目类型不匹配。")
        if not folder and (not item.is_file() or original.suffix.lower() != ".cproj"):
            raise ValueError("回收站条目类型不匹配。")
        return TrashEntry(directory, original, folder, info.stat().st_mtime)

    def deleted_items(self):
        if not self.trash.is_dir() or self.trash.is_symlink() or self.trash.is_junction():
            return []
        entries = []
        for directory in self.trash.iterdir():
            try:
                entries.append(self._trash_entry(directory))
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return sorted(entries, key=lambda entry: entry.deleted, reverse=True)

    def restore_deleted(self, entry, destination):
        if self._trash_entry(entry.directory) != entry:
            raise ValueError("回收站条目已变化，请刷新。")
        self._check_location(destination)
        if destination.exists():
            raise FileExistsError("已存在同名项目或文件夹。")
        if not entry.is_folder and destination.suffix.lower() != ".cproj":
            raise ValueError("项目文件名无效。")
        (entry.directory / "item").rename(destination)
        self._invalidate(destination)
        (entry.directory / "info.json").unlink()
        entry.directory.rmdir()

    def purge_deleted(self, entry):
        if self._trash_entry(entry.directory) != entry:
            raise ValueError("回收站条目已变化，请刷新。")
        item = entry.directory / "item"
        if entry.is_folder:
            shutil.rmtree(item)
        else:
            item.unlink()
        (entry.directory / "info.json").unlink()
        entry.directory.rmdir()

    def relocate(self, folder, parent, name=None):
        if parent == folder or parent.is_relative_to(folder):
            raise ValueError("不能迁移到自身或子文件夹。")
        target = self.folder_path(parent, name or folder.name)
        if target == folder and target.name == folder.name:
            return folder
        if target != folder and target.exists():
            raise FileExistsError("目标位置已有同名文件夹。")
        if parent == self.archive:
            parent.mkdir(exist_ok=True)
        folder.rename(target)
        self._invalidate(folder, target)
        return target

    def archive_folder(self, folder):
        parent = folder.parent.relative_to(self.root)
        target = self.relocate(folder, self.archive)
        (target / ".parent").write_text(str(parent), encoding="utf8")
        return target

    def restore_folder(self, folder, parent=None):
        marker = folder / ".parent"
        if parent is None:
            parent = self.root / marker.read_text(encoding="utf8") if marker.is_file() else self.root
            if not parent.resolve().is_relative_to(self.root.resolve()) or not parent.is_dir():
                parent = self.root
        target = self.relocate(folder, parent)
        (target / ".parent").unlink(missing_ok=True)
        return target

    @staticmethod
    def _extract_project(src, out, remaining, task):
        while True:
            if task and task.isInterruptionRequested():
                return None
            chunk = src.read(min(1024 * 1024, remaining + 1))
            if not chunk:
                return remaining
            if len(chunk) > remaining:
                raise ValueError("实际解压量超出项目库限制。")
            out.write(chunk)
            remaining -= len(chunk)

    def import_zip(self, source, task=None):
        self.root.mkdir(parents=True, exist_ok=True)
        with ZipFile(source) as archive, tempfile.TemporaryDirectory(dir=self.root) as temp:
            members = archive.infolist()
            if len(members) > 5000 or sum(item.file_size for item in members) > self.ZIP_LIMIT:
                raise ValueError("压缩包超出项目库限制。")
            remaining = self.ZIP_LIMIT
            root = None
            for item in members:
                if task and task.isInterruptionRequested():
                    return None
                parts = item.filename.rstrip("/").split("/")
                if any(valid_name(name) != name or name in (".", "..", ".archive", ".trash") for name in parts):
                    raise ValueError("无效项目路径。")
                if not item.is_dir() and parts[-1].casefold() in ("thumbs.db", ".ds_store"):
                    continue
                if root is None:
                    root = parts[0]
                if parts[0] != root:
                    raise ValueError("请选择单个项目文件夹的 ZIP。")
                dest = Path(temp).joinpath(*parts)
                if item.is_dir():
                    dest.mkdir(parents=True, exist_ok=True)
                elif len(parts) >= 2 and dest.name == ".pinned" and item.file_size == 0:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.touch(exist_ok=False)
                elif len(parts) >= 2 and dest.suffix.lower() == ".cproj":
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(item) as src, dest.open("xb") as out:
                        remaining = self._extract_project(src, out, remaining, task)
                    if remaining is None:
                        return None
                    self.load(dest)
                else:
                    raise ValueError("仅支持项目文件和文件夹。")
            if not root:
                raise ValueError("压缩包为空。")
            target = self.folder_path(self.root, root)
            if target.exists():
                raise FileExistsError("文件夹已存在，请先为原文件夹改名。")
            if task and task.isInterruptionRequested():
                return None
            (Path(temp) / root).rename(target)
            if task:
                task.committed = True
            self._invalidate(target)
            return target

    def rebuild_preview(self, path):
        revision = self.revision(path)
        image, settings = self.load(path)
        original = np.asarray(image.convert("RGB"))
        alpha = np.asarray(image.getchannel("A")) if "A" in image.getbands() else None
        result = project_thumbnail(original, alpha, settings)
        if revision is None or self.revision(path) != revision:
            raise ValueError("项目已被外部修改，请重新打开。")
        backup = path.with_suffix(".cproj.bak")
        index = 1
        while True:
            try:
                output = backup.open("xb")
                break
            except FileExistsError:
                index += 1
                backup = path.with_suffix(f".cproj.{index}.bak")
        try:
            with output, path.open("rb") as src:
                shutil.copyfileobj(src, output)
            self.save(path, original, result, settings, replace=True, alpha=alpha, revision=revision,
                      reuse_original=True)
        except Exception:
            backup.unlink(missing_ok=True)
            raise
        return backup

    def download(self, folder, destination, task=None):
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
            temp = Path(stream.name)
        try:
            with ZipFile(temp, "w") as output:
                for current in (folder, *self.all_folders(folder)):
                    relative = current.relative_to(folder.parent)
                    output.mkdir(relative.as_posix())
                    if self.pinned(current):
                        output.writestr((relative / ".pinned").as_posix(), b"")
                    for path in current.glob("*.cproj"):
                        if task and task.isInterruptionRequested():
                            return
                        if path.is_file() and not path.is_symlink():
                            output.write(path, (relative / path.name).as_posix())
            if not task or not task.isInterruptionRequested():
                os.replace(temp, destination)
                if task:
                    task.committed = True
        finally:
            temp.unlink(missing_ok=True)

    def projects(self, folder, *, lazy=False):
        items = []
        for path in folder.glob("*.cproj"):
            if not path.is_file() or path.is_symlink():
                continue
            revision = self.revision(path)
            if revision is None:
                continue
            cached = self._cached(path, revision)
            if cached and (lazy or cached.preview is not None):
                # 列表只持有元数据，避免已被淘汰的像素留在浏览器中。
                items.append(updated(cached, preview=None) if lazy and cached.preview else cached)
                continue
            settings = None
            preview = b""
            size = None
            try:
                with ZipFile(path) as archive:
                    settings = self.read_settings(archive)
                    if archive.getinfo("preview.jpg").file_size > 4 * 1024 * 1024:
                        raise ValueError("缩略图过大")
                    if "original.png" not in archive.namelist() or archive.getinfo("original.png").file_size > 512 * 1024 * 1024:
                        settings = None
                        raise ValueError("缺少原图")
                    if lazy:
                        # 只读图片头确定排版比例，像素仍由可见卡片按需读取。
                        with archive.open("preview.jpg") as stream, Image.open(stream) as thumb:
                            if thumb.width > 1024 or thumb.height > 1024:
                                raise ValueError("缩略图尺寸异常")
                            size = thumb.size
                        item = Project(path, revision[0] / 1e9, None, settings, size, revision)
                        self._remember(item)
                        items.append(item)
                        continue
                    preview = archive.read("preview.jpg")
                    with Image.open(BytesIO(preview)) as thumb:
                        if thumb.width > 1024 or thumb.height > 1024:
                            raise ValueError("缩略图尺寸异常")
                        preview = thumb.convert("RGB").tobytes()
                        size = thumb.size
            except (OSError, BadZipFile, KeyError, RuntimeError, ValueError, Image.DecompressionBombError):
                preview = b""
            item = Project(path, revision[0] / 1e9, preview, settings, size, revision)
            self._remember(item)
            items.append(item)
        return sorted(items, key=lambda p: p.modified, reverse=True)

    def thumbnail(self, item):
        revision = self.revision(item.path)
        if revision is None or (item.revision is not None and revision != item.revision):
            return b""
        if item.preview is not None:
            return item.preview
        cached = self._cached(item.path, revision)
        if cached and cached.preview is not None:
            return cached.preview
        try:
            with ZipFile(item.path) as archive:
                if archive.getinfo("preview.jpg").file_size > 4 * 1024 * 1024:
                    return b""
                data = archive.read("preview.jpg")
                with Image.open(BytesIO(data)) as thumb:
                    if thumb.width > 1024 or thumb.height > 1024:
                        return b""
                    if thumb.size != item.preview_size:
                        return b""
                    data = thumb.convert("RGB").tobytes()
        except (OSError, BadZipFile, KeyError, RuntimeError, ValueError, Image.DecompressionBombError):
            data = b""
        if self.revision(item.path) != revision:
            return b""
        self._remember(updated(item, preview=data, revision=revision))
        return data

    def save(self, path, original, result, settings, *, replace=False, alpha=None, task=None,
             revision=None, reuse_original=False):
        if path.exists() and not replace:
            raise FileExistsError("此文件夹中已有同名项目，请换一个名称。")
        if reuse_original and (not replace or revision is None or self.revision(path) != revision):
            raise ValueError("项目已被外部修改，请另存版本。")
        if result is None:
            result = project_thumbnail(original, alpha, settings, task)
            if result is None:
                return
        preview = Image.fromarray(result)
        if preview.mode == "RGBA":
            background = Image.new("RGB", preview.size, "white")
            background.paste(preview, mask=preview.getchannel("A"))
            preview = background
        preview.thumbnail((400, 300))
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
        try:
            with ZipFile(temp, "w") as archive:
                archive.writestr("settings.json", json.dumps(settings, ensure_ascii=False))
                with archive.open("original.png", "w") as stream:
                    if reuse_original:
                        # 已有项目只更新参数和封面，保留原始 PNG 字节。
                        try:
                            with ZipFile(path) as previous, previous.open("original.png") as source:
                                shutil.copyfileobj(source, stream)
                        except (BadZipFile, KeyError, RuntimeError) as error:
                            raise ValueError("原图已损坏，请另存版本。") from error
                    else:
                        image = Image.fromarray(original)
                        if alpha is not None:
                            image.putalpha(Image.fromarray(alpha))
                        image.save(stream, format="PNG", compress_level=3)
                with archive.open("preview.jpg", "w") as stream:
                    preview.save(stream, format="JPEG", quality=88)
            if task and task.isInterruptionRequested():
                return
            if replace:
                if (task or revision is not None) and self.revision(path) != revision:
                    raise ValueError("项目已被外部修改，请另存版本。")
                os.replace(temp, path)
            else:
                os.rename(temp, path)
            with self._cache_lock:
                self._drop(path)
            if task:
                task.committed = True
        finally:
            temp.unlink(missing_ok=True)

    def copy_version(self, source, destination):
        # 先在目标目录中完成复制和校验，再以新名称发布完整项目。
        with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
            temp = Path(stream.name)
        try:
            shutil.copyfile(source, temp)
            self.load(temp)
            os.rename(temp, destination)
            self._invalidate(destination)
        finally:
            temp.unlink(missing_ok=True)

    def read_settings(self, archive):
        try:
            if archive.getinfo("settings.json").file_size > 65536:
                raise ValueError("项目参数过大")
            settings = json.loads(archive.read("settings.json"))
            self.validate(settings)
            return settings
        except (BadZipFile, KeyError, TypeError, ValueError, RuntimeError, RecursionError) as error:
            raise ValueError("项目文件已损坏或版本不兼容。") from error

    def load_settings(self, path):
        try:
            with ZipFile(path) as archive:
                return self.read_settings(archive)
        except BadZipFile as error:
            raise ValueError("项目文件已损坏或版本不兼容。") from error

    def load(self, path):
        try:
            with ZipFile(path) as archive:
                settings = self.read_settings(archive)
                if archive.getinfo("original.png").file_size > 512 * 1024 * 1024:
                    raise ValueError("原图文件过大")
                with Image.open(BytesIO(archive.read("original.png"))) as image:
                    rgb = image.convert("RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB")
        except (BadZipFile, KeyError, TypeError, ValueError, RuntimeError,
                Image.DecompressionBombError) as error:
            raise ValueError("项目文件已损坏或版本不兼容。") from error
        return rgb, settings

    @staticmethod
    def validate(settings):
        space = settings["space"]
        values = settings["values"]
        checks = settings["checks"]
        if (type(settings["version"]) is not int or settings["version"] != 1 or space not in SPACES or
                settings.get("ratio") not in (None, *RATIOS) or
                type(settings.get("enhance", False)) is not bool or type(settings.get("grid_output", False)) is not bool or
                type(values) is not list or type(checks) is not list or
                len(values) != 3 or any(type(v) is not int or abs(v) > limit
                                        for v, limit in zip(values, (180, 100, 100))) or
                type(settings["mode"]) is not int or settings["mode"] not in range(3) or
                type(settings["channel"]) is not int or settings["channel"] not in range(len(SPACES[space])) or
                len(checks) != len(SPACES[space]) or any(type(v) is not bool for v in checks)):
            raise ValueError("项目参数无效。")
