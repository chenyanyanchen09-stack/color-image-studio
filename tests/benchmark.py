"""验证色彩精度、预览和封面耗时。使用临时项目库。"""
from io import BytesIO
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
import sys

import numpy as np
from PIL import Image
from PyQt5 import QtCore, QtWidgets

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from colors import SPACES, merge, split
from image_pipeline import PREVIEW_SIZE, decode_image, prepare_image, process_image, thumbnail
from project_browser import cover
from project_store import ProjectStore

from fixtures import generate
SETTINGS = dict(version=1, space="RGB", mode=0, values=[25, 15, 8], checks=[True] * 3,
                channel=0, ratio=None)


def measure(label, operation):
    times = []
    for _ in range(6):
        start = perf_counter()
        operation()
        times.append((perf_counter() - start) * 1000)
    print(f"{label}  五次中位数 {median(times[1:]):.1f} ms")


def verify_colors():
    for start in range(0, 256**3, 2**18):
        values = np.arange(start, start + 2**18, dtype="<u4")
        rgb = values.view("uint8").reshape(512, 512, 4)[:, :, :3]
        for space in SPACES:
            np.testing.assert_array_equal(merge(split(rgb, space), space), rgb)
    print("四种颜色空间  16 777 216 种颜色往返误差为零")


def verify_previews(source):
    for path in sorted(source.iterdir()):
        with Image.open(path) as image:
            rgb, alpha, _ = prepare_image(decode_image(image))
        with BytesIO() as buffer:
            process_image(rgb, alpha, SETTINGS).save(buffer, format="PNG")
            with Image.open(buffer) as image:
                expected = thumbnail(image)
        actual = process_image(rgb, alpha, SETTINGS, bounds=PREVIEW_SIZE)
        np.testing.assert_array_equal(actual, expected)
        print(path.name, "预览与 PNG 缩图一致")


def measure_covers(rgb):
    with TemporaryDirectory() as directory:
        store = ProjectStore(directory)
        folder = store.create_folder("样图")
        patch = rgb[:300, :400]
        for index in range(100):
            store.save(folder / f"{index}.cproj", patch, patch, SETTINGS)
        items = store.projects(folder, lazy=True)
        size = QtCore.QSize(240, 180)

        def draw():
            for item in items:
                cover([item], size, False, [store.thumbnail(item)])

        def cold():
            store._invalidate(folder)
            draw()

        measure("100 张封面  首次加载", cold)
        measure("100 张封面  复用缓存", draw)


if __name__ == "__main__":
    app = QtWidgets.QApplication([])
    with TemporaryDirectory() as directory:
        source = Path(directory)
        generate(source)
        with Image.open(source / "彩色渐变.jpg") as image:
            rgb = np.asarray(image.convert("RGB"))
        measure("完整预览", lambda: process_image(rgb, None, SETTINGS, bounds=PREVIEW_SIZE))
        measure_covers(rgb)
        verify_previews(source)
    verify_colors()
