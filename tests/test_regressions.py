"""异常输入、项目修复和原生窗口布局回归测试。"""
import os
import sys
import tempfile
import unittest
from time import monotonic
from threading import Event
from pathlib import Path
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
from PIL import Image

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PyQt5 import QtCore as core, QtGui as gui, QtWidgets as qt
from PyQt5.QtTest import QTest

from colors import adjust, merge, process_rgb, split
from main import Studio, StudioWindow
from image_pipeline import export_image, file_revision, process_image, thumbnail
from project_browser import ProjectGallery, ProjectTile
from project_store import ProjectStore


class ImportTests(unittest.TestCase):
    def test_gray_ranges(self):
        cases = [
            ("uint16", [0, 32768, 65535], [0, 128, 255]),
            (">u2", [0, 32768, 65535], [0, 128, 255]),
            ("int32", [0, 32768, 65535], [0, 128, 255]),
            ("int32", [-1000, 0, 1000], [0, 128, 255]),
            ("int32", [12, 45, 230], [12, 45, 230]),
            ("int32", [4096, 4096], [255, 255]),
            ("float32", [0, 0.5, 1], [0, 128, 255]),
            ("float32", [0, 100, 255], [0, 100, 255]),
            ("float32", [-1, 0, 1], [0, 128, 255]),
            ("float32", [np.nan, 0.5, np.inf, -np.inf], [0, 128, 255, 0]),
        ]
        for dtype, values, expected in cases:
            with self.subTest(dtype=dtype, values=values):
                image = Image.fromarray(np.array([values], dtype=dtype))
                rgb = np.asarray(Studio.decode_image(image))
                np.testing.assert_array_equal(rgb[0], np.repeat(np.array(expected)[:, None], 3, axis=1))

    def test_no_finite_pixels(self):
        image = Image.fromarray(np.array([[np.nan, np.inf]], dtype=np.float32))
        with self.assertRaises(ValueError):
            Studio.decode_image(image)


class ColorTests(unittest.TestCase):
    def test_hsi_roundtrip_sectors_and_grays(self):
        colors = np.random.default_rng(42).integers(0, 256, (200, 256, 3), dtype=np.uint8)
        colors[0] = np.arange(256)[:, None]
        colors[1, :6] = [[255, 0, 0], [255, 255, 0], [0, 255, 0],
                         [0, 255, 255], [0, 0, 255], [255, 0, 255]]
        np.testing.assert_array_equal(merge(split(colors, "HSI"), "HSI"), colors)
        np.testing.assert_array_equal(adjust(colors, 120, 0, 0), colors[..., [2, 0, 1]])

    def test_clipping_counts_each_pixel_once(self):
        rgb = np.array([[[255, 255, 0], [255, 0, 255], [255, 0, 0],
                         [100, 100, 100], [255, 255, 255], [0, 0, 0]]], dtype=np.uint8)
        for params, enhanced, expected in [((0, 0, 10), False, 4), ((0, 0, -10), False, 1),
                                            ((0, 0, 10), True, 0), ((-60, 0, 10), True, 2)]:
            counts = []
            actual = adjust(rgb, *params, enhance=enhanced, clipping=counts)
            np.testing.assert_array_equal(actual, adjust(rgb, *params, enhance=enhanced))
            self.assertEqual(counts, [expected])
        # 100° 位于第一个扇区靠近绿色一侧，原先只检查红通道会漏报。
        counts = []
        merge([np.array([[v]]) for v in (100/360, 1, .65)], "HSI", clipping=counts)
        self.assertEqual(counts, [1])

    def test_merge_clipping_is_separate_from_adjustment(self):
        rgb = np.array([[[255, 0, 0], [0, 255, 0], [0, 0, 255], [120, 120, 120]]], dtype=np.uint8)
        settings = dict(space="YCrCb", mode=0, values=[0, 0, 0], checks=[False, True, True])
        adjusted, merged = [], []
        output = process_rgb(rgb, settings, clipping=adjusted, merge_clipping=merged)
        self.assertEqual(sum(merged), 3)
        self.assertEqual(sum(adjusted), 0)
        np.testing.assert_array_equal(output, process_rgb(rgb, settings))
        settings.update(space="HSI", values=[0, 0, 10])
        adjusted, merged = [], []
        process_rgb(rgb, settings, clipping=adjusted, merge_clipping=merged)
        self.assertEqual((sum(adjusted), sum(merged)), (3, 0))

    def test_brightening_rounds_only_once(self):
        rgb = np.array([[[32, 219, 94]]], dtype=np.uint8)
        # 先量化调色结果再提亮会把红通道错误地舍入为 39。
        actual = adjust(rgb, 25, 15, 8, enhance=True)
        self.assertEqual(actual.tolist(), [[[38, 192, 148]]])
        settings = dict(space="RGB", mode=1, channel=0, values=[25, 15, 8], enhance=True)
        self.assertEqual(process_rgb(rgb, settings).tolist(), [[[38, 38, 38]]])

    def test_banded_preview_matches_export_without_double_counting(self):
        rng = np.random.default_rng(81)
        settings = dict(space="RGB", mode=0, checks=[True] * 3, values=[25, 15, 8])
        for h, w in ((673, 711), (149, 1901), (1, 1901)):
            rgb = rng.integers(0, 256, (h, w, 3), dtype=np.uint8)
            for alpha in (None, rng.integers(0, 256, (h, w), dtype=np.uint8)):
                counts, expected = [], []
                export = process_image(rgb, alpha, settings, clipping=expected)
                export.thumbnail((223, 213))
                preview = process_image(rgb, alpha, settings, clipping=counts,
                                        bounds=(223, 213), budget=22_000)
                self.assertEqual(sum(counts), sum(expected))
                self.assertEqual(preview.size, export.size)
                mode = "RGBa" if alpha is not None else "RGB"
                delta = np.asarray(preview.convert(mode), dtype=np.int16) - np.asarray(export.convert(mode))
                self.assertLessEqual(np.abs(delta).max(), 2)
                self.assertLess(np.abs(delta).mean(), .005)


class RepairTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ProjectStore(tmp.name)
        folder = self.store.create_folder("图像")
        self.path = folder / "含透明通道.cproj"
        self.rgb = np.arange(216, dtype=np.uint8).reshape(6, 12, 3)
        self.alpha = self.rgb[:, :, 0]
        self.settings = dict(version=1, space="RGB", mode=0, values=[0, 0, 0],
                             checks=[True, True, True], channel=0, ratio="1:1")
        self.store.save(self.path, self.rgb, self.rgb, self.settings, alpha=self.alpha)
        with ZipFile(self.path) as archive:
            files = {name: archive.read(name) for name in ("original.png", "settings.json")}
        with ZipFile(self.path, "w") as archive:
            for name, data in files.items():
                archive.writestr(name, data)
            archive.writestr("preview.jpg", b"bad jpeg")

    def test_repeated_repair_keeps_each_backup(self):
        broken = self.path.read_bytes()
        self.assertEqual(self.store.projects(self.path.parent, lazy=True)[0].preview, b"")
        first = self.store.rebuild_preview(self.path)
        repaired = self.path.read_bytes()
        second = self.store.rebuild_preview(self.path)
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), broken)
        self.assertEqual(second.read_bytes(), repaired)
        self.assertEqual(self.store.projects(self.path.parent)[0].preview_size, (6, 6))
        image, settings = self.store.load(self.path)
        self.assertEqual(settings, self.settings)
        np.testing.assert_array_equal(np.asarray(image), np.dstack((self.rgb, self.alpha)))

    def test_failed_backup_and_failed_replace(self):
        original = self.path.read_bytes()
        for operation in ("shutil.copyfileobj", "os.replace"):
            with self.subTest(operation=operation), patch("project_store." + operation, side_effect=OSError):
                with self.assertRaises(OSError):
                    self.store.rebuild_preview(self.path)
                self.assertEqual(self.path.read_bytes(), original)
                self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_external_edit_during_repair(self):
        save = self.store.save

        def concurrent_save(*args, **kwargs):
            self.path.write_bytes(b"external change")
            save(*args, **kwargs)

        with patch.object(self.store, "save", concurrent_save), self.assertRaises(ValueError):
            self.store.rebuild_preview(self.path)
        self.assertEqual(self.path.read_bytes(), b"external change")

    def test_cache_limits_and_moved_folders(self):
        store = self.store
        store.CACHE_ENTRIES = 2
        store.rebuild_preview(self.path)
        child = self.path.parent / "子文件夹"
        child.mkdir()
        for i in range(3):
            store.copy_version(self.path, child / f"图{i}.cproj")
        items = store.projects(child, lazy=True)
        self.assertEqual(len(store.cache), 2)
        for item in items:
            self.assertTrue(store.thumbnail(item))
            self.assertLessEqual(len(store.cache), 2)
        store.thumbnail(items[1])
        store.thumbnail(items[0])
        self.assertNotIn(items[2].path, store.cache)
        store.CACHE_BYTES = 1
        store.projects(child)
        self.assertEqual(store._cache_bytes, 0)
        store.CACHE_BYTES = 1024 * 1024
        store.projects(child)
        self.assertGreater(store._cache_bytes, 0)
        moved = store.relocate(self.path.parent, store.root, "改名")
        self.assertFalse(store.cache)
        self.assertEqual(store._cache_bytes, 0)
        self.assertTrue(store.projects(moved / child.name)[0].preview)
        store.archive_folder(moved)
        self.assertFalse(store.cache)

    def test_saved_project_invalidates_cached_cover(self):
        self.store.projects(self.path.parent)
        self.assertIn(self.path, self.store.cache)
        self.store.save(self.path, self.rgb, self.rgb, self.settings, replace=True)
        self.assertNotIn(self.path, self.store.cache)
        self.assertTrue(self.store.projects(self.path.parent)[0].preview)

    def test_import_zip_metadata_and_traversal(self):
        archive = self.store.root / "导入.zip"
        with ZipFile(archive, "w") as z:
            z.write(self.path, "恢复/子目录/图.cproj")
            z.writestr("恢复/子目录/.pinned", b"")
            z.writestr("恢复/Thumbs.db", b"ignored")
            z.writestr("恢复/.DS_Store", b"ignored")
        folder = self.store.import_zip(archive)
        self.assertTrue(self.store.pinned(folder / "子目录"))
        self.assertFalse((folder / "Thumbs.db").exists())
        self.assertFalse((folder / ".DS_Store").exists())
        self.assertEqual(self.store.load_settings(folder / "子目录/图.cproj"), self.settings)
        self.store.download(folder, archive)
        with ZipFile(archive) as z:
            self.assertIn("恢复/子目录/.pinned", z.namelist())
        for name in ("异常/../图.cproj", "异常/其它.exe", "异常/.pinned"):
            with ZipFile(archive, "w") as z:
                z.writestr(name, b"data")
            with self.assertRaises(ValueError):
                self.store.import_zip(archive)
            self.assertFalse((self.store.root / "异常").exists())

    def test_actual_import_limit_rolls_back(self):
        archive = self.store.root / "导入.zip"
        with ZipFile(archive, "w") as z:
            z.writestr("恢复/图.cproj", b"short")
        self.store.ZIP_LIMIT = 10
        before = set(self.store.root.iterdir())
        with patch.object(ZipFile, "open", return_value=BytesIO(b"a" * 11)):
            with self.assertRaisesRegex(ValueError, "实际解压量"):
                self.store.import_zip(archive)
        self.assertEqual(before, set(self.store.root.iterdir()))

    def test_cover_pixels_cached_and_invalidated(self):
        self.store.rebuild_preview(self.path)
        item = self.store.projects(self.path.parent, lazy=True)[0]
        pixels = self.store.thumbnail(item)
        self.assertEqual(len(pixels), 6 * 6 * 3)
        self.assertEqual(self.store._cache_bytes, len(pixels))
        with patch("project_store.Image.open", side_effect=AssertionError("重复解码")):
            self.assertIs(self.store.thumbnail(item), pixels)
        self.store.rebuild_preview(self.path)
        self.assertEqual(self.store.thumbnail(item), b"")
        self.assertFalse(self.store.cache)

    def test_corrupt_project(self):
        self.path.write_bytes(b"broken")
        with self.assertRaises(ValueError):
            self.store.rebuild_preview(self.path)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt.QApplication.instance() or qt.QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.view = StudioWindow(tmp.name)
        self.studio = self.view.studio
        self.browser = self.studio.browser
        self.view.resize(1270, 760)
        self.view.show()
        self.view.fit_window()
        self.app.processEvents()

    def tearDown(self):
        self.view.hide()
        watcher = self.studio.folder_menu.watcher
        if watcher.directories():
            watcher.removePaths(watcher.directories())
        self.view.deleteLater()
        self.app.sendPostedEvents(None, core.QEvent.DeferredDelete)

    def wait_preview(self):
        deadline = monotonic() + 10
        studio = self.studio
        while studio.timer.isActive() or studio.settle_timer.isActive() or studio.preview_queue.active:
            self.assertLess(monotonic(), deadline, "预览超时")
            QTest.qWait(5)
        self.assertNotEqual(studio.caption.text(), "预览失败")

    def test_autosave_after_reopen(self):
        studio = self.studio
        folder = studio.store.create_folder("项目")
        path = folder / "图.cproj"
        studio.load_rgb(Image.new("RGBA", (50, 40), (30, 90, 150, 128)), "图")
        self.assertTrue(studio.write_project(path, False))
        with ZipFile(path) as archive:
            original_bytes = archive.read("original.png")
        studio.browse(folder)
        self.browser.open_project(path)
        self.assertTrue(studio.autosave.isVisible())
        studio.sliders[0].setValue(25)
        studio.sliders[1].setValue(15)
        studio.sliders[2].setValue(8)
        studio.browse(folder)
        self.assertTrue(self.browser.isVisible())
        self.assertEqual(studio.store.load_settings(path)["values"], [25, 15, 8])
        with ZipFile(path) as archive:
            self.assertEqual(archive.read("original.png"), original_bytes)
        self.browser.open_project(path)
        self.assertEqual(studio.settings()["values"], [25, 15, 8])
        self.assertEqual(studio.alpha[0, 0], 128)
        studio.autosave.setChecked(False)
        studio.sliders[0].setValue(42)
        with patch("main.Sheet.exec_", return_value=0):
            studio.browse(folder)
        self.assertTrue(studio.editor.isVisible())
        self.assertEqual(studio.settings()["values"][0], 42)
        with patch("main.Sheet.exec_", return_value=2):
            studio.browse(folder)
        self.assertEqual(studio.settings()["values"][0], 25)
        self.assertEqual(studio.store.load_settings(path)["values"][0], 25)

    def test_failed_autosave_stays_in_editor(self):
        studio = self.studio
        folder = studio.store.create_folder("项目")
        path = folder / "图.cproj"
        studio.load_rgb(Image.new("RGB", (20, 25), "green"), "图")
        self.assertTrue(studio.write_project(path, False))
        studio.sliders[0].setValue(44)
        with patch("project_store.os.replace", side_effect=OSError("写入失败")), patch("main.notice") as notice:
            studio.browse(folder)
        notice.assert_called_once()
        self.assertTrue(studio.editor.isVisible())
        self.assertEqual(studio.settings()["values"][0], 44)
        self.assertEqual(studio.store.load_settings(path)["values"][0], 0)
        self.assertTrue(studio.project_button.text().endswith("*"))

    def test_archived_project_excludes_autosave(self):
        studio = self.studio
        folder = studio.store.create_folder("项目")
        studio.load_rgb(Image.new("RGB", (20, 25), "green"), "图")
        self.assertTrue(studio.write_project(folder / "图.cproj", False))
        studio.clear_image()
        archived = studio.store.archive_folder(folder)
        self.assertTrue(studio.open_project(archived / "图.cproj"))
        self.assertTrue(studio.autosave.isHidden())
        self.assertIsNone(studio.page.folder)
        studio.sliders[0].setValue(25)
        with patch("main.Sheet.exec_", return_value=0):
            studio.browse()
        self.assertTrue(studio.editor.isVisible())

    def test_alpha_preview_and_crop(self):
        studio = self.studio
        image = Image.new("RGBA", (120, 80), (255, 0, 0, 0))
        image.paste((0, 255, 0, 128), (60, 0, 120, 80))
        studio.load_rgb(image, "透明")
        studio.set_ratio("1:1")
        studio.refresh()
        self.wait_preview()
        for preview in (studio.before, studio.after):
            self.assertEqual(preview.source.toImage().pixelColor(0, 0).alpha(), 0)
            self.assertEqual(preview.source.toImage().pixelColor(79, 0).alpha(), 128)
            rect = preview.image_rect()
            rendered = preview.grab().toImage()
            first = rendered.pixelColor(rect.x() + 4, rect.y() + 4)
            second = rendered.pixelColor(rect.x() + 12, rect.y() + 4)
            self.assertNotEqual(first, second)
            self.assertEqual(first.alpha(), 255)
        studio.hist_button.click()
        self.wait_preview()
        self.assertEqual(studio.histogram.series[0][1].sum(), 3200)
        studio.mode.button(2).click()
        self.wait_preview()
        for _, preview in studio.tiles:
            self.assertEqual(preview.source.toImage().pixelColor(0, 0).alpha(), 0)
        studio.pixel_button.click()
        self.wait_preview()
        self.assertEqual(studio.before.source.toImage().pixelColor(0, 0).alpha(), 0)

    def test_export_transparency_and_cancel(self):
        from main import FileTask
        studio = self.studio
        studio.load_rgb(Image.new("RGBA", (10, 8), (255, 0, 0, 0)), "透明")
        for fmt in ("PNG", "BMP"):
            path = studio.store.root / ("输出." + fmt.lower())
            task = FileTask(None)
            export_image(task, path, fmt, studio.original, studio.alpha, studio.settings(), None)
            with Image.open(path) as image:
                self.assertEqual(image.getpixel((0, 0)), (255, 0, 0, 0) if fmt == "PNG" else (255, 255, 255))
            task = FileTask(None)
            task.cancel()
            before = path.read_bytes()
            export_image(task, path, fmt, studio.original, studio.alpha, studio.settings(), file_revision(path))
            self.assertEqual(before, path.read_bytes())
            self.assertFalse(task.committed)

    def test_latest_preview_wins_after_switch(self):
        from preview_jobs import preview_images
        studio = self.studio
        started, release = Event(), Event()

        def slow_preview(*args):
            if not started.is_set():
                started.set()
                release.wait(3)
            return preview_images(*args)

        with patch("preview_jobs.preview_images", side_effect=slow_preview):
            studio.load_rgb(Image.new("RGB", (600, 400), "red"), "旧图")
            self.assertTrue(started.wait(2))
            try:
                studio.load_rgb(Image.new("RGB", (90, 60), "blue"), "新图")
                studio.sliders[0].setValue(120)
                studio.refresh()
            finally:
                release.set()
            self.wait_preview()
            self.assertEqual(studio.after.source.size(), core.QSize(90, 60))
            self.assertEqual(studio.after.source.toImage().pixelColor(0, 0).getRgb()[:3], (255, 0, 0))

    def test_settled_preview_matches_export_and_histogram_reuses_result(self):
        studio = self.studio
        image = Image.new("RGB", (1600, 900), "red")
        image.paste("blue", (0, 0, 800, 900))
        studio.load_rgb(image, "对比")
        for value in range(0, 90, 5):
            studio.sliders[0].setValue(value)
        self.wait_preview()
        expected = thumbnail(process_image(studio.frame, None, studio.settings()))
        data = studio.after.source.toImage().convertToFormat(gui.QImage.Format_RGB888)
        self.assertEqual(data, gui.QImage(expected.tobytes(), expected.shape[1], expected.shape[0],
                                          expected.shape[1] * 3, gui.QImage.Format_RGB888))
        with patch("image_pipeline.process_image", side_effect=AssertionError("重复调色")):
            studio.hist_button.click()
            self.wait_preview()
        self.assertEqual(studio.histogram.series[0][1].sum(), expected.shape[0] * expected.shape[1])

    def test_large_project_gallery_only_creates_visible_cards(self):
        from shutil import copyfile
        studio = self.studio
        folder = studio.store.create_folder("多图")
        path = folder / "图.cproj"
        studio.load_rgb(Image.new("RGB", (80, 60), "blue"), "图")
        studio.write_project(path, False)
        for index in range(100):
            copyfile(path, folder / f"图{index}.cproj")
        studio.browse(folder)
        self.app.processEvents()
        gallery = self.browser.scroll.widget().findChild(ProjectGallery)
        self.assertEqual(len(gallery.projects), 101)
        self.assertLess(len(gallery.cards), 50)
        bar = self.browser.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        self.app.processEvents()
        self.assertIn(100, gallery.cards)
        self.browser.search.setText("图99")
        QTest.qWait(200)
        gallery = self.browser.scroll.widget().findChild(ProjectGallery)
        self.assertEqual(len(gallery.projects), 1)
        self.assertEqual(gallery.projects[0].path.stem, "图99")

    def test_load_file_failure_preserves_edits(self):
        studio = self.studio
        studio.load_rgb(Image.new("RGB", (9, 5), "green"), "原图")
        studio.sliders[0].setValue(35)
        original, settings = studio.original, studio.settings()
        path = studio.store.root / "异常.tiff"
        for data in (None, np.full((3, 2), np.nan, dtype=np.float32)):
            if data is None:
                path.write_bytes(b"not an image")
            else:
                Image.fromarray(data).save(path)
            with patch("main.ask", return_value=True), patch("main.Sheet.exec_", return_value=2), \
                    patch("main.notice") as notice:
                self.assertFalse(studio.load_file(path))
                notice.assert_called_once()
                self.assertIs(studio.original, original)
                self.assertEqual(studio.settings(), settings)

    def test_cancel_switch_skips_decoding(self):
        studio = self.studio
        studio.load_rgb(Image.new("RGB", (5, 6), "blue"), "原图")
        studio.sliders[0].setValue(35)
        path = studio.store.root / "新图.png"
        Image.new("RGB", (300, 300), "red").save(path)
        with patch("main.Sheet.exec_", return_value=0), patch.object(studio, "decode_image") as decode:
            self.assertFalse(studio.load_file(path))
            decode.assert_not_called()
        self.assertEqual(studio.settings()["values"][0], 35)
        with patch("main.Sheet.exec_", return_value=2), patch("main.run_task", return_value=False):
            self.assertFalse(studio.load_file(path))
        self.assertEqual(studio.image_name, "原图")
        self.assertEqual(studio.settings()["values"][0], 35)
        self.assertTrue(studio.undo_steps)

    def test_autosave_before_decode(self):
        studio = self.studio
        folder = studio.store.create_folder("项目")
        project = folder / "图.cproj"
        studio.load_rgb(Image.new("RGB", (20, 25), "green"), "图")
        studio.write_project(project, False)
        studio.sliders[0].setValue(80)
        path = folder / "新图.png"
        Image.new("RGB", (80, 60), "blue").save(path)
        def decode(image):
            self.assertEqual(studio.store.load_settings(project)["values"][0], 80)
            return Studio.decode_image(image)
        with patch.object(studio, "decode_image", side_effect=decode):
            self.assertTrue(studio.load_file(path))
        self.assertEqual(studio.image_name, "新图")

    def test_switch_confirmation_before_conversion_and_save(self):
        studio = self.studio
        studio.load_rgb(Image.new("RGB", (5, 6), "blue"), "原图")
        studio.sliders[0].setValue(35)
        path = studio.store.root / "新图.tiff"
        Image.fromarray(np.full((4, 5), 123, dtype=np.uint16)).save(path)
        with patch("main.Sheet.exec_", return_value=0), patch("main.ask") as ask:
            self.assertFalse(studio.load_file(path))
            ask.assert_not_called()
        with patch("main.Sheet.exec_", return_value=1), patch("main.ask", return_value=False) as ask, \
                patch.object(studio, "save_project") as save:
            self.assertFalse(studio.load_file(path))
            ask.assert_called_once()
            save.assert_not_called()
        self.assertEqual(studio.settings()["values"][0], 35)

    def test_file_task_blocks_reentry_and_close(self):
        from main import run_task
        release = Event()
        results = []
        def attempt():
            try:
                results.append(run_task(self.studio, "重复任务", lambda task: results.append("重复执行")))
                QTest.keyClick(self.view, core.Qt.Key_Equal, core.Qt.ControlModifier)
                results.append(self.view.close())
            finally:
                release.set()
        core.QTimer.singleShot(10, attempt)
        self.assertTrue(run_task(self.studio, "读取", lambda task: release.wait(2)))
        self.assertEqual(results, [False, False])
        self.assertTrue(self.view.isVisible())
        self.assertEqual(self.studio.page_zoom.slider.value(), 100)
        self.assertIsNone(self.app.file_task)
        with self.assertRaises(OSError):
            run_task(self.studio, "失败", lambda task: Path("不存在的文件").read_bytes())
        self.assertIsNone(self.app.file_task)

    def test_background_cover_reuse_and_repair(self):
        from project_browser import ProjectCover
        from threading import get_ident
        studio = self.studio
        folder = studio.store.create_folder("封面")
        path = folder / "图.cproj"
        studio.load_rgb(Image.new("RGB", (80, 60), "red"), "图")
        studio.write_project(path, False)
        original = studio.store.thumbnail
        threads = []
        def read(item):
            threads.append(get_ident())
            return original(item)
        def wait_cover():
            deadline = monotonic() + 5
            while self.browser.covers.active or self.browser.covers.pending:
                self.assertLess(monotonic(), deadline)
                QTest.qWait(5)
        with patch.object(studio.store, "thumbnail", side_effect=read):
            studio.browse(folder)
            QTest.qWait(20)
            wait_cover()
            self.assertTrue(threads)
            self.assertNotIn(get_ident(), threads)
            cover = self.browser.scroll.widget().findChild(ProjectCover)
            self.assertEqual(cover.pixmap().toImage().pixelColor(20, 20).red(), 254)
        with ZipFile(path) as z:
            data = {name: z.read(name) for name in z.namelist()}
        with ZipFile(path, "w") as z:
            for name, raw in data.items():
                z.writestr(name, raw[:len(raw) - 10] if name == "preview.jpg" else raw)
        self.browser.reload_page()
        QTest.qWait(20)
        wait_cover()
        tile = self.browser.scroll.widget().findChild(ProjectTile)
        self.assertTrue(any(a.isVisible() and "重建" in a.text() for a in tile.menu.actions()))

    def test_clipping_labels_survive_cached_histogram(self):
        studio = self.studio
        studio.load_rgb(Image.new("RGB", (50, 40), "red"), "红色")
        studio.space.button(3).click()
        studio.checks[0].click()
        studio.sliders[2].setValue(10)
        self.wait_preview()
        self.assertEqual(studio.preview_queue.cache.clipped, (2000, 2000))
        for _ in range(2):
            studio.hist_button.click()
            self.wait_preview()
            self.assertIn("HSI 调色裁剪 2,000", studio.hint.text())
            self.assertIn("通道合并裁剪 2,000", studio.hint.text())
        studio.mode.button(1).click()
        self.wait_preview()
        self.assertNotIn("通道合并裁剪", studio.hint.text())

    def test_fast_release_displays_quick_then_full(self):
        studio = self.studio
        studio.load_rgb(Image.new("RGB", (1500, 900), "blue"), "图")
        self.wait_preview()
        slider = studio.sliders[0]
        shown = []
        show = studio.show_preview
        def capture(*args):
            show(*args)
            shown.append(studio.after.source.width())
        with patch.object(studio, "show_preview", side_effect=capture):
            slider.setSliderDown(True)
            slider.setValue(120)
            slider.setSliderDown(False)
            self.wait_preview()
        self.assertEqual(shown, [360, 1200])
        self.assertNotIn("快速预览", studio.caption.text())

    def test_cache_hit_needs_no_worker(self):
        studio = self.studio
        studio.load_rgb(Image.new("RGB", (80, 60), "green"), "图")
        studio.mode.button(2).click()
        self.wait_preview()
        studio.hist_button.click()
        self.wait_preview()
        studio.histogram.source.button(1).click()
        self.wait_preview()
        with patch.object(studio.preview_queue.pool, "start", side_effect=AssertionError("重复入队")):
            studio.refresh()
            studio.histogram.source.button(0).click()
            studio.hist_button.click()
            studio.refresh()
        self.assertIsNone(studio.preview_queue.active)
        self.assertEqual(studio.tiles[-1][0].text(), "调色结果")

    def test_worker_completion_after_window_deleted(self):
        started, release = Event(), Event()
        def delayed(*args):
            started.set()
            release.wait(3)
        view = StudioWindow(str(self.studio.store.root))
        view.show()
        pool = view.studio.preview_queue.pool
        with patch("preview_jobs.preview_images", side_effect=delayed):
            try:
                view.studio.load_rgb(Image.new("RGBA", (40, 40)), "关闭测试")
                self.assertTrue(started.wait(2))
                self.assertTrue(view.close())
                view.deleteLater()
                self.app.sendPostedEvents(None, core.QEvent.DeferredDelete)
            finally:
                release.set()
                self.assertTrue(pool.waitForDone(3000))
        self.app.processEvents()

    def test_zoom_shortcuts_across_pages(self):
        studio = self.studio
        self.view.activateWindow()
        QTest.qWait(30)
        base = studio.sliders[0].height()
        base_font = studio.info.font().pixelSize()
        for requested in (60, 100, 150, 180, 200, 50, 180):
            value = min(180, max(60, requested))
            studio.page_zoom.slider.setValue(requested)
            self.assertEqual(studio.sliders[0].height(), round(base * value / 100))
            self.assertEqual(studio.info.font().pixelSize(), round(base_font * value / 100))
            self.assertEqual(self.browser.page_zoom.slider.value(), value)
            self.assertAlmostEqual(studio.scale, value / 100)
        for key, expected in [(core.Qt.Key_0, 100), (core.Qt.Key_Equal, 110), (core.Qt.Key_Minus, 100),
                              (core.Qt.Key_Plus, 110), (core.Qt.Key_0, 100)]:
            QTest.keyClick(self.view, key, core.Qt.ControlModifier)
            self.assertEqual(studio.page_zoom.slider.value(), expected)

    def test_zoom_keeps_native_controls_and_floating_panel_usable(self):
        studio = self.studio
        self.view.resize(640, 380)
        studio.load_rgb(Image.new("RGB", (900, 600), "blue"), "图")
        studio.sliders[0].setValue(45)
        self.view.fit_window()
        self.assertEqual(self.view.scroll.horizontalScrollBar().maximum(), 0)
        self.assertEqual(self.view.scroll.verticalScrollBar().maximum(), 0)
        for percent in (60, 180, 100):
            studio.page_zoom.slider.setValue(percent)
            self.app.processEvents()
            self.assertGreaterEqual(studio.grip.width(), studio.grip.sizeHint().width())
            self.assertEqual(self.view.title_bar.width(), self.view.width())
            self.assertEqual(self.view.scroll.viewport().mapTo(self.view, core.QPoint()).y(),
                             self.view.title_bar.height())
            studio.detach_panel()
            self.app.processEvents()
            self.assertTrue(studio.toolbox.isVisible())
            self.assertTrue(self.view.screen().availableGeometry().contains(studio.toolbox.frameGeometry()))
            self.assertEqual(studio.sliders[0].value(), 45)
            studio.toolbox.close()
            self.app.processEvents()
            self.assertIs(studio.panel.parentWidget(), studio.editor)
            self.assertEqual(studio.page_zoom.slider.value(), percent)
        self.wait_preview()

    def test_locate_corrupt_project(self):
        folder = self.studio.store.create_folder("含 空格")
        (folder / "坏文件.cproj").write_bytes(b"bad archive")
        self.studio.browse(folder)
        tile = self.browser.scroll.widget().findChild(ProjectTile)
        action = next(a for a in tile.menu.actions() if a.text() == "打开所在目录")
        self.assertTrue(action.isVisible())
        with patch.object(gui.QDesktopServices, "openUrl", return_value=True) as open_url:
            action.trigger()
            open_url.assert_called_once_with(core.QUrl.fromLocalFile(str(folder)))

    def test_resize_coalesces_and_keeps_rename(self):
        folder = self.studio.store.create_folder("待改名")
        self.studio.browse()
        with patch.object(self.browser, "render", wraps=self.browser.render) as render:
            for width in range(1000, 1220, 20):
                self.view.resize(width, 710)
                self.app.processEvents()
            self.assertEqual(render.call_count, 0)
            QTest.qWait(200)
            self.assertEqual(render.call_count, 1)
            self.browser.begin_rename(folder)
            self.browser.rename_edit.setText("尚未提交")
            self.view.resize(1140, 710)
            QTest.qWait(200)
            self.assertEqual(self.browser.rename_edit.text(), "尚未提交")
            QTest.keyClick(self.browser.rename_edit, core.Qt.Key_Escape)
            self.assertTrue(folder.exists())

    def test_resize_preserves_scroll_position(self):
        for number in range(20):
            self.studio.store.create_folder(f"文件夹 {number}")
        self.studio.browse()
        self.app.processEvents()
        scroll = self.browser.scroll.verticalScrollBar()
        scroll.setValue(250)
        self.assertEqual(scroll.value(), 250)
        self.view.resize(1100, 650)
        QTest.qWait(200)
        self.assertEqual(scroll.value(), 250)

    def test_control_wheel_zooms_without_changing_adjustments(self):
        studio = self.studio
        for target in (studio.before, studio.sliders[0]):
            point = target.mapTo(self.view.scroll.viewport(), target.rect().center())
            viewport = self.view.scroll.viewport()
            event = gui.QWheelEvent(core.QPointF(point), core.QPointF(viewport.mapToGlobal(point)),
                                    core.QPoint(), core.QPoint(0, 120), core.Qt.NoButton,
                                    core.Qt.ControlModifier, core.Qt.NoScrollPhase, False)
            self.app.sendEvent(target, event)
            self.assertTrue(event.isAccepted())
        self.assertEqual(studio.page_zoom.slider.value(), 120)
        self.assertEqual(studio.sliders[0].value(), 0)

    def test_page_zoom_and_pixel_mode(self):
        studio = self.studio
        studio.load_rgb(Image.new("RGB", (1600, 900), "blue"), "图")
        self.app.processEvents()
        width = studio.panel.width()
        studio.page_zoom.slider.setValue(150)
        self.assertEqual(studio.scale, 1.5)
        self.assertGreater(studio.panel.width(), width)
        self.assertEqual(self.browser.page_zoom.slider.value(), 150)
        studio.pixel_button.click()
        self.wait_preview()
        self.assertIsNotNone(studio.pixel_center)
        self.assertEqual(studio.page_zoom.slider.value(), 150)
        self.assertAlmostEqual(studio.before.image_rect().width() * studio.pixel_scale(),
                               studio.before.source.width(), delta=1)
        studio.browse()
        self.browser.page_zoom.slider.setValue(160)
        QTest.qWait(200)
        self.assertEqual(studio.page_zoom.slider.value(), 160)
        self.assertEqual(studio.scale, 1.6)
        self.assertEqual(self.browser.rendered_width, self.browser.width())
        self.view.fit_window()
        self.assertEqual(studio.scale, 1.0)

    def test_zoom_and_scroll_to_panel(self):
        studio = self.studio
        self.view.resize(980, 640)
        studio.page_zoom.slider.setValue(180)
        horizontal = self.view.scroll.horizontalScrollBar()
        vertical = self.view.scroll.verticalScrollBar()
        self.assertGreater(horizontal.maximum(), 0)
        self.assertGreater(vertical.maximum(), 0)
        horizontal.setValue(horizontal.maximum())
        vertical.setValue(0)
        self.app.processEvents()
        position = studio.screen_point(studio.position_button, studio.position_button.rect().center())
        point = self.view.scroll.viewport().mapFromGlobal(position)
        self.assertTrue(self.view.scroll.viewport().rect().contains(point))
        self.assertIs(self.view.scroll.viewport().childAt(point), studio.position_button)
        QTest.mouseClick(studio.position_button, core.Qt.LeftButton)
        self.assertEqual(studio.dock_side, "bottom")
        self.view.fit_window()
        self.assertEqual(horizontal.value(), 0)
        self.assertEqual(vertical.value(), 0)
        self.assertEqual(studio.scale, 1.0)


if __name__ == "__main__":
    unittest.main()
