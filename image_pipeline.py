"""导入、缩图、裁切及原尺寸导出共用的图像处理流程。"""
import math
import os
import tempfile
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageOps

from colors import SPACES, pixels, process_rgb, split


RATIOS = ("1:2", "9:16", "2:3", "3:4", "5:6", "1:1", "6:5", "4:3", "3:2", "16:9", "2:1", "21:9")


def crop_frame(data, ratio):
    if not ratio:
        return data
    width_units, height_units = map(int, ratio.split(":"))
    height, width = data.shape[:2]
    crop_width = min(width, max(1, round(height * width_units / height_units)))
    crop_height = min(height, max(1, round(width * height_units / width_units)))
    left, top = (width - crop_width) // 2, (height - crop_height) // 2
    return data[top:top + crop_height, left:left + crop_width]


def grayscale_8bit(image):
    """16 位按固定位深转换，浮点归一化图和普通灰度图沿用各自的标度。"""
    if image.mode.startswith("I;16"):
        values = np.asarray(image, dtype=np.uint16)
        return Image.fromarray((values >> 8).astype(np.uint8))

    values = np.array(image, dtype=np.float64)
    finite = np.isfinite(values)
    if not finite.any():
        raise ValueError("图片中没有有效的灰度值。")
    low = values.min(where=finite, initial=np.inf)
    high = values.max(where=finite, initial=-np.inf)
    if image.mode == "F" and 0 <= low and high <= 1:
        values *= 255
    elif (low < 0 or high > 255) and high > low:
        # 带符号或超出 8 位的 I/F 图按实际范围拉伸，避免直接截成黑白。
        values -= low
        values *= 255 / (high - low)
    np.nan_to_num(values, copy=False, nan=0, posinf=255, neginf=0)
    np.clip(values, 0, 255, out=values)
    return Image.fromarray(np.rint(values, out=values).astype(np.uint8))


def decode_image(image):
    image = ImageOps.exif_transpose(image)
    alpha = None
    if "A" in image.getbands():
        alpha = image.getchannel("A")
    elif "transparency" in image.info:
        alpha = image.convert("RGBA").getchannel("A")
    if image.mode in ("I", "F") or image.mode.startswith("I;16"):
        profile = image.info.get("icc_profile")
        image = grayscale_8bit(image)
        if profile:
            image.info["icc_profile"] = profile
    if image.info.get("icc_profile"):
        profile = ImageCms.ImageCmsProfile(BytesIO(image.info["icc_profile"]))
        base = image if image.mode in ("CMYK", "L") else image.convert("RGB")
        rgb = ImageCms.profileToProfile(base, profile, ImageCms.createProfile("sRGB"), outputMode="RGB")
    else:
        rgb = image.convert("RGB")
    if alpha is not None:
        rgb.putalpha(alpha)
    return rgb


PREVIEW_SIZE = (1200, 1200)
COVER_SIZE = (400, 300)


def thumbnail(image, size=PREVIEW_SIZE):
    """缩图时让透明像素的隐藏颜色不参与插值。"""
    image.thumbnail(size)
    return np.asarray(image)


def prepare_image(image):
    alpha = np.asarray(image.getchannel("A")) if "A" in image.getbands() else None
    rgb = image.convert("RGB") if image.mode != "RGB" else image
    original = np.asarray(rgb)
    reduced = image if alpha is not None else rgb
    return original, alpha, thumbnail(reduced.copy())


def with_alpha(rgb, alpha):
    if alpha is None:
        return rgb
    return np.dstack((rgb, alpha))


def thumbnail_size(width, height, bounds):
    """与 Pillow 的 thumbnail 一样，取最接近原宽高比的整数尺寸。"""
    w, h = bounds
    if width <= w and height <= h:
        return width, height
    aspect = width / height
    if w / h >= aspect:
        x = max(1, int(h * aspect))
        return min((x, x + 1), key=lambda n: abs(aspect - n / h)), h
    y = max(1, int(w / aspect))
    return w, min((y, y + 1), key=lambda n: abs(aspect - w / n))


def preview_reduction(frame, size, transparent):
    """对应 Pillow thumbnail 的两轴整数预缩。透明图直接用预乘通道插值。"""
    height, width = frame.shape[:2]
    if transparent:
        return 1, 1
    return max(1, width // (2 * size[0])), max(1, height // (2 * size[1]))


def _processed_strip(rgb, alpha, settings, white, clipping, merge_clipping):
    tile = Image.fromarray(process_rgb(rgb, settings, clipping=clipping, merge_clipping=merge_clipping))
    if alpha is None:
        return tile
    mask = Image.fromarray(alpha)
    if white:
        background = Image.new("RGB", tile.size, "white")
        background.paste(tile, mask=mask)
        return background
    tile.putalpha(mask)
    return tile


def _vertical_bands(height, target, factor, budget):
    """按输出行划分区段，保留双三次插值需要的上下邻行。"""
    width, rows = target
    source_rows = (height + factor - 1) // factor
    scale = height / factor / rows
    overlap = math.ceil(2 * scale)
    limit = budget // width
    step = rows if source_rows <= limit else max(1, int((limit - 2 * overlap - 2) / scale))
    for y in range(0, rows, step):
        end = min(y + step, rows)
        top = max(0, math.floor(y * scale) - overlap)
        bottom = min(source_rows, math.ceil(end * scale) + overlap)
        box = (0, y * scale - top, width, min(end * scale, height / factor) - top)
        next_top = max(0, math.floor(end * scale) - overlap) if end < rows else bottom
        yield y, end, top, bottom, box, next_top


def process_image(original, alpha, settings, *, task=None, white=False, clipping=None,
                  merge_clipping=None, bounds=None, budget=4_000_000):
    """按原尺寸逐行调色。预览先水平缩放，再分段做垂直插值。"""
    height, width = original.shape[:2]
    transparent = alpha is not None and not white
    target = thumbnail_size(width, height, bounds) if bounds else (width, height)
    shrinking = target != (width, height)
    fx, fy = preview_reduction(original, target, transparent)
    rows = max(1, 180_000 // width // fy)
    mode = "RGBA" if transparent else "RGB"
    output = Image.new(mode, target)
    bands = _vertical_bands(height, target, fy, budget) if shrinking else [(0, height, 0, height, None, height)]
    previous = None
    done = 0
    for y, end, top, bottom, box, next_top in bands:
        if shrinking:
            band = Image.new("RGBa" if transparent else "RGB", (target[0], bottom - top))
            if previous is not None:
                # 重叠行复用，避免重复调色或重复计算裁剪像素。
                band.paste(previous, (0, 0))
                previous = None
        else:
            band = output
        for start in range(done, bottom, rows):
            if task and task.isInterruptionRequested():
                return None
            part = slice(start * fy, min(height, min(bottom, start + rows) * fy))
            mask = alpha[part] if alpha is not None else None
            tile = _processed_strip(original[part], mask, settings, white, clipping, merge_clipping)
            if shrinking:
                if transparent:
                    tile = tile.convert("RGBa")
                if fx > 1 or fy > 1:
                    tile = tile.reduce((fx, fy))
                if width != target[0]:
                    tile = tile.resize((target[0], tile.height), Image.Resampling.BICUBIC,
                                       box=(0, 0, width / fx, tile.height))
            band.paste(tile, (0, start - top))
            if task and hasattr(task, "progress"):
                task.progress.emit(80 * part.stop // height)
        if shrinking:
            if task and task.isInterruptionRequested():
                return None
            resized = band.resize((target[0], end - y), Image.Resampling.BICUBIC, box=box)
            output.paste(resized.convert("RGBA") if transparent else resized, (0, y))
            done = bottom
            if next_top < bottom:
                previous = band.crop((0, next_top - top, target[0], bottom - top))
            del band
    return output


def project_thumbnail(original, alpha, settings, task=None):
    ratio = settings.get("ratio")
    frame = crop_frame(original, ratio)
    mask = crop_frame(alpha, ratio) if alpha is not None else None
    image = process_image(frame, mask, settings, task=task, white=True, bounds=COVER_SIZE, budget=750_000)
    if image is not None:
        return np.asarray(image)


def preview_images(source, frame, alpha, settings, histogram, task):
    """拖动时使用小图，稳定后按导出顺序计算。直方图和多通道预览复用结果。"""
    clipping, merged = [], []
    if task.cached is not None:
        result = task.cached.image
        counts = task.cached.clipped
        rgb = result[..., :3]
    elif (not settings.get("ratio") and not any(settings["values"]) and
          settings["mode"] != 1 and (all(settings["checks"]) or
          (settings["mode"] == 2 and not settings.get("grid_output")))):
        result = source
        rgb = source[..., :3]
    elif frame is None:
        rgb = process_rgb(source[..., :3], settings, clipping=clipping, merge_clipping=merged)
        result = with_alpha(rgb, source[..., 3] if source.shape[2] == 4 else None)
    else:
        image = process_image(frame, alpha, settings, task=task, clipping=clipping,
                              merge_clipping=merged, bounds=PREVIEW_SIZE)
        if image is None or task.isInterruptionRequested():
            return None
        result = np.asarray(image)
        rgb = result[..., :3]
    if task.isInterruptionRequested():
        return None
    space = settings["space"]
    mode = settings["mode"]
    names = list(SPACES[space])
    channels = []
    if mode == 2:
        if task.cached:
            channels = task.cached.channels
        else:
            mask = result[..., 3] if result.shape[2] == 4 else None
            for part in split(rgb, space):
                gray = np.repeat(pixels(part)[..., None], 3, axis=2)
                channels.append(with_alpha(gray, mask))
            if len(names) == 3:
                channels.append(result)
        if len(names) == 3:
            names.append("合并结果" if settings.get("grid_output") else "调色结果")
    series = []
    if histogram is not None:
        data = source if histogram == 1 else result
        series_names = names.copy()
        if histogram == 1 or mode == 0:
            values = (pixels(part) for part in split(data[..., :3], space))
        elif mode == 1:
            series_names = [names[settings["channel"]]]
            values = [rgb[..., 0]]
        else:
            values = [ch[..., 0] for ch in channels[:len(SPACES[space])]]
            if len(values) == 3:
                series_names[-1] = "调色图 · 亮度 Y"
                values.append(pixels(split(rgb, "YCrCb")[0]))
        visible = data[..., 3] != 0 if data.shape[2] == 4 else None
        for name, value in zip(series_names, values):
            if visible is not None:
                value = value[visible]
            series.append((name, np.bincount(value.ravel(), minlength=256)))
    if task.cached is None:
        counts = (sum(clipping), sum(merged))
    return result, channels, names, series, counts


def file_revision(path):
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size, stat.st_ino


def export_image(task, path, fmt, original, alpha, settings, revision):
    temp = None
    try:
        output = process_image(original, alpha, settings, task=task, white=fmt != "PNG")
        if output is None:
            return
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            output.save(stream, format=fmt)
        task.progress.emit(90)
        expected_size = output.size
        del output
        with Image.open(temp) as image:
            if image.format != fmt or image.size != expected_size:
                raise ValueError("导出格式校验失败")
            image.load()
        if task.isInterruptionRequested():
            return
        if revision != file_revision(path):
            raise ValueError("目标文件已被修改，已停止导出。")
        os.replace(temp, path)
        task.committed = True
    finally:
        if temp:
            temp.unlink(missing_ok=True)
