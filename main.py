"""彩色图像处理系统。运行 python main.py。"""
import sys
import ctypes
from ctypes import wintypes
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms
from PyQt5 import QtCore as core, QtGui as gui, QtWidgets as qt

from colors import SPACES, pixels, split, process_rgb
from navigation import FolderPage, ImagePage, Navigation, PageZoom, PopupMenu, icon_canvas, recent_pages
from project_browser import Browser, FolderFlyout, SaveProject, Sheet, ask, notice, new_folder
from project_store import ProjectStore, available_name, valid_name
from editor_widgets import (AdjustmentValue, ColorSlider, FileLabel, Histogram, ImageInfoButton,
                            Preview, RatioDialog, card, choices, label, tool_icon)
from image_pipeline import crop_frame, decode_image, export_image, prepare_image, thumbnail, with_alpha
from preview_jobs import PreviewQueue
from panel_dock import PanelDock
from styles import STYLE, TITLE_STYLE, LayoutMetrics, scaled_style, PANEL_SCROLL_STYLE, FLOATING_PANEL_STYLE

Qt = core.Qt


class FileTask(core.QThread):
    progress = core.pyqtSignal(int)

    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.error = None
        self.cancelled = False
        self.committed = False

    def cancel(self):
        self.cancelled = True
        self.requestInterruption()

    def isInterruptionRequested(self):
        return self.cancelled or super().isInterruptionRequested()

    def run(self):
        try:
            self.operation(self)
        except Exception as error:
            self.error = error


def run_task(parent, title, operation):
    app = qt.QApplication.instance()
    if getattr(app, "file_task", None) is not None:
        return False
    task = FileTask(operation)
    app.file_task = task
    try:
        return wait_for_task(parent, title, task)
    finally:
        app.file_task = None


def wait_for_task(parent, title, task):
    dialog = Sheet(parent, title)
    dialog.setWindowModality(Qt.ApplicationModal)
    bar = qt.QProgressBar()
    bar.setStyleSheet("QProgressBar {text-align:center;border:0;background:#eceef1;border-radius:6px;}"
                      "QProgressBar::chunk {background:#f6b7ab;border-radius:6px;}")
    dialog.content.addWidget(bar)
    cancel = qt.QPushButton("取消")
    cancel.clicked.connect(dialog.reject)
    dialog.content.addWidget(cancel, alignment=Qt.AlignRight)
    dialog.finished.connect(task.cancel)
    task.progress.connect(bar.setValue)
    delay = core.QTimer(dialog, singleShot=True, interval=200)
    delay.timeout.connect(dialog.show)
    delay.start()
    loop = core.QEventLoop()
    task.finished.connect(loop.quit)
    task.start()
    loop.exec_()
    task.wait()
    delay.stop()
    dialog.finished.disconnect(task.cancel)
    dialog.close()
    dialog.deleteLater()
    if task.error:
        raise task.error
    return task.committed or not task.cancelled


class Studio(PanelDock, qt.QWidget):
    BASE_SIZE = core.QSize(840, 420)
    run_task = staticmethod(run_task)

    def __init__(self, project_root=None):
        super().__init__()
        self.setWindowTitle("彩色图像处理系统")
        self.scale = 1.0
        self.setMinimumSize(self.BASE_SIZE)
        self.resize(1270, 760)
        self.setStyleSheet(STYLE)
        self.page_view = None
        self.original = None
        self.alpha = None
        self.thumbnail = None
        self.full_thumbnail = self.frame = self.ratio = None
        documents = core.QStandardPaths.writableLocation(core.QStandardPaths.DocumentsLocation)
        self.store = ProjectStore(project_root or Path(documents) / "彩色图像处理项目")
        self.history = []
        self.page = ImagePage("编辑器")
        self.project = None
        self.saved_settings = None
        self.project_revision = None
        self.undo_steps = []
        self.redo_steps = []
        self.recording = False
        self.last_edit = None
        self.dock_side = "right"
        self.right_width = None
        self.bottom_height = None
        self.dual_column = False
        self.autosave = qt.QCheckBox("自动保存")
        self.autosave.setChecked(True)
        self.autosave.toggled.connect(self.update_save_status)
        self.autosave.setToolTip("返回项目库、切图或关闭时保存修改。导出图片单独执行。")
        self.autosave.hide()
        self.preview_queue = PreviewQueue(self)
        self.timer = core.QTimer(self, singleShot=True, interval=16)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.quick_preview)
        self.settle_timer = core.QTimer(self, singleShot=True, interval=120)
        self.settle_timer.timeout.connect(self.refresh)
        self.quick_thumbnail = None
        self.displayed_source = None
        self.build_editor()
        self.build_panel()
        self.space_states = {}
        self.active_space = None
        self.set_space()
        self.build_navigation()
        self.editor.installEventFilter(self)

    def build_editor(self):
        shell = qt.QHBoxLayout(self)
        shell.setContentsMargins(10, 0, 0, 0)
        shell.setSpacing(0)
        rail = self.rail = qt.QVBoxLayout()
        rail.setContentsMargins(0, 14, 0, 14)
        rail.setSpacing(6)
        shell.addLayout(rail)
        self.editor_button = qt.QPushButton()
        self.folder_button = qt.QPushButton()
        for button, icon, name in [(self.editor_button, "editor", "编辑"),
                                   (self.folder_button, "folder", "文件夹")]:
            button.setObjectName("rail")
            button.setFixedSize(44, 34)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setIcon(tool_icon(icon))
            button.setIconSize(core.QSize(18, 18))
            button.setAccessibleName(name)
            button.setCursor(Qt.PointingHandCursor)
        rail.addWidget(self.editor_button)
        self.editor_button.setChecked(True)
        self.editor_button.clicked.connect(self.show_editor)
        self.folder_button.clicked.connect(lambda: self.browse(page=FolderPage(None)))

        self.pages = qt.QStackedWidget()
        shell.addWidget(self.pages, 1)
        self.editor = qt.QWidget()
        self.pages.addWidget(self.editor)
        root = qt.QVBoxLayout(self.editor)
        root.setContentsMargins(14, 14, 20, 18)
        root.setSpacing(12)
        self.build_rail_tools()
        self.build_header(root)
        self.build_previews(root)

    def build_header(self, root):
        tools = qt.QWidget()
        tools.setObjectName("editorTools")
        header = self.header = qt.QHBoxLayout(tools)
        header.setContentsMargins(0, 0, 0, 0)
        root.addWidget(tools)
        self.navigation = Navigation(self, self.store)
        header.addWidget(self.navigation)
        self.page_zoom = PageZoom(self.editor)
        header.addWidget(self.page_zoom)
        self.info = FileLabel()
        self.info.setText("")
        self.info.setTextFormat(Qt.PlainText)
        self.pixel_button = qt.QPushButton("1:1")
        self.pixel_button.setCheckable(True)
        self.pixel_button.setEnabled(False)
        self.pixel_button.setToolTip("原尺寸局部检查，拖动平移。再次点击适应画布。")
        self.pixel_button.toggled.connect(self.pixel_view)
        self.pixel_center = None
        self.drag_position = None
        self.info.setMinimumWidth(0)
        self.info.setSizePolicy(qt.QSizePolicy.Ignored, qt.QSizePolicy.Preferred)
        self.info.setObjectName("file")
        self.info_button = ImageInfoButton()
        self.info_button.clicked.connect(lambda: notice(self, "原图信息", self.info.toolTip()))
        self.info_button.hide()
        self.ratio_button = qt.QPushButton("宽高比")
        self.ratio_button.setToolTip("选择画幅比例，预览居中裁切")
        self.ratio_button.setEnabled(False)
        self.ratio_button.clicked.connect(self.choose_ratio)
        for button in (self.ratio_button, self.pixel_button):
            button.setFixedHeight(32)
            button.setCursor(Qt.PointingHandCursor)
            header.addWidget(button)
        header.addWidget(self.autosave)
        self.paste_shortcut = qt.QShortcut(gui.QKeySequence.Paste, self)
        self.paste_shortcut.activated.connect(self.paste_image)
        self.save_button = qt.QPushButton("保存结果")
        self.save_button.setMinimumWidth(116)
        self.save_button.clicked.connect(self.save)
        self.save_button.setObjectName("primary")
        self.save_button.setEnabled(False)
        header.addSpacing(4)
        self.undo_button = qt.QPushButton("↶")
        self.redo_button = qt.QPushButton("↷")
        for button, text, action in [(self.undo_button, "撤销 (Ctrl+Z)", self.undo),
                                     (self.redo_button, "重做 (Ctrl+Y)", self.redo)]:
            button.setToolTip(text)
            button.setFixedSize(32, 32)
            button.setObjectName("history")
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(action)
            button.setEnabled(False)
            header.addWidget(button)
        header.addStretch()
        self.project_button = qt.QPushButton("保存项目")
        self.project_button.setToolTip("保存当前项目，已有项目会更新 (Ctrl+S)")
        self.project_button.setEnabled(False)
        self.project_button.clicked.connect(self.save_project)
        header.addWidget(self.project_button)
        self.version_button = qt.QPushButton("另存当前编辑")
        self.version_button.setToolTip("保留已有项目，将当前图片和参数保存为新项目")
        self.version_button.clicked.connect(self.save_as)
        self.version_button.hide()
        header.addWidget(self.version_button)
        self.project_shortcut = qt.QShortcut(gui.QKeySequence.Save, self)
        self.project_shortcut.activated.connect(self.project_button.click)
        self.save_button.setToolTip("导出原尺寸图片")
        header.addWidget(self.save_button)
        for button in (self.project_button, self.version_button, self.save_button):
            button.setFixedHeight(32)
            button.setCursor(Qt.PointingHandCursor)
        rule = qt.QFrame()
        rule.setObjectName("separator")
        rule.setFixedHeight(1)
        root.addWidget(rule)

    def build_rail_tools(self):
        rail = self.rail
        self.histogram = Histogram(self)
        self.hist_button = qt.QPushButton()
        self.hist_button.setObjectName("rail")
        self.hist_button.setFixedSize(44, 34)
        self.hist_button.setAccessibleName("直方图")
        self.hist_button.setToolTip("直方图 · 当前结果与原图")
        self.hist_button.setCursor(Qt.PointingHandCursor)
        self.hist_button.setCheckable(True)
        self.hist_button.toggled.connect(self.toggle_histogram)
        self.histogram.installEventFilter(self)
        self.split_button = qt.QPushButton("分界对比")
        self.split_button.setCheckable(True)
        self.split_button.setToolTip("拖动结果图中的分界线，左侧原图，右侧结果")
        self.split_button.toggled.connect(self.update_split)
        self.lens_button = qt.QPushButton("放大镜")
        self.lens_button.setCheckable(True)
        self.lens_button.setToolTip("在多通道预览中移动鼠标，滚轮调节倍率")
        self.lens_button.toggled.connect(self.toggle_lens)
        self.zoom = 2.0
        for button, symbol in [(self.hist_button, "histogram"), (self.split_button, "split"),
                               (self.lens_button, "lens")]:
            button.setIcon(tool_icon(symbol))
            button.setEnabled(False)
        rail.addWidget(self.hist_button)
        self.folder_row = qt.QHBoxLayout()
        self.folder_row.setSpacing(2)
        self.folder_row.addWidget(self.folder_button)
        self.folder_toggle = qt.QToolButton()
        self.folder_toggle.setFixedSize(32, 34)
        self.folder_toggle.setIconSize(core.QSize(16, 16))
        self.folder_toggle.setIcon(tool_icon("down"))
        self.folder_toggle.setCursor(Qt.PointingHandCursor)
        self.folder_toggle.setStyleSheet("QToolButton {border:none;border-radius:10px;background:transparent;}"
                                         "QToolButton:hover {background:#e9eaf0;}")
        self.folder_toggle.setCheckable(True)
        self.folder_toggle.setChecked(True)
        self.folder_toggle.hide()
        self.folder_row.addWidget(self.folder_toggle)
        rail.addLayout(self.folder_row)
        rail.addStretch()

    def build_previews(self, root):
        body = self.body = qt.QHBoxLayout()
        body.setSpacing(8)
        root.addLayout(body, 1)
        self.before = Preview("打开图片  ·  Ctrl+O\n也可拖入图片或按 Ctrl+V 粘贴")
        self.after = Preview("")
        self.caption = label("处理结果", "heading")
        self.caption.setMinimumWidth(0)
        self.caption.setSizePolicy(qt.QSizePolicy.Ignored, qt.QSizePolicy.Preferred)
        for preview in (self.before, self.after):
            panel, layout = card()
            row = qt.QBoxLayout(qt.QBoxLayout.LeftToRight)
            row.setSpacing(8)
            if preview is self.before:
                row.addWidget(label("原图", "heading"))
                row.addWidget(self.info, 1)
                row.addWidget(self.info_button)
                self.open_button = qt.QPushButton("打开图片")
                self.open_button.setObjectName("open")
                self.open_button.setFixedHeight(30)
                self.open_button.setToolTip("打开本地图片 (Ctrl+O)")
                self.open_button.setAccessibleName("打开本地图片")
                self.open_button.setCursor(Qt.PointingHandCursor)
                self.open_button.clicked.connect(self.open_image)
                row.addWidget(self.open_button)
            else:
                self.result_header = row
                actions = qt.QHBoxLayout()
                self.caption.setMinimumHeight(30)
                row.addWidget(self.caption, 1)
                self.compare_button = qt.QPushButton("按住对比")
                self.compare_button.setToolTip("按住查看原图，松开返回处理结果")
                self.compare_button.pressed.connect(self.compare_original)
                self.compare_button.released.connect(self.end_compare)
                self.compare_button.setEnabled(False)
                for button in (self.split_button, self.lens_button, self.compare_button):
                    button.setObjectName("view")
                    actions.addWidget(button)
                row.addLayout(actions)
            if preview is self.before:
                self.original_header = qt.QWidget()
                row.setContentsMargins(0, 0, 0, 0)
                row.setAlignment(Qt.AlignTop)
                self.original_header.setLayout(row)
                layout.addWidget(self.original_header)
                layout.addWidget(preview, 1)
            else:
                layout.addLayout(row)
                self.results = qt.QStackedWidget()
                self.results.addWidget(preview)
                grid = qt.QWidget()
                tiles = qt.QGridLayout(grid)
                tiles.setContentsMargins(0, 0, 0, 0)
                tiles.setSpacing(5)
                self.tiles = []
                for index in range(4):
                    tile = qt.QVBoxLayout()
                    tile.setSpacing(4)
                    title = label("", "hint")
                    title.setAlignment(Qt.AlignCenter)
                    image = Preview("")
                    tile.addWidget(title)
                    tile.addWidget(image, 1)
                    tiles.addLayout(tile, index // 2, index % 2)
                    self.tiles.append((title, image))
                self.results.addWidget(grid)
                self.reference = Preview("")
                self.results.addWidget(self.reference)
                layout.addWidget(self.results, 1)
            body.addWidget(panel, 1)
        self.previews = [self.before, self.after, self.reference, *(image for _, image in self.tiles)]
        for preview in self.previews:
            preview.installEventFilter(self)

    def build_adjustments(self, title):
        controls = self.adjustments
        self.sliders = []
        self.values = []
        self.reset_menu = PopupMenu(self.panel)
        for name, limit, unit in [("色调", 180, "°"), ("饱和度", 100, "%"), ("亮度", 100, "%")]:
            row = qt.QHBoxLayout()
            row.addWidget(label(name, "heading"))
            row.addStretch()
            value = AdjustmentValue()
            value.setRange(-limit, limit)
            value.setSuffix(unit)
            value.setAlignment(Qt.AlignCenter)
            value.setFixedWidth(64)
            value.setFixedHeight(28)
            value.setStyleSheet("QSpinBox {border-radius:14px;}")
            value.setButtonSymbols(qt.QAbstractSpinBox.NoButtons)
            value.setKeyboardTracking(False)
            value.setToolTip("输入数值，或用上下方向键微调")
            for sign, step in [("−", -1), ("+", 1)]:
                button = qt.QPushButton(sign)
                button.setObjectName("step")
                button.setFixedSize(28, 28)
                button.setToolTip(f"{name} {step:+d}{unit}")
                button.setAccessibleName(f"{name} {step:+d}")
                button.setAutoRepeat(True)
                button.setAutoRepeatDelay(350)
                button.setAutoRepeatInterval(90)
                button.clicked.connect(lambda checked, target=value, delta=step: target.nudge(delta))
                if step > 0:
                    row.addWidget(value)
                row.addWidget(button)
            self.reset_menu.addAction(name + "归零", lambda target=value: target.setValue(0))
            controls.addLayout(row)
            slider = ColorSlider(Qt.Horizontal)
            slider.setRange(-limit, limit)
            slider.setToolTip("点击或拖动调整，方向键微调")
            if name == "色调":
                slider.setStyleSheet("QSlider::groove:horizontal {height:6px;background:"
                                     "qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 cyan,"
                                     "stop:0.167 blue,stop:0.333 magenta,stop:0.5 red,"
                                     "stop:0.667 yellow,stop:0.833 lime,stop:1 cyan);}"
                                     "QSlider::sub-page:horizontal {background:transparent;}")
            elif name == "亮度":
                slider.setStyleSheet("QSlider::groove:horizontal {height:6px;background:"
                                     "qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 black,stop:1 white);}"
                                     "QSlider::sub-page:horizontal {background:transparent;}")
            slider.valueChanged.connect(value.setValue)
            value.valueChanged.connect(slider.setValue)
            slider.valueChanged.connect(self.schedule)
            slider.sliderReleased.connect(self.finish_adjustment)
            slider.setFixedHeight(22)
            controls.addWidget(slider)
            controls.addSpacing(2)
            self.sliders.append(slider)
            self.values.append(value)

        self.reset_menu.addSeparator()
        self.reset_menu.addAction("全部调色归零", self.clear_colors)
        self.reset_menu.addAction("恢复原图", self.reset)
        self.reset_button = qt.QPushButton("重置 ▾")
        self.reset_button.setObjectName("reset")
        self.reset_button.setCursor(Qt.PointingHandCursor)
        self.reset_button.clicked.connect(self.show_reset_menu)
        self.reset_button.installEventFilter(self)
        title.addWidget(self.reset_button)
        self.window_buttons = []
        for glyph, text, callback in [("−", "最小化面板", self.toolbox.showMinimized),
                                      ("×", "合并面板", self.toolbox.reject)]:
            button = qt.QPushButton(glyph)
            button.setFixedSize(24, 26)
            button.setObjectName("windowButton")
            button.setToolTip(text)
            button.setAccessibleName(text)
            button.clicked.connect(callback)
            button.hide()
            title.addWidget(button)
            self.window_buttons.append(button)
        self.enhance = qt.QCheckBox("提亮高饱和色")
        self.enhance.setToolTip("HSI 增加强度时可能裁剪亮部。启用后向白色过渡，降低饱和度。")
        self.enhance.toggled.connect(self.schedule)
        controls.addWidget(self.enhance)
        self.build_channels()

    def build_channels(self):
        self.divider = qt.QFrame()
        self.divider.setStyleSheet("background:#e1e2e7;")
        self.divider.setSizePolicy(qt.QSizePolicy.Expanding, qt.QSizePolicy.Expanding)
        self.divider.setMinimumSize(1, 1)
        self.groups.addWidget(self.divider)
        self.channel_group = qt.QFrame()
        self.channel_group.setObjectName("channelGroup")
        self.channels = qt.QVBoxLayout(self.channel_group)
        self.groups.addWidget(self.channel_group)
        controls = self.channels
        controls.addWidget(label("颜色空间", "heading"))
        self.space = choices(self, controls, SPACES, segmented=True)
        self.space.button(0).setChecked(True)
        controls.addSpacing(10)
        controls.addWidget(label("通道显示", "heading"))
        self.mode = choices(self, controls, ["合并", "分离", "多通道预览"], segmented=True)
        self.mode.button(0).setChecked(True)
        self.grid_output = qt.QCheckBox("查看合并结果分量")
        self.grid_output.setToolTip("按合并开关计算四格，导出同一张合并图")
        self.grid_output.toggled.connect(self.schedule)
        self.grid_output.hide()
        controls.addWidget(self.grid_output)
        self.channel_panel = qt.QStackedWidget()
        self.channel_panel.setObjectName("channels")
        controls.addWidget(self.channel_panel)
        for _ in range(2):
            page = qt.QWidget()
            page.setObjectName("page")
            grid = qt.QVBoxLayout(page)
            grid.setContentsMargins(0, 0, 0, 0)
            self.channel_panel.addWidget(page)
        self.merge_group = choices(self, self.channel_panel.widget(0).layout(),
                                   [""] * 4, exclusive=False)
        self.checks = self.merge_group.buttons()
        self.channel = choices(self, self.channel_panel.widget(1).layout(), [""] * 4)
        self.merge_group.buttonClicked.connect(self.schedule)
        self.channel.buttonClicked.connect(self.schedule)
        self.space.buttonClicked.connect(self.set_space)
        self.mode.buttonClicked.connect(self.set_mode)
        self.hint = label("", "hint")
        self.hint.setWordWrap(True)
        self.hint.setToolTip("各阶段独立统计，同一像素可能在两个阶段均发生裁剪。"
                             "快速预览和 1:1 模式仅统计当前计算区域。")
        controls.addWidget(self.hint)
        self.groups.addStretch()

    def build_navigation(self):
        self.browser = Browser(self)
        self.pages.addWidget(self.browser)
        self.page_zoom.changed.connect(self.browser.page_zoom.slider.setValue)
        self.browser.page_zoom.changed.connect(self.page_zoom.slider.setValue)
        self.folder_menu = FolderFlyout(self)
        self.folder_toggle.toggled.connect(self.folder_menu.toggle_tree)
        self.folder_toggle.toggled.connect(lambda on: self.folder_toggle.setIcon(tool_icon("down" if on else "right")))
        for parent in (self, self.toolbox):
            for key, callback in [("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo),
                                  ("Ctrl+O", self.open_image), ("Ctrl+Shift+S", self.save_button.click)]:
                shortcut = qt.QShortcut(gui.QKeySequence(key), parent)
                shortcut.activated.connect(callback)
        self.navigation.set_shortcuts_enabled(True)
        self.update_headers()

    def px(self, value):
        return round(value * self.scale)

    def set_page_scale(self, scale):
        if self.scale == scale:
            return
        previous = self.scale
        self.scale = scale
        self.setStyleSheet(scaled_style(STYLE, scale))
        self.metrics.apply(scale)
        self.panel_metrics.apply(scale)
        self.panel_scroll.setStyleSheet(scaled_style(PANEL_SCROLL_STYLE, scale))
        self.toolbox.setStyleSheet(scaled_style(STYLE, scale))
        self.toolbox.setMinimumSize(self.px(296), self.px(210))
        if self.panel.parentWidget() is self.toolbox:
            self.panel.setStyleSheet(scaled_style(FLOATING_PANEL_STYLE, scale))
            self.size_toolbox(self.toolbox.size() / previous)
        else:
            self.layout_panel()
        self.folder_menu.update_scale()
        self.browser.update_scale()
        self.setMinimumSize(self.BASE_SIZE * scale)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.folder_menu.update_size()

    def update_headers(self):
        compact = (self.editor.width() - self.docked_width() < self.px(630) and
                   self.panel.parentWidget() is self.editor and self.dock_side == "right")
        narrow = self.editor.width() < self.px(880)
        self.header.setSpacing(self.px(6 if narrow else 9))
        self.version_button.setText("另存版本" if narrow else "另存当前编辑")
        padding = f"padding:0 {self.px(8)}px;" if narrow else ""
        for button in (self.ratio_button, self.pixel_button):
            if button.styleSheet() != padding:
                button.setStyleSheet(padding)
        self.result_header.setDirection(qt.QBoxLayout.TopToBottom if compact else qt.QBoxLayout.LeftToRight)
        self.original_header.setFixedHeight(self.result_header.sizeHint().height())
        self.info.setText(self.info.full_text)

    def toggle_histogram(self, visible):
        self.folder_menu.hist_label.hide()
        self.histogram.setVisible(visible)
        if visible:
            self.update_histogram()

    def update_histogram(self):
        if self.original is not None:
            self.refresh()

    def update_split(self, enabled):
        self.after.divider_drag = None
        self.after.original = self.before.source if enabled else None
        self.after.setCursor(Qt.SizeHorCursor if enabled else Qt.ArrowCursor)
        self.after.update()

    def toggle_lens(self, enabled):
        if enabled:
            self.lens_button.setText(f"放大镜 {self.zoom:g}×")
        else:
            self.lens_button.setText("放大镜")
            self.show_lens(None)

    def show_lens(self, point):
        for _, preview in self.tiles:
            preview.lens = point
            preview.zoom = self.zoom
            preview.update()

    def choose_ratio(self):
        dialog = RatioDialog(self)
        if dialog.exec_() and self.ratio != dialog.ratio:
            self.set_ratio(dialog.ratio)
            self.record_edit()
            self.refresh()
        dialog.deleteLater()

    def set_ratio(self, ratio):
        if self.original is None:
            return
        self.ratio = ratio
        self.frame = crop_frame(self.original, ratio)
        self.thumbnail = crop_frame(self.full_thumbnail, ratio)
        self.quick_thumbnail = None
        self.displayed_source = None
        self.ratio_button.setText(f"画幅 {ratio}" if ratio else "宽高比")
        if self.pixel_center is not None:
            height, width = self.frame.shape[:2]
            self.pixel_center = core.QPoint(width // 2, height // 2)
        self.update_info()

    def pixel_view(self, enabled):
        if self.original is None:
            return
        height, width = self.frame.shape[:2]
        self.pixel_center = core.QPoint(width // 2, height // 2) if enabled else None
        self.pixel_button.setText("适应画布" if enabled else "1:1")
        self.update_info()
        self.refresh()

    def pixel_region(self):
        height, width = self.frame.shape[:2]
        views = [self.before, self.tiles[0][1] if self.mode.checkedId() == 2 else self.after]
        scale = self.pixel_scale()
        w = min(width, max(1, int(min(v.width() for v in views) * scale)))
        h = min(height, max(1, int(min(v.height() for v in views) * scale)))
        x = max(0, min(width - w, self.pixel_center.x() - w // 2))
        y = max(0, min(height - h, self.pixel_center.y() - h // 2))
        self.pixel_origin = (x, y)
        data = self.frame[y:y+h, x:x+w]
        if self.alpha is None:
            return data
        mask = crop_frame(self.alpha, self.ratio)
        return with_alpha(data, mask[y:y+h, x:x+w])

    def screen_point(self, widget, point):
        return widget.mapToGlobal(point)

    def visible_rect(self):
        if self.page_view is None:
            return self.rect()
        viewport = self.page_view.scroll.viewport()
        return core.QRect(self.mapFromGlobal(viewport.mapToGlobal(core.QPoint())),
                          viewport.size()).intersected(self.rect())

    def page_point(self, screen_position):
        return self.mapFromGlobal(screen_position)

    def pixel_scale(self):
        return self.devicePixelRatioF()

    def eventFilter(self, obj, event):
        kind = event.type()
        if obj is self.editor and kind == core.QEvent.Resize:
            if self.panel.parentWidget() is self.editor:
                self.resize_dock()
            else:
                self.update_headers()
        if kind in (core.QEvent.Move, core.QEvent.Resize) and obj in (
                getattr(self, "reset_button", None), getattr(self, "toolbox", None), getattr(self, "panel", None)):
            self.reposition_reset_menu()
        if obj is getattr(self, "panel", None) and kind in (core.QEvent.Move, core.QEvent.Resize):
            self.dock_handle.align()
        if isinstance(obj, Preview):
            if kind == core.QEvent.Resize and self.pixel_center is not None:
                self.schedule()
            if kind == core.QEvent.MouseButtonRelease:
                self.drag_position = None
            if obj.original is None and self.pixel_center is not None:
                if kind == core.QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                    self.drag_position = event.pos()
                    return True
                if kind == core.QEvent.MouseMove and self.drag_position is not None and event.buttons() & Qt.LeftButton:
                    delta = event.pos() - self.drag_position
                    height, width = self.frame.shape[:2]
                    pos = self.pixel_center - delta * self.pixel_scale()
                    self.pixel_center = core.QPoint(max(0, min(width - 1, pos.x())),
                                                   max(0, min(height - 1, pos.y())))
                    self.schedule()
                    self.drag_position = event.pos()
                    return True
        if kind == core.QEvent.Resize and obj is self.toolbox:
            self.layout_panel()
        if obj is self.histogram and kind == core.QEvent.Close:
            self.hist_button.setChecked(False)
        if isinstance(obj, Preview) and self.lens_button.isChecked():
            if kind == core.QEvent.Leave:
                self.show_lens(None)
            elif kind in (core.QEvent.MouseMove, core.QEvent.Wheel):
                rect = obj.image_rect()
                pos = event.pos()
                if not rect.contains(pos):
                    self.show_lens(None)
                    return False
                if kind == core.QEvent.Wheel:
                    self.zoom = max(1.5, min(5, self.zoom + (0.5 if event.angleDelta().y() > 0 else -0.5)))
                    self.lens_button.setText(f"放大镜 {self.zoom:g}×")
                self.show_lens(((pos.x() - rect.x()) / rect.width(),
                                (pos.y() - rect.y()) / rect.height()))
                return kind == core.QEvent.Wheel
        return super().eventFilter(obj, event)

    def compare_original(self):
        if self.original is not None and self.results.currentIndex() != 2:
            self.results.setCurrentIndex(2)
            self.reference.pixel_scale = self.pixel_scale() if self.pixel_center is not None else None
            self.reference.show_array(self.pixel_region() if self.pixel_center is not None else self.thumbnail)
            self.caption.setText("原图")

    def end_compare(self):
        self.results.setCurrentIndex(int(self.mode.checkedId() == 2))
        if self.original is not None:
            self.refresh()

    def schedule(self):
        if self.original is None:
            return
        # 连续拖动时，允许正在计算的小图完成，新的参数只保留最后一次。
        if not self.preview_queue.is_quick(self.quick_thumbnail):
            self.preview_queue.cancel()
        if not self.timer.isActive():
            self.timer.start()
        self.settle_timer.start()
        if not any(slider.isSliderDown() for slider in self.sliders):
            self.record_edit()
        self.update_save_status()

    def needs_quick_preview(self):
        return self.pixel_center is None and self.frame.shape[0] * self.frame.shape[1] > 180_000

    def finish_adjustment(self):
        self.record_edit()
        if self.timer.isActive() and self.original is not None and self.needs_quick_preview():
            self.timer.stop()
            self.quick_preview()
        self.refresh()

    def quick_preview(self):
        if self.original is None:
            return
        if not self.needs_quick_preview():
            self.refresh()
            return
        if self.quick_thumbnail is None:
            self.quick_thumbnail = thumbnail(Image.fromarray(self.thumbnail), (360, 360))
        self.request_preview(self.quick_thumbnail, None, None)

    def record_edit(self):
        if not self.recording or self.original is None:
            return
        state = self.settings()
        if self.last_edit != state:
            self.undo_steps.append(self.last_edit)
            self.undo_steps = self.undo_steps[-100:]
            self.redo_steps.clear()
            self.last_edit = state
            self.sync_history()

    def sync_history(self):
        self.undo_button.setEnabled(bool(self.undo_steps))
        self.redo_button.setEnabled(bool(self.redo_steps))

    def restore_edit(self, source, destination):
        if source:
            self.recording = False
            destination.append(self.settings())
            self.apply_settings(source.pop())
            self.last_edit = self.settings()
            self.recording = True
            self.sync_history()

    def undo(self):
        self.restore_edit(self.undo_steps, self.redo_steps)

    def redo(self):
        self.restore_edit(self.redo_steps, self.undo_steps)

    def set_space(self):
        space = self.space.checkedButton().text()
        if self.active_space == space:
            return
        if self.active_space:
            self.space_states[self.active_space] = (self.channel.checkedId(),
                                                    [b.isChecked() for b in self.checks])
        self.active_space = space
        names = SPACES[space]
        selected, checks = self.space_states.get(space, (0, [True] * 4))
        self.channel.button(selected).setChecked(True)
        for button, checked in zip(self.checks, checks):
            button.setChecked(checked)
        for index, name in enumerate(names):
            self.channel.button(index).setText(name)
            self.checks[index].setText(name)
            effects = {
                "RGB": ["红色归零", "绿色归零", "蓝色归零"],
                "CMYK": ["青色归零", "品红归零", "黄色归零", "去掉黑色成分，K 归零"],
                "HSI": ["色调归零至 0°，灰色无色调", "饱和度归零，变为灰度", "强度 I 归零，变黑"],
                "YCrCb": ["亮度 Y 归零，保留色差，超出范围会裁剪", "红色差置为中性 0.5", "蓝色差置为中性 0.5"]
            }
            self.checks[index].setToolTip("关闭后：" + effects[space][index])
            self.channel.button(index).setToolTip("显示 " + name + " 的灰度图" + ("，灰色像素无色调" if name == "色调 H" else ""))
        self.set_mode()

    def set_mode(self):
        mode = self.mode.checkedId()
        multiple = mode == 2
        if multiple:
            self.split_button.setChecked(False)
        else:
            self.lens_button.setChecked(False)
        self.split_button.setVisible(not multiple)
        self.lens_button.setVisible(multiple)
        self.split_button.setEnabled(self.original is not None)
        self.results.setCurrentIndex(int(multiple))
        self.update_output_labels()
        self.channel_panel.setVisible(not multiple)
        self.grid_output.setVisible(multiple)
        self.channel_panel.setCurrentIndex(int(mode == 1))
        count = len(SPACES[self.space.checkedButton().text()])
        for index, check in enumerate(self.checks):
            check.setVisible(index < count)
            self.channel.button(index).setVisible(index < count)
        self.schedule()

    def update_output_labels(self, clipped=(0, 0)):
        mode = self.mode.checkedId()
        space = self.space.checkedButton().text()
        off = [name for name, button in zip(SPACES[space], self.checks) if not button.isChecked()]
        disabled = "、".join(off) if off else "无"
        if mode == 2:
            title = "导出完整调色图"
            hint = f"四格显示调色后全部通道，导出完整调色图。\n合并时关闭：{disabled}"
            if self.grid_output.isChecked():
                title = "导出合并图"
                hint = f"四格显示合并后的分量，导出合并图。\n关闭：{disabled}"
        elif mode == 1:
            name = self.channel.checkedButton().text().split()[-1]
            title = f"导出 {name} 灰度图"
            hint = f"分离 {name}，导出单通道灰度图。"
        else:
            title = "导出合并图"
            hint = f"合并后导出。关闭：{disabled}"
        self.save_button.setText(title)
        self.save_button.setToolTip(title + (" · 画幅 " + self.ratio if self.ratio else " · 原尺寸"))
        for stage, count in zip(("HSI 调色", "通道合并"), clipped):
            if count:
                hint += f"\n{stage}裁剪 {count:,} 个像素"
        self.hint.setText(hint)

    def clear_colors(self):
        was_recording = self.recording
        self.recording = False
        for slider in self.sliders:
            slider.setValue(0)
        self.recording = was_recording
        self.record_edit()

    def reset(self):
        was_recording = self.recording
        self.recording = False
        self.set_ratio(None)
        self.clear_colors()
        self.enhance.setChecked(False)
        self.grid_output.setChecked(False)
        self.active_space = None
        self.space_states.clear()
        self.space.button(0).setChecked(True)
        self.mode.button(0).setChecked(True)
        self.set_space()
        self.recording = was_recording
        self.record_edit()

    def process(self, data):
        return process_rgb(data[..., :3], self.settings())

    def update_save_status(self):
        if self.original is None:
            return
        dirty = self.settings() != self.saved_settings
        text = "保存到文件夹" if self.page.folder and not self.project else "保存项目"
        self.project_button.setText(text + (" *" if dirty else ""))
        status = "有未保存修改" if dirty else "项目已保存" if self.project else "保存项目"
        if self.page.folder and self.autosave.isChecked():
            status += " · 返回项目库、切图或关闭时自动保存"
        self.project_button.setToolTip(status)

    def refresh(self):
        self.timer.stop()
        self.settle_timer.stop()
        if self.original is None:
            return
        self.update_save_status()
        if self.pixel_center is not None:
            self.request_preview(self.pixel_region(), None, None)
        else:
            mask = crop_frame(self.alpha, self.ratio) if self.alpha is not None else None
            frame = self.frame if self.frame.shape[:2] != self.thumbnail.shape[:2] else None
            self.request_preview(self.thumbnail, frame, mask)

    def request_preview(self, source, frame, mask):
        if self.results.currentIndex() == 2:
            return
        scale = self.pixel_scale() if self.pixel_center is not None else None
        for preview in self.previews:
            preview.pixel_scale = scale
        original = source if self.pixel_center is not None else self.thumbnail
        if self.displayed_source is not original:
            self.before.show_array(original)
            self.displayed_source = original
        histogram = self.histogram.source.checkedId() if self.histogram.isVisible() else None
        self.preview_queue.submit(source, frame, mask, self.settings(), histogram)

    def show_preview(self, result, channels, names, series, clipped):
        if self.original is None or self.results.currentIndex() == 2:
            return
        self.update_output_labels(clipped)
        space = self.space.checkedButton().text()
        if series and self.histogram.isVisible():
            source = "1:1 局部" if self.pixel_center is not None else "预览"
            self.histogram.plot(space, series, source)
        if self.split_button.isChecked():
            self.after.original = self.before.source
        if channels:
            for (title, preview), name, image in zip(self.tiles, names, channels):
                title.setText(name)
                preview.show_array(image)
            self.caption.setText(space + (" · 合并结果分量" if self.grid_output.isChecked() else " · 调色后全部通道"))
        else:
            self.after.show_array(result)
            name = self.channel.checkedButton().text() if self.mode.checkedId() else "合并"
            self.caption.setText(space + " · " + name)
        if self.preview_queue.cache.source is self.quick_thumbnail:
            self.caption.setText(self.caption.text() + " · 快速预览")

    def create_folder(self):
        self.folder_menu.close_labels()
        folder = new_folder(self, self.store)
        if folder:
            self.browse(folder)

    def show_editor(self):
        self.folder_menu.close_labels()
        self.pages.setCurrentWidget(self.editor)
        self.folder_menu.sync_selection()
        self.editor_button.setChecked(True)
        self.hist_button.setEnabled(self.original is not None)
        self.paste_shortcut.setEnabled(True)
        self.project_shortcut.setEnabled(True)
        self.navigation.set_shortcuts_enabled(True)
        self.browser.navigation.set_shortcuts_enabled(False)
        self.editor.setFocus()
        if self.hist_button.isChecked():
            self.toggle_histogram(True)
        if self.toolbox.layout().indexOf(self.panel) != -1:
            self.toolbox.show()

    def browse(self, folder=None, *, page=None, history=None):
        self.folder_menu.close_labels()
        browser = self.browser
        if self.pages.currentWidget() is self.editor and (self.page.folder or self.project):
            if not self.confirm_switch():
                self.editor_button.setChecked(True)
                return
            if page is None and folder is None:
                folder = self.page.folder
        page = page or FolderPage(folder)
        if self.pages.currentWidget() is self.editor:
            if self.returning:
                self.toolbox.reject()
            self.target.hide()
            browser.history = recent_pages([*self.history, self.page]) if history is None else history
            self.toolbox.hide()
            self.histogram.hide()
            self.paste_shortcut.setEnabled(False)
            self.project_shortcut.setEnabled(False)
            self.pages.setCurrentWidget(browser)
            self.folder_button.setChecked(True)
            self.hist_button.setEnabled(False)
            self.navigation.set_shortcuts_enabled(False)
            browser.navigation.set_shortcuts_enabled(True)
            browser.display(page)
        elif page != browser.current_page():
            browser.visit(page)
        else:
            browser.reload_page()
        self.folder_menu.sync_selection()
        browser.setFocus()

    def reload_page(self):
        self.timer.stop()
        self.folder_menu.populate()
        if self.original is not None:
            self.refresh()
            return "已刷新预览"
        self.editor.update()
        return "已刷新编辑器"

    def set_history(self, pages):
        self.history = recent_pages(pages)
        self.navigation.sync()

    def go_back(self, index):
        if not 0 <= index < len(self.history):
            return
        page = self.history[index]
        if isinstance(page, FolderPage):
            self.browse(page=page, history=self.history[:index])
        else:
            self.restore_image(page, self.history[:index])

    def restore_image(self, page, history):
        if page is not self.page:
            if not self.confirm_switch(replacing=True):
                return False
            if page.project:
                if not self.open_project(page.path, record=False):
                    return False
            elif page.path:
                if not self.load_file(page.path, record=False, folder=page.folder):
                    return False
            elif page.clipboard is not None:
                self.set_image(Image.fromarray(page.clipboard), page.name, record=False, folder=page.folder)
            else:
                self.clear_image()
        self.set_history(history)
        return True

    def clear_image(self):
        self.timer.stop()
        self.settle_timer.stop()
        self.preview_queue.clear()
        self.displayed_source = self.quick_thumbnail = None
        self.hist_button.setChecked(False)
        self.split_button.setChecked(False)
        self.recording = False
        self.pixel_center = None
        self.pixel_button.blockSignals(True)
        self.pixel_button.setChecked(False)
        self.pixel_button.blockSignals(False)
        self.pixel_button.setText("1:1")
        self.pixel_button.setEnabled(False)
        self.undo_steps.clear()
        self.redo_steps.clear()
        self.sync_history()
        self.original = self.thumbnail = self.project = self.saved_settings = None
        self.alpha = self.source_path = self.project_revision = None
        self.page = ImagePage("编辑器")
        self.info.setText("")
        self.version_button.hide()
        self.autosave.hide()
        self.project_button.setText("保存项目")
        self.info.setToolTip("")
        self.info_button.hide()
        self.ratio_button.setEnabled(False)
        self.ratio_button.setText("宽高比")
        self.full_thumbnail = self.frame = self.ratio = None
        for preview in self.previews:
            preview.source = None
            preview.clear()
        self.before.setText("打开图片  ·  Ctrl+O\n也可拖入图片或按 Ctrl+V 粘贴")
        self.reset()
        self.caption.setText("处理结果")
        for button in (self.hist_button, self.lens_button, self.project_button, self.save_button, self.compare_button):
            button.setEnabled(False)

    def remove_item(self, path):
        folder = path.is_dir()
        kind = "文件夹" if folder else "项目"
        title = path.name if folder else path.stem
        note = "文件夹内的所有子目录和文件都会一起移入回收站。" if folder else "仅移入此项目文件。"
        message = f"将{kind}“{title}”移入回收站？\n{note}\n可在回收站中还原。"
        if not ask(self, "删除" + kind, message, "移入回收站", danger=True):
            return

        def affected(page):
            return ((page.folder is not None and page.folder.is_relative_to(path)) or
                    (isinstance(page, ImagePage) and page.path is not None and page.path.is_relative_to(path)))

        if affected(self.page) and not self.confirm_switch():
            return
        try:
            if folder:
                self.folder_menu.prepare_move(path)
            self.store.move_to_trash(path)
        except (OSError, ValueError) as error:
            notice(self, "删除失败", str(error))
            return
        self.folder_menu.close_labels()
        self.set_history([page for page in self.history if not affected(page)])
        self.browser.history = [page for page in self.browser.history if not affected(page)]
        if affected(self.page):
            self.clear_image()
        if self.browser.isVisible():
            if affected(self.browser.current_page()):
                parent = path.parent if path.parent != self.store.root else None
                self.browser.display(FolderPage(parent))
            else:
                self.browser.reload_page()
        self.folder_menu.populate()

    def folder_moved(self, source, target):
        pages = [*self.history, self.page, *self.browser.history]
        for page in pages:
            if page.folder and page.folder.is_relative_to(source):
                page.folder = target / page.folder.relative_to(source)
            if isinstance(page, ImagePage) and page.project and page.path.is_relative_to(source):
                page.path = target / page.path.relative_to(source)
            if isinstance(page, ImagePage) and page.folder and page.folder.is_relative_to(self.store.archive):
                page.folder = None
        if self.project:
            self.project = self.page.path
            self.page.folder = self.project_folder(self.project)
        if self.original is not None:
            self.update_info()
        if self.browser.folder and self.browser.folder.is_relative_to(source):
            self.browser.folder = target / self.browser.folder.relative_to(source)
        if self.browser.isVisible() and self.browser.rename_edit is None:
            self.browser.reload_page()

    def settings(self):
        space = self.space.checkedButton().text()
        return {"version": 1, "space": space, "mode": self.mode.checkedId(), "ratio": self.ratio,
                "enhance": self.enhance.isChecked(),
                "grid_output": self.grid_output.isChecked(),
                "values": [s.value() for s in self.sliders],
                "checks": [b.isChecked() for b in self.checks[:len(SPACES[space])]],
                "channel": self.channel.checkedId()}

    def apply_settings(self, settings, *, refresh=True):
        was_recording = self.recording
        self.recording = False
        self.set_ratio(settings.get("ratio"))
        self.enhance.setChecked(settings.get("enhance", False))
        self.grid_output.setChecked(settings.get("grid_output", False))
        self.space.button(list(SPACES).index(settings["space"])).click()
        self.mode.button(settings["mode"]).click()
        self.channel.button(settings["channel"]).setChecked(True)
        for button, checked in zip(self.checks, settings["checks"]):
            button.setChecked(checked)
        for slider, value in zip(self.sliders, settings["values"]):
            slider.setValue(value)
        self.recording = was_recording
        self.record_edit()
        if refresh:
            self.refresh()

    def reuse_settings(self, path):
        if self.original is None:
            notice(self, "应用到当前图片", "请先在编辑器中打开或粘贴一张图片。")
            return False
        try:
            settings = self.store.load_settings(path)
        except (OSError, ValueError) as error:
            notice(self, "读取参数失败", str(error))
            return False
        dialog = Sheet(self, "应用参数")
        form = dialog.content
        from project_browser import parameter_text
        summary, mode = parameter_text(settings)
        form.addWidget(qt.QLabel(summary + "\n" + mode))
        include = qt.QCheckBox("同时应用颜色空间、模式和通道")
        form.addWidget(include)
        dialog.buttons("应用", default=True)
        accepted = dialog.exec_()
        full = include.isChecked()
        dialog.deleteLater()
        if not accepted:
            return False
        if not full:
            settings = dict(self.settings(), values=settings["values"], enhance=settings.get("enhance", False))
        else:
            settings["ratio"] = self.ratio
        self.apply_settings(settings)
        return True

    def save_as(self, folder=None, *, source=None):
        try:
            folders = list(self.store.all_folders())
        except OSError as error:
            notice(self, "读取文件夹失败", str(error))
            return False
        name = self.image_name if source is None else source.stem[:61] + " 副本"
        if source is not None:
            folder = source.parent
        elif self.project or self.page.folder:
            folder = folder or self.page.folder or self.project.parent
        dialog = SaveProject(self, folders, name, folder, source=source)
        accepted = dialog.exec_() == qt.QDialog.Accepted
        dialog.deleteLater()
        return accepted

    def save_project(self):
        if self.project is None and self.page.folder:
            folder = self.page.folder
            try:
                name = available_name(folder, self.image_name)
                path = folder / (valid_name(name) + ".cproj")
                return self.write_project(path, replace=False)
            except (OSError, ValueError) as error:
                notice(self, "保存项目失败", str(error))
                return False
        if self.project is None or self.project_folder(self.project) is None:
            return self.save_as()
        if self.store.revision(self.project) != self.project_revision:
            if not ask(self, "项目已变化", "磁盘上的项目已修改或移走，另存为新版本？"):
                return False
            return self.save_as()
        return self.write_project(self.project, replace=True)

    def write_project(self, path, replace):
        settings = self.settings()
        try:
            original, alpha = self.original, self.alpha
            revision = self.project_revision if replace else None
            result = self.preview_queue.saved_preview(self.thumbnail, settings)
            reuse_original = replace and path == self.project
            if not run_task(self, "正在保存项目", lambda task: self.store.save(
                    path, original, result, settings, replace=replace, alpha=alpha,
                    task=task, revision=revision, reuse_original=reuse_original)):
                return False
        except FileExistsError as error:
            raise ValueError("此文件夹中已有同名项目，请换一个名称。") from error
        except (OSError, MemoryError, ValueError) as error:
            notice(self, "保存项目失败", str(error))
            return False
        self.project = path
        self.project_revision = self.store.revision(path)
        self.page.path = path
        self.page.project = True
        self.page.folder = self.project_folder(path)
        self.page.name = path.stem
        self.page.clipboard = None
        self.saved_settings = settings
        self.image_name = path.stem
        self.update_info()
        self.caption.setText("项目已保存")
        self.caption.setToolTip(str(path))
        return True

    def confirm_switch(self, *, replacing=False, check_format=None):
        if getattr(qt.QApplication.instance(), "file_task", None):
            return False
        if self.original is None or self.settings() == self.saved_settings:
            return check_format is None or check_format()
        if self.page.folder and self.autosave.isChecked():
            return (check_format is None or check_format()) and self.save_project()
        box = Sheet(self, "保存项目")
        box.message("当前编辑尚未保存，是否保存项目？")
        row = box.buttons("保存项目", default=True)
        discard = qt.QPushButton("放弃更改")
        discard.setObjectName("primary")
        discard.clicked.connect(lambda: box.done(2))
        row.insertWidget(2, discard)
        choice = box.exec_()
        box.deleteLater()
        if choice not in (2, qt.QDialog.Accepted) or (check_format is not None and not check_format()):
            return False
        if choice == 2:
            # 替换图片只在读取成功后由 install_image 清空编辑与历史。
            if replacing:
                return True
            self.apply_settings(self.saved_settings)
            self.undo_steps.clear()
            self.redo_steps.clear()
            self.last_edit = self.saved_settings
            self.sync_history()
            return True
        return self.save_project()

    def closeEvent(self, event):
        if not self.confirm_switch():
            event.ignore()
            return
        super().closeEvent(event)

    def project_folder(self, path):
        if path.is_relative_to(self.store.archive) or path.is_relative_to(self.store.trash):
            return None
        return path.parent

    def open_project(self, path, *, record=True):
        if record and not self.confirm_switch(replacing=True):
            return False
        try:
            result = []
            revision = self.store.revision(path)
            def load(task):
                image, settings = self.store.load(path)
                if not task.isInterruptionRequested():
                    result.append((prepare_image(image), settings))

            if not run_task(self, "正在打开项目", load):
                return False
            if revision != self.store.revision(path):
                raise ValueError("项目在读取期间发生变化，请重新打开。")
            prepared, settings = result[0]
        except (OSError, ValueError, MemoryError) as error:
            notice(self, "打开项目失败", str(error))
            return False
        self.install_image(prepared, path.stem, path, settings, record=record, revision=revision)
        return True

    def open_image(self, *, folder=None):
        if self.browser.isVisible():
            folder = self.browser.folder if not self.browser.archived else None
        path, _ = qt.QFileDialog.getOpenFileName(self, "打开图片", "", "图片 (*.png *.jpg *.jpeg *.bmp *.tif *.tiff *.webp)")
        if not path or not self.load_file(path, folder=folder if self.browser.isVisible() else folder or self.page.folder):
            return False
        if self.browser.isVisible():
            self.set_history([*self.browser.history, self.browser.current_page()])
            self.show_editor()
        return True

    def paste_image(self):
        mime = qt.QApplication.clipboard().mimeData()
        if mime and mime.hasImage():
            image = mime.imageData()
            if isinstance(image, gui.QPixmap):
                image = image.toImage()
            if isinstance(image, gui.QImage) and not image.isNull():
                rgb = image.convertToFormat(gui.QImage.Format_RGBA8888 if image.hasAlphaChannel() else gui.QImage.Format_RGB888)
                if rgb.isNull():
                    notice(self, "粘贴失败", "图片过大，无法转换。")
                    return
                # Qt 每行末尾可能有对齐字节，按实际行宽读取。
                buffer = rgb.constBits().asstring(rgb.byteCount())
                mode = "RGBA" if image.hasAlphaChannel() else "RGB"
                self.load_rgb(Image.frombytes(mode, (rgb.width(), rgb.height()),
                                              buffer, "raw", mode, rgb.bytesPerLine()),
                              "剪贴板图片")
                return
        if mime and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile() and Path(url.toLocalFile()).is_file():
                    self.load_file(url.toLocalFile(), folder=self.page.folder)
                    return
        notice(self, "粘贴图片", "请先复制图片、截图或本地图片文件。")

    def confirm_format(self, image):
        if (getattr(image, "n_frames", 1) > 1 or image.mode in ("I", "F")
                or image.mode.startswith("I;16")):
            return ask(self, "导入图片", "仅处理首帧，按 8 位通道转换。继续？")
        return True

    def load_file(self, path, *, record=True, folder=None):
        path = Path(path)
        result = []
        try:
            with Image.open(path) as image:
                if record:
                    if not self.confirm_switch(replacing=True, check_format=lambda: self.confirm_format(image)):
                        return False
                elif not self.confirm_format(image):
                    return False
                if not run_task(self, "正在读取图片",
                                lambda task: result.append(prepare_image(self.decode_image(image)))):
                    return False
                prepared = result[0]
        except (OSError, ValueError, MemoryError, Image.DecompressionBombError, ImageCms.PyCMSError) as error:
            notice(self, "读取失败", str(error))
            return False
        self.install_image(prepared, path.stem, source=path, record=record, folder=folder)
        return True

    decode_image = staticmethod(decode_image)

    def update_info(self):
        self.version_button.setVisible(self.project is not None)
        self.autosave.setVisible(bool(self.page.folder))
        self.update_save_status()
        height, width = self.original.shape[:2]
        name = self.image_name
        if self.project or self.page.folder:
            folder = self.project.parent if self.project else self.page.folder
            if folder.is_relative_to(self.store.archive):
                name = "已归档 / " + self.store.label(folder).split(" / ", 1)[-1] + " / " + name
            else:
                name = self.store.label(folder) + " / " + name
        ph, pw = self.thumbnail.shape[:2]
        status = "原尺寸 1:1" if self.pixel_center is not None else f"预览 {pw} × {ph}"
        details = f"{name}\n原图 {width} × {height}   ·   {status}"
        if self.ratio:
            h, w = self.frame.shape[:2]
            details += f"\n画幅 {self.ratio}   ·   输出 {w} × {h}"
        path = self.project or self.source_path
        if path:
            details += "\n" + str(path)
        self.info.setText(self.image_name)
        self.info.setToolTip(details)
        self.info_button.setToolTip(details)
        self.info_button.show()

    def load_rgb(self, rgb, name):
        if not self.confirm_switch(replacing=True):
            return False
        self.set_image(rgb, Path(name).stem, folder=self.page.folder)
        return True

    def set_image(self, rgb, name, project=None, settings=None, *, source=None, record=True, folder=None):
        self.install_image(prepare_image(rgb), name, project, settings,
                           source=source, record=record, folder=folder)

    def install_image(self, prepared, name, project=None, settings=None, *, source=None,
                      record=True, folder=None, revision=None):
        if record:
            self.set_history([*self.history, self.page])
        original, alpha, thumbnail = prepared
        self.preview_queue.clear()
        self.settle_timer.stop()
        self.alpha = alpha
        for preview in self.previews:
            preview.source = None
            preview.original = None
        self.recording = False
        self.undo_steps.clear()
        self.redo_steps.clear()
        self.sync_history()
        self.pixel_center = None
        self.pixel_button.blockSignals(True)
        self.pixel_button.setChecked(False)
        self.pixel_button.setText("1:1")
        self.pixel_button.blockSignals(False)
        self.pixel_button.setEnabled(True)
        self.original = original
        self.full_thumbnail = thumbnail
        self.ratio_button.setEnabled(True)
        self.project = project
        self.project_revision = revision
        if project and revision is None:
            self.project_revision = self.store.revision(project)
        self.source_path = source
        if project is not None:
            folder = self.project_folder(project)
        self.page = ImagePage(name, project or source, project is not None, folder=folder)
        if self.page.path is None:
            self.page.clipboard = with_alpha(original, self.alpha)
        self.image_name = name
        self.hist_button.setEnabled(True)
        self.lens_button.setEnabled(True)
        self.split_button.setChecked(False)
        self.after.divider = 0.5
        self.reset()
        if settings:
            self.apply_settings(settings, refresh=False)
        self.saved_settings = self.settings()
        self.last_edit = self.saved_settings
        self.recording = True
        self.refresh()
        self.project_button.setEnabled(True)
        self.save_button.setEnabled(True)
        self.compare_button.setEnabled(True)

    def save(self):
        filename = "处理结果.png"
        if self.page.folder:
            name = available_name(self.page.folder, self.image_name, ".png")
            filename = str(self.page.folder / (name + ".png"))
        formats = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".bmp": "BMP"}
        chosen, selected = qt.QFileDialog.getSaveFileName(
            self, self.save_button.text() + "（仅导出图片）", filename,
            "PNG (*.png);;JPEG (*.jpg);;BMP (*.bmp)", options=qt.QFileDialog.DontConfirmOverwrite)
        if not chosen:
            return
        path = Path(chosen)
        if not path.suffix:
            path = path.with_suffix({"PNG": ".png", "JPEG": ".jpg", "BMP": ".bmp"}.get(selected.split(" ")[0], ".png"))
        fmt = formats.get(path.suffix.lower())
        if not fmt:
            notice(self, "导出失败", "请使用 PNG、JPG、JPEG 或 BMP 后缀。")
            return
        if selected and not selected.startswith(fmt):
            if not ask(self, "格式确认", f"按文件后缀导出为 {fmt}？"):
                return
        revision = self.store.revision(path)
        if path.exists():
            original = self.source_path and path.resolve() == self.source_path.resolve()
            note = "将覆盖原图！" if original else "文件已存在。"
            if not ask(self, "确认覆盖", f"{note}\n{path}\n确认替换？", "替换", danger=True):
                return
        if self.alpha is not None and fmt != "PNG":
            if not ask(self, "透明图片", "此格式将透明区域合成到白色背景。继续？"):
                return
        original, settings = self.frame, self.settings()
        alpha = crop_frame(self.alpha, self.ratio) if self.alpha is not None else None
        try:
            if not run_task(self, "正在导出图片", lambda task: export_image(
                    task, path, fmt, original, alpha, settings, revision)):
                self.caption.setText("已取消导出")
                return
        except (OSError, ValueError, MemoryError) as error:
            notice(self, "导出失败", str(error))
            return
        self.caption.setText("图片已导出 · " + path.name)
        self.caption.setToolTip(str(path))


def window_icon(name):
    image = icon_canvas(20)
    painter = gui.QPainter(image)
    painter.setRenderHint(gui.QPainter.Antialiasing)
    painter.setPen(gui.QPen(gui.QColor("#292b33"), 1.5, Qt.SolidLine, Qt.RoundCap))
    if name == "app":
        painter.setPen(Qt.NoPen)
        for x, y, color in [(7, 2, "#ef7460"), (2, 10, "#589eba"), (12, 10, "#f0b34c")]:
            painter.setBrush(gui.QColor(color))
            painter.drawEllipse(x, y, 8, 8)
    elif name == "more":
        painter.setPen(gui.QPen(gui.QColor("#292b33"), 2.6, Qt.SolidLine, Qt.RoundCap))
        for x in (4, 10, 16):
            painter.drawPoint(x, 10)
    elif name == "minimize":
        painter.drawLine(4, 10, 16, 10)
    elif name == "maximize":
        painter.drawRoundedRect(4, 4, 12, 12, 1.5, 1.5)
    elif name == "restore":
        painter.drawRoundedRect(3, 7, 10, 10, 1, 1)
        painter.drawPolyline(gui.QPolygon([core.QPoint(x, y) for x, y in
                                          [(7, 4), (7, 3), (17, 3), (17, 13), (16, 13)]]))
    elif name == "close":
        painter.drawLine(4, 4, 16, 16)
        painter.drawLine(16, 4, 4, 16)
    painter.end()
    return gui.QIcon(image)


class TitleBar(qt.QWidget):
    """标题栏随编辑器和项目库切换导航及缩放控件。"""
    def __init__(self, window):
        super().__init__(window)
        self.setFixedHeight(46)
        self.setStyleSheet(STYLE + TITLE_STYLE)
        row = qt.QHBoxLayout(self)
        row.setContentsMargins(12, 0, 6, 1)
        row.setSpacing(6)
        studio = window.studio
        logo = qt.QLabel()
        logo.setPixmap(window.windowIcon().pixmap(20, 20))
        row.addWidget(logo)
        row.addSpacing(4)
        self.navigation = qt.QStackedWidget()
        self.zoom = qt.QStackedWidget()
        for page in (studio, studio.browser):
            self.navigation.addWidget(page.navigation)
            self.zoom.addWidget(page.page_zoom)
            page.navigation.feedback.setParent(window)
            studio.pages.currentChanged.connect(page.navigation.feedback.hide)
        self.navigation.setFixedSize(self.navigation.sizeHint())
        self.zoom.setFixedSize(self.zoom.sizeHint())
        studio.pages.currentChanged.connect(self.navigation.setCurrentIndex)
        studio.pages.currentChanged.connect(self.zoom.setCurrentIndex)
        row.addWidget(self.navigation, 0, Qt.AlignVCenter)
        row.addSpacing(6)
        title = qt.QLabel(window.windowTitle())
        title.setStyleSheet("font-size:16px;color:#20222a;")
        row.addWidget(title)
        row.addStretch()
        row.addWidget(self.zoom, 0, Qt.AlignVCenter)
        self.more = self.button("more", "更多操作")
        menu = PopupMenu(self.more)
        menu.addAction("打开图片", studio.open_button.click)
        menu.addAction("项目库", studio.folder_button.click)
        menu.addSeparator()
        menu.addAction("适配窗口", window.fit_window)
        menu.addAction("恢复 100% 缩放", studio.page_zoom.reset.click)
        self.more.setMenu(menu)
        self.more.setPopupMode(qt.QToolButton.InstantPopup)
        row.addWidget(self.more)
        row.addSpacing(6)
        for name, text, action in [("minimize", "最小化", window.showMinimized),
                                   ("maximize", "最大化", self.toggle_maximize),
                                   ("close", "关闭", window.close)]:
            button = self.button(name, text)
            button.setFixedWidth(40)
            button.clicked.connect(action)
            row.addWidget(button)
            if name == "maximize":
                self.maximize = button

    def button(self, name, text):
        button = qt.QToolButton(self)
        button.setObjectName(name)
        button.setIcon(window_icon(name))
        button.setIconSize(core.QSize(18, 18))
        button.setFixedSize(32, 32)
        button.setToolTip(text)
        button.setAccessibleName(text)
        button.setCursor(Qt.PointingHandCursor)
        button.setFocusPolicy(Qt.NoFocus)
        return button

    def toggle_maximize(self):
        window = self.window()
        if window.isMaximized():
            window.showNormal()
        else:
            window.showMaximized()

    def sync_state(self):
        maximized = self.window().isMaximized()
        self.maximize.setIcon(window_icon("restore" if maximized else "maximize"))
        text = "还原" if maximized else "最大化"
        self.maximize.setToolTip(text)
        self.maximize.setAccessibleName(text)

    def paintEvent(self, event):
        painter = gui.QPainter(self)
        painter.fillRect(self.rect(), gui.QColor("#fafafa"))
        painter.fillRect(0, self.height() - 1, self.width(), 1, gui.QColor("#e5e6ea"))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.window().windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.toggle_maximize()


class StudioWindow(qt.QWidget):
    """缩放整个工作区，并按可用的逻辑尺寸重新排版。"""
    def __init__(self, project_root=None):
        super().__init__()
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setAcceptDrops(True)
        self.scroll = qt.QScrollArea()
        self.scroll.setFrameShape(qt.QFrame.NoFrame)
        self.scroll.setWidgetResizable(False)
        self.scroll.viewport().setMouseTracking(True)
        self.studio = Studio(project_root)
        self.studio.page_view = self
        self.setWindowTitle(self.studio.windowTitle())
        self.setWindowIcon(window_icon("app"))
        self.title_bar = TitleBar(self)
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.title_bar)
        layout.addWidget(self.scroll, 1)
        self.scroll.setWidget(self.studio)
        # 标题栏已接管导航和缩放按钮，工作区与面板内容分别记录原始尺寸。
        self.studio.metrics = LayoutMetrics(self.studio)
        self.studio.panel_metrics = LayoutMetrics(self.studio.panel_scroll.widget())
        qt.QApplication.instance().installEventFilter(self)
        self.studio.page_zoom.changed.connect(self.layout_page)
        self.scroll.horizontalScrollBar().valueChanged.connect(self.studio.reposition_reset_menu)
        self.scroll.verticalScrollBar().valueChanged.connect(self.studio.reposition_reset_menu)
        self.offsets = {}
        self.current_page = self.studio.editor
        self.studio.pages.currentChanged.connect(self.restore_scroll)
        for control in (self.studio.page_zoom, self.studio.browser.page_zoom):
            control.fit_button.clicked.connect(self.fit_window)
        for key, change in [("Ctrl+-", -10), ("Ctrl+=", 10), ("Ctrl++", 10), ("Ctrl+0", 0)]:
            shortcut = qt.QShortcut(gui.QKeySequence(key), self)
            shortcut.activated.connect(lambda step=change: self.studio.page_zoom.step(step))
        self.setMinimumSize(640, 380)
        self.resize(core.QSize(1270, 760).boundedTo(self.screen().availableGeometry().size()))
        self.layout().activate()
        self.layout_page()
        self.fit_window()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == core.QEvent.WindowStateChange and hasattr(self, "title_bar"):
            self.title_bar.sync_state()
            self.layout_page()
        if event.type() == core.QEvent.ActivationChange and not self.isActiveWindow() and hasattr(self, "studio"):
            if self.studio.results.currentIndex() == 2:
                self.studio.compare_button.setDown(False)
                self.studio.end_compare()

    def nativeEvent(self, event_type, message):
        # 无边框窗口在 Windows 上仍使用系统的边缘和角落缩放。
        if event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0084 and not self.isMaximized() and not self.isFullScreen():
                hit = self.resize_edge(msg)
                if hit:
                    return True, hit
        return super().nativeEvent(event_type, message)

    def resize_edge(self, msg):
        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(msg.hWnd, ctypes.byref(rect))
        x = ctypes.c_short(msg.lParam & 0xffff).value
        y = ctypes.c_short(msg.lParam >> 16).value
        margin = round(5 * self.devicePixelRatioF())
        # WM_NCHITTEST 的返回值按窗口的上、中、下三行排列。
        col = 0 if x < rect.left + margin else 2 if x >= rect.right - margin else 1
        row = 0 if y < rect.top + margin else 2 if y >= rect.bottom - margin else 1
        return ((13, 12, 14), (10, 0, 11), (16, 15, 17))[row][col]

    def keyPressEvent(self, event):
        if (event.key() == Qt.Key_Space and self.studio.editor.isVisible() and
                not isinstance(self.studio.focusWidget(), (qt.QAbstractButton, qt.QLineEdit, qt.QSpinBox))):
            self.studio.compare_original()
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key_Space and self.studio.results.currentIndex() == 2:
            self.studio.end_compare()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and event.mimeData().urls()[0].isLocalFile():
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            browser = self.studio.browser
            folder = self.studio.page.folder
            if browser.isVisible():
                folder = browser.folder if not browser.archived else None
            if self.studio.load_file(event.mimeData().urls()[0].toLocalFile(), folder=folder):
                if browser.isVisible():
                    self.studio.set_history([*browser.history, browser.current_page()])
                self.studio.show_editor()
                event.acceptProposedAction()

    def fit_window(self):
        size = self.scroll.maximumViewportSize()
        base = self.studio.BASE_SIZE
        scale = min(size.width() / base.width(), size.height() / base.height(), 1.0)
        self.studio.page_zoom.slider.setValue(int(scale * 100))
        self.scroll.horizontalScrollBar().setValue(0)
        self.scroll.verticalScrollBar().setValue(0)

    def restore_scroll(self):
        horizontal, vertical = self.scroll.horizontalScrollBar(), self.scroll.verticalScrollBar()
        self.offsets[self.current_page] = (horizontal.value(), vertical.value())
        self.current_page = self.studio.pages.currentWidget()
        x, y = self.offsets.get(self.current_page, (0, 0))
        horizontal.setValue(x)
        vertical.setValue(y)

    def layout_page(self):
        if not hasattr(self, "title_bar") or self.scroll.widget() is None:
            return
        studio = self.studio
        scale = studio.page_zoom.slider.value() / 100
        changed = studio.scale != scale
        studio.set_page_scale(scale)
        size = self.scroll.maximumViewportSize()
        menu = studio.folder_menu
        docked = (self.isMaximized() or self.isFullScreen()) and size.width() >= studio.px(1060)
        menu.set_docked(docked)
        minimum = studio.minimumSize()
        bar = self.style().pixelMetric(qt.QStyle.PM_ScrollBarExtent)
        if minimum.width() > size.width():
            size.setHeight(size.height() - bar)
        if minimum.height() > size.height():
            size.setWidth(size.width() - bar)
        studio.resize(size.expandedTo(minimum))
        studio.layout().activate()
        if studio.panel.parentWidget() is studio.editor:
            studio.resize_dock()
        else:
            studio.update_headers()
        menu.update_size()
        studio.reposition_reset_menu()
        if changed and studio.pixel_center is not None:
            studio.schedule()

    def moveEvent(self, event):
        super().moveEvent(event)
        if hasattr(self, "studio"):
            self.studio.reposition_reset_menu()

    def eventFilter(self, obj, event):
        # 进度框延时出现前，主窗口和独立面板也要阻止重复输入。
        if event.type() == core.QEvent.Shortcut and getattr(qt.QApplication.instance(), "file_task", None):
            if isinstance(obj, qt.QShortcut) and isinstance(obj.parent(), qt.QWidget):
                if obj.parent().window() in (self, self.studio.toolbox):
                    return True
        if (event.type() in (core.QEvent.ShortcutOverride, core.QEvent.KeyPress, core.QEvent.KeyRelease,
                             core.QEvent.MouseButtonPress, core.QEvent.MouseButtonRelease,
                             core.QEvent.MouseButtonDblClick, core.QEvent.Wheel, core.QEvent.Drop,
                             core.QEvent.ContextMenu, core.QEvent.Close)
                and getattr(qt.QApplication.instance(), "file_task", None) and isinstance(obj, qt.QWidget)
                and obj.window() in (self, self.studio.toolbox, self.studio.histogram)):
            event.ignore()
            return True
        # 在滑杆、内层滚动区和放大镜处理滚轮之前识别整页缩放。
        if (event.type() == core.QEvent.Wheel and event.modifiers() & Qt.ControlModifier
                and event.angleDelta().y() and isinstance(obj, qt.QWidget) and obj.window() is self):
            point = self.scroll.viewport().mapFromGlobal(event.globalPos())
            old_scale = self.studio.scale
            horizontal, vertical = self.scroll.horizontalScrollBar(), self.scroll.verticalScrollBar()
            anchor = point + core.QPoint(horizontal.value(), vertical.value())
            self.studio.page_zoom.step(10 if event.angleDelta().y() > 0 else -10)
            offset = anchor * (self.studio.scale / old_scale) - point
            horizontal.setValue(offset.x())
            vertical.setValue(offset.y())
            event.accept()
            return True
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "title_bar"):
            self.layout().activate()
            self.layout_page()

    def closeEvent(self, event):
        if not self.studio.confirm_switch():
            event.ignore()
            return
        self.studio.timer.stop()
        self.studio.settle_timer.stop()
        self.studio.preview_queue.clear()
        self.studio.toolbox.hide()
        self.studio.histogram.hide()
        super().closeEvent(event)


if __name__ == "__main__":
    qt.QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    qt.QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = qt.QApplication(sys.argv)
    window = StudioWindow()
    window.show()
    exit_code = app.exec_()
    core.QThreadPool.globalInstance().waitForDone()
    sys.exit(exit_code)
