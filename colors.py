"""颜色空间转换。RGB 输入为 0~255，其余分量归一化到 0~1。"""
import numpy as np

SPACES = {
    "RGB": ["红 R", "绿 G", "蓝 B"],
    "CMYK": ["青 C", "品红 M", "黄 Y", "黑 K"],
    "HSI": ["色调 H", "饱和度 S", "强度 I"],
    "YCrCb": ["亮度 Y", "红色差 Cr", "蓝色差 Cb"],
}


def split(rgb, space):
    r, g, b = rgb.astype(np.float32).transpose(2, 0, 1) / 255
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
    hue = np.arctan2(np.sqrt(3)*(g-b), (r-g)+(r-b)) / (2*np.pi)
    return [hue % 1, saturation, intensity]


def pixels(values):
    return np.rint(np.clip(values, 0, 1)*255).astype(np.uint8)


def merge(parts, space):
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
        # 每个 120 度扇区内，最小分量固定，第三个分量由强度求出。
        sector = np.floor(h*3).astype(np.int8) % 3
        angle = (h*3 % 1) * (2*np.pi/3)
        low = i*(1-s)
        high = i*(1+s*np.cos(angle)/np.cos(np.pi/3-angle))
        middle = 3*i - low - high
        values = [high, middle, low]
        channels = [np.choose((n-sector) % 3, values) for n in range(3)]
    return pixels(np.stack(channels, axis=-1))


def adjust(rgb, hue, saturation, brightness, *, enhance=False, clipping=None):
    if not (hue or saturation or brightness):
        return rgb
    h, s, i = split(rgb, "HSI")
    if enhance and brightness > 0:
        base = merge([(h+hue/360) % 1, np.clip(s*(1+saturation/100), 0, 1), i], "HSI") if hue or saturation else rgb
        return np.rint(base.astype(np.float32) + (255 - base.astype(np.float32)) * (brightness / 100)).astype(np.uint8)
    hue = (h+hue/360) % 1
    saturation = np.clip(s*(1+saturation/100), 0, 1)
    intensity = i + brightness/100
    if clipping is not None:
        angle = (hue*3 % 1) * (2*np.pi/3)
        maximum = intensity * (1+saturation*np.cos(angle)/np.cos(np.pi/3-angle))
        clipping.append(int(np.count_nonzero((maximum > 1.000001) | (intensity < 0))))
    return merge([hue, saturation, np.clip(intensity, 0, 1)], "HSI")


def process_rgb(data, settings, *, clipping=None):
    """预览、原尺寸检查、导出共用同一个参数快照。"""
    rgb = adjust(data, *settings["values"], enhance=settings.get("enhance", False), clipping=clipping)
    space = settings["space"]
    if settings["mode"] == 2 and not settings.get("grid_output", False):
        return rgb
    parts = split(rgb, space)
    if settings["mode"] == 1:
        gray = pixels(parts[settings["channel"]])
        return np.repeat(gray[:, :, None], 3, axis=2)
    for index, checked in enumerate(settings["checks"]):
        if not checked:
            parts[index].fill(0.5 if space == "YCrCb" and index else 0)
    return merge(parts, space)
