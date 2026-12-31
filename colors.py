"""颜色空间转换。RGB 输入为 0~255，其余分量归一化到 0~1。"""
import math

import numpy as np

SPACES = {
    "RGB": ["红 R", "绿 G", "蓝 B"],
    "CMYK": ["青 C", "品红 M", "黄 Y", "黑 K"],
    "HSI": ["色调 H", "饱和度 S", "强度 I"],
    "YCrCb": ["亮度 Y", "红色差 Cr", "蓝色差 Cb"],
}


def split(rgb, space):
    return _split(rgb.transpose(2, 0, 1).astype(np.float32, order="C") / 255, space)


def _split(channels, space):
    r, g, b = channels
    if space == "RGB":
        return [r, g, b]
    if space == "CMYK":
        peak = np.maximum(np.maximum(r, g), b)
        return [np.divide(peak - x, peak, out=np.zeros_like(x), where=peak > 0)
                for x in (r, g, b)] + [1 - peak]
    if space == "YCrCb":
        y = 0.299*r + 0.587*g + 0.114*b
        return [y, 0.5 + (r-y)/1.402, 0.5 + (b-y)/1.772]
    intensity = (r + g + b) / 3
    minimum = np.minimum(np.minimum(r, g), b)
    saturation = np.divide(intensity-minimum, intensity,
                           out=np.zeros_like(intensity), where=intensity > 0)
    hue = np.arctan2(math.sqrt(3)*(g-b), (r-g)+(r-b)) / (2*np.pi)
    return [hue % 1, saturation, intensity]


def pixels(values):
    return np.rint(np.clip(values, 0, 1)*255).astype(np.uint8)


def merge(parts, space, *, clipping=None):
    if space == "RGB":
        channels = parts
    elif space == "CMYK":
        channels = [(1-x)*(1-parts[3]) for x in parts[:3]]
    elif space == "YCrCb":
        y, cr, cb = parts
        r = y + 1.402*(cr-0.5)
        b = y + 1.772*(cb-0.5)
        channels = [r, (y-0.299*r-0.114*b)/0.587, b]
    else:
        h, s, i = parts
        # 色度平面上的单位方向投影到相差 120° 的三个 RGB 轴。
        angle = h * math.tau
        r = np.cos(angle)
        g = np.sin(angle) * (math.sqrt(3) / 2) - r * 0.5
        channels = _hsi_rgb(r, g, -r - g, s, i, clipping)
    if clipping is not None and space == "YCrCb":
        # 关闭亮度或色差后，逆变换可能越界。每个像素只计一次。
        outside = np.zeros_like(channels[0], dtype=bool)
        for channel in channels:
            outside |= (channel < -1e-6) | (channel > 1.000001)
        clipping.append(int(np.count_nonzero(outside)))
    return pixels(np.stack(channels, axis=-1))


def _hsi_rgb(r, g, b, saturation, intensity, clipping):
    """色度方向三分量和为零。按 HSI 定义将最小通道缩放到 I × (1 − S)。"""
    level = np.clip(intensity, 0, 1)
    depth = -np.minimum(np.minimum(r, g), b)
    scale = (level * saturation) / np.maximum(depth, 1e-12)
    channels = [level + x * scale for x in (r, g, b)]
    if clipping is not None:
        # 三个分量中任意一个越界都计入，避免同一像素重复统计。
        peak = np.maximum(np.maximum(channels[0], channels[1]), channels[2])
        clipped = (intensity < -1e-6) | (intensity > 1.000001) | (peak > 1.000001)
        clipping.append(int(np.count_nonzero(clipped)))
    return channels


def _adjust_channels(rgb, hue, saturation, brightness, *, enhance=False, clipping=None):
    """在灰轴垂直平面直接旋转色度，保留浮点值供提亮及后续通道操作使用。"""
    r, g, b = rgb.transpose(2, 0, 1).astype(np.float32, order="C")
    fade = enhance and brightness > 0
    if fade and not (hue or saturation):
        channels = [r / 255, g / 255, b / 255]
        if clipping is not None:
            clipping.append(0)
    else:
        total = r + g + b
        chroma = total - 3 * np.minimum(np.minimum(r, g), b)
        sat = np.minimum(chroma * (1 + saturation / 100) / np.maximum(total, 1), 1)
        level = total / 765
        if not fade:
            level += brightness / 100
        # 3R − (R+G+B) 等于去除灰度后的红分量的三倍。灰色的方向恒为零。
        angle = math.radians(hue)
        cos, sin = math.cos(angle), math.sqrt(3) * math.sin(angle)
        red = (3 * r - total) * cos + (b - g) * sin
        green = (3 * g - total) * cos + (r - b) * sin
        channels = _hsi_rgb(red, green, -red - green, sat, level, clipping)
    for channel in channels:
        np.clip(channel, 0, 1, out=channel)
        if fade:
            channel += (1 - channel) * (brightness / 100)
    return channels


def _encode(channels):
    output = np.empty((*channels[0].shape, 3), dtype=np.uint8)
    for index, channel in enumerate(channels):
        output[..., index] = np.rint(channel * 255)
    return output


def adjust(rgb, hue, saturation, brightness, *, enhance=False, clipping=None):
    if not (hue or saturation or brightness):
        return rgb
    return _encode(_adjust_channels(rgb, hue, saturation, brightness, enhance=enhance, clipping=clipping))


def process_rgb(data, settings, *, clipping=None, merge_clipping=None):
    """预览、原尺寸检查、导出共用同一个参数快照，只在输出时量化一次。"""
    values = settings["values"]
    enhance = settings.get("enhance", False)
    mode, space = settings["mode"], settings["space"]
    if mode != 1 and (all(settings["checks"]) or (mode == 2 and not settings.get("grid_output"))):
        return adjust(data, *values, enhance=enhance, clipping=clipping)
    if any(values):
        channels = _adjust_channels(data, *values, enhance=enhance, clipping=clipping)
        parts = _split(channels, space)
    else:
        parts = split(data, space)
    if mode == 1:
        gray = pixels(parts[settings["channel"]])
        return np.repeat(gray[:, :, None], 3, axis=2)
    for index, checked in enumerate(settings["checks"]):
        if not checked:
            parts[index].fill(0.5 if space == "YCrCb" and index else 0)
    return merge(parts, space, clipping=merge_clipping)
