"""彩色图像处理系统。运行 python main.py。"""
import sys
import ctypes
from ctypes import wintypes
import os
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, ImageCms
from io import BytesIO
from PyQt5 import QtCore as core, QtGui as gui, QtWidgets as qt

from colors import SPACES, pixels, split, process_rgb
from navigation import FolderPage, ImagePage, Navigation, PageZoom, PopupMenu, recent_pages
from project_browser import Browser, FolderFlyout, SaveProject, Sheet, ask, notice, new_folder
from project_store import ProjectStore, available_name, valid_name, RATIOS, crop_frame

Qt = core.Qt
STYLE = """
QWidget {background:#fafafa;color:#24262e;font:14px 'Microsoft YaHei';}
QFrame#card, QFrame#card QLabel, QSlider, QWidget#channels, QWidget#page {background:#fafafa;}
QFrame#card {border:0;}
QLabel#grip {color:#30323b;font-size:15px;font-weight:bold;padding:6px 0;}
QLabel#grip:hover {color:#d34a36;}
QLabel#heading {font-size:14px;font-weight:normal;color:#252731;}
QLabel#hint {color:#747989;font-size:13px;}
QLabel#file {color:#393d48;font-size:14px;padding:0 4px;}
QFrame#card QLabel#photo {background:#f2f3f5;color:#717684;border:1px solid #eaebee;border-radius:8px;}
QPushButton {background:#fcfcfd;border:1px solid #e2e3e7;border-radius:16px;padding:5px 14px;}
QPushButton:hover {background:#edeff2;border-color:#d8dadd;}
QPushButton:pressed {background:#e7e8ec;}
QPushButton#open {font:20px Arial;padding:0;border-radius:14px;}
QPushButton#choice {border-radius:16px;padding:6px 1px;font-size:13px;background:white;border-color:#e2e3e8;}
QPushButton#view {border-radius:14px;padding:5px 5px;font-size:13px;}
QPushButton#choice:hover {background:#f1f1f4;}
QPushButton#step {padding:0;font-size:18px;border-radius:14px;background:transparent;border-color:#e2e3e7;}
QPushButton#step:hover {background:#eeeff2;}
QPushButton#step:pressed {background:#ffebe7;color:#d13d2a;}
QFrame#segments {background:#f1f2f4;border-radius:15px;}
QPushButton#segment {background:transparent;border:1px solid transparent;color:#626977;border-radius:12px;padding:5px 0;font-size:13px;}
QPushButton#segment:hover {background:#e2e4e9;}
QPushButton#segment:checked {background:#ffffff;color:#d13d2a;border-color:#f5d9d3;}
QPushButton#choice:checked {background:#ffede9;border-color:#ffd6cf;color:#c93f2c;}
QPushButton:checked, QPushButton#choice:checked {background:#ffede9;border-color:#ffd6cf;color:#c93f2c;}
QPushButton#reset {border-radius:14px;padding:4px 12px;font-size:13px;}
QPushButton#reset::menu-indicator {width:0;}
QPushButton#rail {background:transparent;border:1px solid transparent;border-radius:17px;padding:0;}
QPushButton#rail:hover {background:#eeeff2;border-color:#e3e4e8;}
QPushButton#rail:checked {background:#ffede9;border-color:#ffd6cf;}
QPushButton#imageInfo {background:transparent;border:none;border-radius:14px;padding:0;}
QPushButton#imageInfo:hover {background:#eceef2;}
QPushButton#imageInfo:pressed {background:#e1e4ea;}
QPushButton#imageInfo:focus {border:1px solid #aeb5c2;}
QPushButton#windowButton {background:transparent;border:0;border-radius:13px;padding:0;color:#676d7a;font:19px Arial;}
QPushButton#windowButton:hover {background:#edeff3;color:#c34b39;}
QPushButton#windowButton:pressed {background:#ffe6e0;}
QPushButton#panelAction {background:transparent;border:1px solid transparent;border-radius:14px;padding:0;}
QPushButton#panelAction:hover {background:#e9ecf1;}
QPushButton#panelAction:pressed {background:#ffe9e4;}
QPushButton#panelAction:focus {border-color:#adb4c1;}
QLineEdit, QComboBox {background:white;border:1px solid #dedfe4;border-radius:16px;padding:6px 12px;}
QLineEdit:focus {border-color:#f27865;}
QMenu {background:#ffffff;border:1px solid #e3e4e8;border-radius:12px;padding:6px;}
QMenu::item {padding:8px 26px 8px 14px;border-radius:8px;}
QMenu::item:selected {background:#eff0f3;color:#24262e;}
QMenu::separator {height:1px;background:#e4e5e9;margin:4px;}
QSpinBox {background:white;border:1px solid #e0e1e6;border-radius:15px;padding:3px;}
QSpinBox:focus {border-color:#f27865;}
QPushButton#primary {background:#ffede9;color:#bc3827;border-color:#f9cfc6;}
QPushButton#primary:hover {background:#ffdfd8;border-color:#f5b2a6;}
QPushButton:disabled {background:#f3f3f5;color:#9b9da7;border-color:#e7e7eb;}
QWidget#editorTools QPushButton {border-radius:16px;padding:0 14px;font-size:14px;}
QWidget#editorTools QPushButton#history {padding:0;font-size:20px;}
QWidget#editorTools QPushButton#primary:disabled {background:#fff3f0;color:#b78279;border-color:#f4dcd7;}
QSlider::groove:horizontal {background:#dedfe5;height:4px;border-radius:2px;}
QSlider::sub-page:horizontal {background:#ed7966;border-radius:2px;}
QSlider::handle:horizontal {background:white;border:1px solid #a5a9b3;width:14px;margin:-6px 0;border-radius:7px;}
QFrame#separator {background:#e1e2e7;max-height:1px;}
"""


def tool_icon(name):
    icon = gui.QIcon()
    for state, color in [(gui.QIcon.Off, "#585e6b"), (gui.QIcon.On, "#d64b36")]:
        image = gui.QPixmap(18, 18)
        image.fill(Qt.transparent)
        painter = gui.QPainter(image)
        painter.setRenderHint(gui.QPainter.Antialiasing)
        painter.setPen(gui.QPen(gui.QColor(color), 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if name == "editor":
            painter.drawRoundedRect(2, 4, 12, 12, 3, 3)
            painter.drawLine(7, 11, 15, 3)
            painter.drawLine(7, 11, 10, 11)
            painter.drawLine(10, 11, 17, 4)
        elif name == "folder":
            painter.drawPolyline(gui.QPolygon([core.QPoint(x, y) for x, y in
                                 [(2, 14), (2, 3), (7, 3), (9, 5), (16, 5), (16, 14), (2, 14)]]))
        elif name == "down":
            painter.drawLine(4, 7, 9, 12)
            painter.drawLine(9, 12, 14, 7)
        elif name == "right":
            painter.drawLine(7, 4, 12, 9)
            painter.drawLine(12, 9, 7, 14)
        elif name == "histogram":
            for x, y in [(3, 9), (7, 4), (11, 7), (15, 2)]:
                painter.drawLine(x, y, x, 15)
        elif name == "split":
            painter.drawRoundedRect(2, 3, 14, 12, 2, 2)
            painter.drawLine(9, 1, 9, 17)
        else:
            painter.drawEllipse(2, 2, 10, 10)
            painter.drawLine(11, 11, 16, 16)
        painter.end()
        icon.addPixmap(image, gui.QIcon.Normal, state)
    return icon


def label(text, style=""):
    widget = qt.QLabel(text)
    widget.setObjectName(style)
    return widget


def card():
    panel = qt.QFrame()
    panel.setObjectName("card")
    layout = qt.QVBoxLayout(panel)
    layout.setContentsMargins(8, 6, 8, 8)
    layout.setSpacing(6)
    return panel, layout


class ImageInfoButton(qt.QPushButton):
    def __init__(self):
        super().__init__()
        self.setObjectName("imageInfo")
        self.setFixedSize(28, 28)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("原图信息")

    def paintEvent(self, event):
        super().paintEvent(event)
        # 使用当前画布的缩放比例绘制线条，避免放大位图时出现模糊。
        painter = gui.QPainter(self)
        painter.setRenderHint(gui.QPainter.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        color = gui.QColor("#585e6b")
        painter.setPen(gui.QPen(color, 1.55, Qt.SolidLine, Qt.RoundCap))
        painter.drawEllipse(core.QPointF(), 7.5, 7.5)
        painter.drawLine(core.QPointF(0, -0.4), core.QPointF(0, 3.6))
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(core.QPointF(0, -3.35), 1.1, 1.1)


class PanelActionButton(qt.QPushButton):
    def __init__(self):
        super().__init__()
        self.setObjectName("panelAction")
        self.setFixedSize(28, 28)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.symbol = None

    def set_symbol(self, symbol, description):
        if self.symbol != symbol:
            self.symbol = symbol
            self.setToolTip(description)
            self.setAccessibleName(description)
            self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = gui.QPainter(self)
        painter.setRenderHint(gui.QPainter.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        color = gui.QColor("#c64d39" if self.isDown() else "#505865")
        painter.setPen(gui.QPen(color, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if self.symbol in ("single", "dual"):
            painter.drawRoundedRect(core.QRectF(-7.5, -6.5, 15, 13), 2.5, 2.5)
            if self.symbol == "dual":
                painter.drawLine(core.QPointF(0, -6.5), core.QPointF(0, 6.5))
            else:
                painter.drawLine(core.QPointF(-7.5, 0), core.QPointF(7.5, 0))
        else:
            if self.symbol == "bottom":
                painter.rotate(90)
            painter.drawLine(7, -7, 7, 7)
            painter.drawLine(-7, 0, 3, 0)
            painter.drawPolyline(gui.QPolygonF([core.QPointF(-1, -4), core.QPointF(3, 0),
                                                core.QPointF(-1, 4)]))


class FileLabel(qt.QLabel):
    def setText(self, text):
        self.full_text = text
        super().setText(self.fontMetrics().elidedText(text, Qt.ElideMiddle, self.width() - 8))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(self.full_text)


class RatioDialog(Sheet):
    def __init__(self, studio):
        super().__init__(studio, "宽高比", 406)
        self.setStyleSheet(STYLE + self.styleSheet())
        self.content.setContentsMargins(18, 14, 18, 16)
        self.content.setSpacing(6)
        self.studio = studio
        self.ratio = studio.ratio
        self.preview = qt.QLabel()
        self.preview.setFixedSize(344, 166)
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet("background:#f2f3f5;border:1px solid #eaebee;border-radius:10px;")
        self.content.addWidget(self.preview)
        row = qt.QHBoxLayout()
        self.content.addLayout(row)
        self.slider = ColorSlider(Qt.Horizontal)
        self.slider.setAccessibleName("宽高比")
        self.slider.setRange(-1, len(RATIOS) - 1)
        self.slider.setFixedHeight(30)
        self.slider.setToolTip("拖动或用方向键选择画幅")
        self.slider.setValue(RATIOS.index(self.ratio) if self.ratio else -1)
        self.slider.valueChanged.connect(self.select_ratio)
        row.addWidget(self.slider, 1)
        self.shape = qt.QLabel()
        self.shape.setFixedSize(28, 28)
        row.addWidget(self.shape)
        self.value = label("")
        self.value.setStyleSheet("background:#ffede9;color:#bc3827;border-radius:13px;")
        self.value.setFixedSize(58, 26)
        self.value.setAlignment(Qt.AlignCenter)
        row.addWidget(self.value)
        self.details = label("", "hint")
        self.content.addWidget(self.details)
        buttons = self.buttons("应用", default=True)
        reset = qt.QPushButton("原始比例")
        reset.clicked.connect(lambda: self.slider.setValue(-1))
        buttons.insertWidget(0, reset)
        buttons.itemAt(buttons.count() - 1).widget().setObjectName("primary")
        for button in self.findChildren(qt.QPushButton):
            button.setCursor(Qt.PointingHandCursor)
            if button.objectName() != "close":
                button.setFixedHeight(32)
        self.update_preview()

    def select_ratio(self, index):
        self.ratio = RATIOS[index] if index >= 0 else None
        self.update_preview()

    def update_preview(self):
        frame = crop_frame(self.studio.original, self.ratio)
        height, width = frame.shape[:2]
        thumb = crop_frame(self.studio.full_thumbnail, self.ratio)
        h, w = thumb.shape[:2]
        image = gui.QImage(thumb.tobytes(), w, h, w * 3, gui.QImage.Format_RGB888)
        self.preview.setPixmap(gui.QPixmap.fromImage(image).scaled(
            self.preview.size() - core.QSize(16, 16), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.value.setText(self.ratio or "原图")
        shape = gui.QPixmap(28, 28)
        shape.fill(Qt.transparent)
        painter = gui.QPainter(shape)
        painter.setRenderHint(gui.QPainter.Antialiasing)
        painter.setPen(gui.QPen(gui.QColor("#747989"), 1.5))
        units = tuple(map(int, self.ratio.split(":"))) if self.ratio else (width, height)
        size = core.QSize(*units).scaled(22, 22, Qt.KeepAspectRatio)
        rect = qt.QStyle.alignedRect(Qt.LeftToRight, Qt.AlignCenter, size, shape.rect())
        painter.drawRoundedRect(rect, 2, 2)
        painter.end()
        self.shape.setPixmap(shape)
        status = "居中裁切" if self.ratio else "原始比例"
        self.details.setText(f"{status} · 输出 {width} × {height}")


class ResizeGrip(qt.QWidget):
    def __init__(self, parent, edges=Qt.RightEdge | Qt.BottomEdge):
        super().__init__(parent)
        self.edges = edges
        self.origin = None
        self.corner = bool(edges & (Qt.LeftEdge | Qt.RightEdge) and edges & (Qt.TopEdge | Qt.BottomEdge))
        if self.corner:
            diagonal = bool(edges & Qt.LeftEdge) == bool(edges & Qt.TopEdge)
            self.setCursor(Qt.SizeFDiagCursor if diagonal else Qt.SizeBDiagCursor)
        else:
            self.setCursor(Qt.SizeHorCursor if edges & (Qt.LeftEdge | Qt.RightEdge) else Qt.SizeVerCursor)
        self.setToolTip("拖动调整窗口大小")
        self.setStyleSheet("background:transparent;")
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.align()

    def align(self):
        size = self.parentWidget().size()
        w = h = 18 if self.corner else 6
        x = size.width() - w if self.edges & Qt.RightEdge else 0
        y = size.height() - h if self.edges & Qt.BottomEdge else 0
        if not self.edges & (Qt.LeftEdge | Qt.RightEdge):
            x, w = 18, size.width() - 36
        if not self.edges & (Qt.TopEdge | Qt.BottomEdge):
            y, h = 18, size.height() - 36
        self.setGeometry(x, y, w, h)
        self.raise_()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.origin = event.globalPos()
            self.initial = self.parentWidget().geometry()
            event.accept()

    def mouseMoveEvent(self, event):
        if self.origin is None or not event.buttons() & Qt.LeftButton:
            return
        window = self.parentWidget()
        rect = core.QRect(self.initial)
        delta = event.globalPos() - self.origin
        if self.edges & Qt.LeftEdge:
            rect.setLeft(min(rect.left() + delta.x(), rect.right() - window.minimumWidth() + 1))
        if self.edges & Qt.RightEdge:
            rect.setWidth(max(window.minimumWidth(), rect.width() + delta.x()))
        if self.edges & Qt.TopEdge:
            rect.setTop(min(rect.top() + delta.y(), rect.bottom() - window.minimumHeight() + 1))
        if self.edges & Qt.BottomEdge:
            rect.setHeight(max(window.minimumHeight(), rect.height() + delta.y()))
        window.setGeometry(rect)
        event.accept()

    def mouseReleaseEvent(self, event):
        self.origin = None

    def paintEvent(self, event):
        if self.edges != (Qt.RightEdge | Qt.BottomEdge):
            return
        painter = gui.QPainter(self)
        painter.setRenderHint(gui.QPainter.Antialiasing)
        painter.setPen(gui.QPen(gui.QColor("#a5aab7"), 1.2, Qt.SolidLine, Qt.RoundCap))
        for length in (4, 8):
            painter.drawLine(14 - length, 14, 14, 14 - length)


class DockHandle(qt.QWidget):
    def __init__(self, studio):
        super().__init__(studio.editor)
        self.studio = studio
        self.start = None
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setToolTip("拖动调整面板大小，双击恢复默认尺寸")
        self.hide()

    def align(self):
        studio = self.studio
        if studio.panel.parentWidget() is not studio.editor:
            self.hide()
            return
        rect = studio.panel.geometry()
        right = studio.dock_side == "right"
        self.setCursor(Qt.SizeHorCursor if right else Qt.SizeVerCursor)
        if right:
            self.setGeometry(rect.left() - 6, rect.top(), 13, rect.height())
        else:
            self.setGeometry(rect.left(), rect.top() - 6, rect.width(), 13)
        self.show()
        self.raise_()

    def paintEvent(self, event):
        painter = gui.QPainter(self)
        active = self.underMouse() or self.start is not None
        painter.setPen(gui.QPen(gui.QColor("#ef806c" if active else "#e1e3e8"), 2 if active else 1))
        if self.studio.dock_side == "right":
            painter.drawLine(6, 0, 6, self.height())
        else:
            painter.drawLine(0, 6, self.width(), 6)

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.start = event.globalPos()
            self.size_at_press = self.studio.panel.size()
            self.update()

    def mouseMoveEvent(self, event):
        if self.start is None or not event.buttons() & Qt.LeftButton:
            return
        delta = (self.start - event.globalPos()) / (self.studio.page_zoom.slider.value() / 100)
        if self.studio.dock_side == "right":
            self.studio.right_width = self.size_at_press.width() + delta.x()
        else:
            self.studio.bottom_height = self.size_at_press.height() + delta.y()
        self.studio.resize_dock()

    def mouseReleaseEvent(self, event):
        self.start = None
        self.update()

    def mouseDoubleClickEvent(self, event):
        if self.studio.dock_side == "right":
            self.studio.right_width = None
        else:
            self.studio.bottom_height = None
        self.studio.resize_dock()


class PanelGrip(qt.QLabel):
    # 吸附与脱离使用不同阈值，避免在边界上反复切换。
    reach = 130
    snap = 48
    release = 80

    def __init__(self, studio):
        super().__init__("⠿   操作面板")
        self.studio = studio
        self.setObjectName("grip")
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("拖动分离面板，靠近右侧或底部归位")
        self.start = None
        self.snapped = False
        self.side = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and not self.studio.returning:
            self.start = event.globalPos()
            self.dragging = False
            self.side = None
            self.armed = self.studio.toolbox.isVisible()
            self.snapped = False
            origin = self.studio.toolbox.pos() if self.armed else self.studio.screen_point(self.studio.panel, core.QPoint())
            self.offset = self.start - origin
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event):
        if self.start is None or not event.buttons() & Qt.LeftButton:
            return
        if not self.dragging:
            if (event.globalPos() - self.start).manhattanLength() < qt.QApplication.startDragDistance():
                return
            self.dragging = True
        if not self.studio.toolbox.isVisible():
            self.studio.detach_panel()
            self.grabMouse()
            self.offset += self.studio.toolbox.mapToGlobal(core.QPoint()) - self.studio.toolbox.pos()
        self.follow(event.globalPos())
        event.accept()

    def follow(self, point):
        box = self.studio.toolbox
        position = point - self.offset
        right = self.studio.dock_area("right")
        bottom = self.studio.dock_area("bottom")
        gap = right.right() + 1 - box.frameGeometry().width() - position.x()
        # 使用鼠标在可见停靠区内的位置，允许从任意位置抓住面板。
        def distance_to(rect):
            return max(0, rect.left() - point.x(), point.x() - rect.right(),
                       rect.top() - point.y(), point.y() - rect.bottom())

        right_distance = distance_to(right)
        bottom_distance = distance_to(bottom)
        bottom_gap = bottom.top() - point.y()
        if not self.armed:
            origin = right if self.studio.dock_side == "right" else bottom
            self.armed = not origin.contains(point)
            box.move(position)
            return
        distances = {"right": right_distance, "bottom": bottom_distance}
        side = min(distances, key=distances.get)
        if right.contains(point) and bottom.contains(point):
            # 右下角重叠时，按距外侧边缘的距离选择方向。
            side = "right" if right.right() - point.x() <= bottom.bottom() - point.y() else "bottom"
        elif self.side and distances[self.side] < self.reach and distances[self.side] <= distances[side] + 20:
            side = self.side
        distance = distances[side]
        self.snapped = distance <= (self.release if self.snapped and self.side == side else self.snap)
        self.side = side
        text = ("⠿   归位到右侧" if side == "right" else "⠿   归位到底部") if self.snapped else "⠿   操作面板"
        if self.text() != text:
            self.setText(text)
        t = max(0.0, min(1.0, (self.reach - distance) / (self.reach - self.snap)))
        strength = t * t * (3 - 2 * t)
        # 保留鼠标与浮窗的相对位置，限制吸附位移，避免突然跳动。
        delta = gap if side == "right" else bottom_gap
        pull = round(max(-48, min(48, delta)) * strength)
        position += core.QPoint(pull, 0) if side == "right" else core.QPoint(0, pull)
        box.move(position)
        self.studio.show_target(strength, side)

    def mouseReleaseEvent(self, event):
        if self.start is None:
            return
        if self.dragging and self.studio.toolbox.isVisible():
            self.follow(event.globalPos())
        self.start = None
        self.releaseMouse()
        event.accept()
        self.setCursor(Qt.OpenHandCursor)
        self.setText("⠿   操作面板")
        if self.snapped and self.studio.toolbox.isVisible():
            self.studio.dock_side = self.side
            self.studio.return_panel()
        else:
            self.studio.target.hide()


class AdjustmentValue(qt.QSpinBox):
    def nudge(self, amount):
        self.interpretText()
        self.setValue(self.value() + amount)
        self.lineEdit().deselect()


class ColorSlider(qt.QSlider):
    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            option = qt.QStyleOptionSlider()
            self.initStyleOption(option)
            handle = self.style().subControlRect(qt.QStyle.CC_Slider, option,
                                                  qt.QStyle.SC_SliderHandle, self)
            span = self.width() - handle.width()
            if handle.contains(event.pos()):
                super().mousePressEvent(event)
                return
            position = event.x() - handle.width() // 2
            self.setValue(qt.QStyle.sliderValueFromPosition(
                self.minimum(), self.maximum(), position, span, option.upsideDown))
        super().mousePressEvent(event)


def choices(parent, layout, names, exclusive=True, segmented=False):
    group = qt.QButtonGroup(parent)
    group.setExclusive(exclusive)
    row = qt.QHBoxLayout()
    row.setSpacing(3 if segmented else 6)
    for index, name in enumerate(names):
        button = qt.QPushButton(name)
        button.setCheckable(True)
        button.setObjectName("segment" if segmented else "choice")
        button.setCursor(Qt.PointingHandCursor)
        group.addButton(button, index)
        row.addWidget(button, 1)
    if segmented:
        track = qt.QFrame()
        track.setObjectName("segments")
        row.setContentsMargins(3, 3, 3, 3)
        track.setLayout(row)
        layout.addWidget(track)
    else:
        layout.addLayout(row)
    return group


class Histogram(qt.QWidget):
    def __init__(self, parent):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint | Qt.BypassGraphicsProxyWidget)
        self.setWindowTitle("通道直方图")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMouseTracking(True)
        self.series = []
        self.hover = None
        self.drag_offset = None
        self.resize(436, 494)
        self.title = label("通道直方图")
        self.title.setParent(self)
        self.title.setStyleSheet("font-size:16px;font-weight:600;background:transparent;")
        self.title.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.readout = qt.QLabel(self)
        self.readout.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.readout.setStyleSheet("background:#30323a;color:white;font-size:13px;"
                                   "padding:5px 10px;border-radius:14px;")
        self.readout.hide()
        self.close_button = qt.QPushButton("×", self)
        self.close_button.setObjectName("windowButton")
        self.close_button.setAccessibleName("关闭直方图")
        self.close_button.clicked.connect(self.close)
        self.source = qt.QButtonGroup(self)
        for i, text in enumerate(("当前结果", "原图")):
            button = qt.QPushButton(text, self)
            button.setObjectName("view")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            self.source.addButton(button, i)
        self.source.button(0).setChecked(True)
        self.source.buttonClicked.connect(parent.update_histogram)
        self.grip = ResizeGrip(self)
        self.setCursor(Qt.ArrowCursor)

    def resizeEvent(self, event):
        self.title.setGeometry(18, 12, self.width() - 64, 28)
        self.close_button.setGeometry(self.width() - 42, 12, 28, 28)
        self.source.button(0).setGeometry(16, 49, 86, 30)
        self.source.button(1).setGeometry(108, 49, 58, 30)
        self.grip.align()

    def plot(self, space, parts, names, source):
        self.space = space
        self.title.setText(space + " · 通道直方图")
        self.source_text = source
        self.series = [(name, np.bincount(pixels(part).ravel(), minlength=256))
                       for name, part in zip(names, parts)]
        self.hover = None
        self.readout.hide()
        self.setMinimumSize(388, 102 + 112 * len(self.series))
        self.update()

    def axes(self, name):
        if name.endswith(" H"):
            return "0°", "360°"
        if self.space in ("HSI", "CMYK") and name != "调色图 · 亮度 Y":
            return "0%", "100%"
        return "0", "255"

    def chart(self, index):
        step = (self.height() - 102) // len(self.series)
        return core.QRect(27, 121 + index * step, self.width() - 54, step - 61)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and event.y() < 46:
            self.drag_offset = event.globalPos() - self.pos()

    def mouseReleaseEvent(self, event):
        self.drag_offset = None

    def leaveEvent(self, event):
        self.clear_hover()

    def clear_hover(self):
        if self.hover is not None:
            self.update(self.chart(self.hover[0]))
            self.hover = None
            self.readout.hide()

    def mouseMoveEvent(self, event):
        if self.drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self.drag_offset)
            return
        cursor = Qt.OpenHandCursor if event.y() < 46 else Qt.ArrowCursor
        if self.cursor().shape() != cursor:
            self.setCursor(cursor)
        for index, (name, counts) in enumerate(self.series):
            rect = self.chart(index)
            if not rect.contains(event.pos()):
                continue
            bin_id = round((event.x() - rect.x()) * 255 / (rect.width() - 1))
            if self.hover == (index, bin_id):
                return
            if self.hover is not None and self.hover[0] != index:
                self.update(self.chart(self.hover[0]))
            self.hover = index, bin_id
            unit = self.axes(name)[1]
            value = (f"{bin_id * 360 / 255:.1f}°" if unit == "360°" else
                     f"{bin_id * 100 / 255:.1f}%" if unit == "100%" else str(bin_id))
            self.readout.setText(f"{name}  {value}  ·  {counts[bin_id]:,} 像素")
            self.readout.adjustSize()
            x = min(event.x() + 12, self.width() - self.readout.width() - 8)
            self.readout.move(max(8, x), rect.top() - self.readout.height() - 3)
            self.readout.show()
            self.readout.raise_()
            self.update(rect)
            return
        self.clear_hover()

    def paintEvent(self, event):
        painter = gui.QPainter(self)
        painter.setRenderHint(gui.QPainter.Antialiasing)
        painter.setPen(gui.QColor("#dee1e7"))
        painter.setBrush(gui.QColor("#fafafa"))
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 15, 15)
        if not self.series:
            return
        painter.setPen(gui.QColor("#6d7381"))
        painter.drawText(170, 48, self.width() - 188, 32, Qt.AlignRight | Qt.AlignVCenter,
                         f"{self.source_text} · {self.series[0][1].sum():,} 像素")
        colors = {"R": "#e56a5a", "G": "#389978", "B": "#5985d5", "C": "#30a5b4",
                  "M": "#ca639b", "Y": "#ba8734", "K": "#52586a", "Cr": "#dc7661", "Cb": "#628bcb"}
        for index, (name, counts) in enumerate(self.series):
            rect = self.chart(index)
            card = rect.adjusted(-12, -30, 12, 27)
            if not event.region().intersects(card):
                continue
            painter.setPen(gui.QColor("#e5e7ec"))
            painter.setBrush(Qt.white)
            painter.drawRoundedRect(card, 10, 10)
            color = gui.QColor(colors.get(name.split()[-1], "#8581be"))
            peak = counts.max()
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(core.QPointF(rect.left() + 4, rect.top() - 14), 4, 4)
            painter.setPen(gui.QColor("#30333e"))
            painter.drawText(rect.left() + 15, rect.top() - 9, name)
            painter.setPen(gui.QColor("#6d7381"))
            painter.drawText(rect.left(), rect.top() - 27, rect.width(), 24,
                             Qt.AlignRight | Qt.AlignVCenter, f"峰值 {peak:,}")
            painter.setPen(gui.QColor("#eceef2"))
            for fraction in (0, 0.5, 1):
                y = rect.bottom() - round(fraction * (rect.height() - 1))
                painter.drawLine(rect.left(), y, rect.right(), y)
            painter.setPen(gui.QPen(color, 1.2))
            painter.setRenderHint(gui.QPainter.Antialiasing, False)
            for bin_id in np.flatnonzero(counts):
                x = rect.left() + round(bin_id * (rect.width() - 1) / 255)
                y = rect.bottom() - max(1, round(counts[bin_id] / peak * (rect.height() - 1)))
                painter.drawLine(x, rect.bottom(), x, y)
            painter.setRenderHint(gui.QPainter.Antialiasing)
            if self.hover and self.hover[0] == index:
                x = rect.left() + round(self.hover[1] * (rect.width() - 1) / 255)
                painter.setPen(gui.QPen(gui.QColor("#6d7381"), 1, Qt.DashLine))
                painter.drawLine(x, rect.top(), x, rect.bottom())
            painter.setPen(gui.QColor("#6d7381"))
            start, end = self.axes(name)
            axis = core.QRect(rect.left(), rect.bottom() + 2, rect.width(), 22)
            painter.drawText(axis, Qt.AlignLeft | Qt.AlignVCenter, start)
            painter.drawText(axis, Qt.AlignRight | Qt.AlignVCenter, end)
            if name.endswith((" Cr", " Cb")):
                painter.drawText(axis, Qt.AlignCenter, "128 中性")


class Preview(qt.QLabel):
    def __init__(self, message):
        super().__init__(message)
        self.setObjectName("photo")
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(qt.QSizePolicy.Ignored, qt.QSizePolicy.Ignored)
        self.source = None
        self.original = None
        self.divider = 0.5
        self.divider_drag = None
        self.lens = None
        self.zoom = 2.0
        self.pixel_scale = None
        self.setMouseTracking(True)

    def show_array(self, data):
        height, width = data.shape[:2]
        image = gui.QImage(data.tobytes(), width, height, width*3, gui.QImage.Format_RGB888)
        self.source = gui.QPixmap.fromImage(image)
        self.fit()

    def fit(self):
        if self.source:
            if self.pixel_scale:
                self.setPixmap(self.source.scaled(self.source.size() / self.pixel_scale, Qt.KeepAspectRatio, Qt.FastTransformation))
            else:
                self.setPixmap(self.source.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def image_rect(self):
        pixmap = self.pixmap()
        if not pixmap:
            return core.QRect()
        return qt.QStyle.alignedRect(Qt.LeftToRight, Qt.AlignCenter, pixmap.size(), self.rect())

    def paintEvent(self, event):
        if not self.source:
            super().paintEvent(event)
            return
        rect = self.image_rect()
        if rect.isEmpty():
            return
        painter = gui.QPainter(self)
        painter.drawPixmap(rect, self.pixmap())
        if self.original is not None:
            x = rect.x() + round(self.divider * rect.width())
            painter.save()
            painter.setClipRect(rect.x(), rect.y(), x - rect.x(), rect.height())
            painter.setRenderHint(gui.QPainter.SmoothPixmapTransform)
            painter.drawPixmap(rect, self.original)
            painter.restore()
            x = min(x, rect.right())
            # 双层细线兼顾明暗背景，线宽不随页面缩放而增加。
            for color, width in [(gui.QColor(0, 0, 0, 95), 3), (gui.QColor(255, 255, 255, 235), 1)]:
                pen = gui.QPen(color, width)
                pen.setCosmetic(True)
                painter.setPen(pen)
                painter.drawLine(x, rect.top(), x, rect.bottom())
        if self.lens is not None:
            self.paint_lens(painter, rect)

    def paint_lens(self, painter, rect):
        u, v = self.lens
        center = core.QPointF(rect.x() + u * rect.width(), rect.y() + v * rect.height())
        radius = min(66, rect.width() // 3, rect.height() // 3)
        if radius < 2:
            return
        path = gui.QPainterPath()
        path.addEllipse(center, radius, radius)
        painter.setRenderHint(gui.QPainter.Antialiasing)
        painter.save()
        painter.setClipPath(path)
        painter.setClipRect(rect, Qt.IntersectClip)
        painter.translate(center)
        painter.scale(self.zoom, self.zoom)
        painter.translate(-center)
        painter.drawPixmap(rect, self.source)
        painter.restore()
        painter.setPen(gui.QPen(gui.QColor("#f2755e"), 2))
        painter.drawPath(path)

    def mousePressEvent(self, event):
        if self.original is not None and event.button() == Qt.LeftButton:
            rect = self.image_rect()
            if rect.contains(event.pos()):
                line = rect.left() + round(rect.width() * self.divider)
                offset = event.x() - line
                self.divider_drag = offset if abs(offset) <= 12 else 0
                if not self.divider_drag:
                    self.move_divider(event.x())
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.original is not None and self.divider_drag is not None and event.buttons() & Qt.LeftButton:
            self.move_divider(event.x() - self.divider_drag)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.divider_drag is not None:
            self.move_divider(event.x() - self.divider_drag)
            self.divider_drag = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def move_divider(self, x):
        rect = self.image_rect()
        if rect.width():
            self.divider = max(0, min(1, (x - rect.x()) / rect.width()))
            self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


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

    def run(self):
        try:
            self.operation(self)
        except Exception as error:
            self.error = error


def run_task(parent, title, operation):
    task = FileTask(operation)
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


def export_image(task, path, fmt, original, alpha, settings, revision):
    temp = None
    try:
        height, width = original.shape[:2]
        result = np.empty_like(original)
        rows = max(1, 500000 // width)
        for start in range(0, height, rows):
            if task.isInterruptionRequested():
                return
            part = slice(start, min(height, start + rows))
            result[part] = process_rgb(original[part], settings)
            task.progress.emit(80 * part.stop // height)
        output = Image.fromarray(result)
        if alpha is not None:
            mask = Image.fromarray(alpha)
            if fmt == "PNG":
                output.putalpha(mask)
            else:
                background = Image.new("RGB", output.size, "white")
                background.paste(output, mask=mask)
                output = background
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            output.save(stream, format=fmt)
        task.progress.emit(90)
        with Image.open(temp) as image:
            if image.format != fmt or image.size != output.size:
                raise ValueError("导出格式校验失败")
            image.load()
        if task.isInterruptionRequested():
            return
        if revision != ProjectStore.revision(path):
            raise ValueError("目标文件已被修改，已停止导出。")
        os.replace(temp, path)
        task.committed = True
    finally:
        if temp:
            temp.unlink(missing_ok=True)


class Studio(qt.QWidget):
    run_task = staticmethod(run_task)

    def __init__(self, project_root=None):
        super().__init__()
        self.setWindowTitle("彩色图像处理系统")
        self.setMinimumSize(840, 470)
        self.resize(1270, 760)
        self.setStyleSheet(STYLE)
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
        self.autosave.setToolTip("返回、切图或关闭时保存修改。导出图片单独执行。")
        self.autosave.hide()
        self.timer = core.QTimer(self, singleShot=True, interval=45)
        self.timer.timeout.connect(self.refresh)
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
        body = self.body = qt.QHBoxLayout()
        body.setSpacing(8)
        root.addLayout(body, 1)
        self.before = Preview("点击右上角 + 打开图片，或按 Ctrl+V 粘贴")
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
                self.open_button = qt.QPushButton("+")
                self.open_button.setObjectName("open")
                self.open_button.setFixedSize(30, 30)
                self.open_button.setToolTip("打开本地图片")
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
                    image.installEventFilter(self)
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
        panel, controls = card()
        self.panel = panel
        panel.setFixedWidth(self.docked_width())
        body.addWidget(panel)
        self.dock_handle = DockHandle(self)
        panel.installEventFilter(self)
        # 独立顶层窗口没有原生所有者，主窗口最小化后仍可从任务栏访问。
        self.toolbox = qt.QDialog(None, Qt.Window | Qt.FramelessWindowHint)
        self.toolbox.setAttribute(Qt.WA_TranslucentBackground)
        self.toolbox.setStyleSheet(STYLE)
        self.toolbox.setWindowTitle("操作面板")
        self.toolbox.setModal(False)
        self.tool_paste = qt.QShortcut(gui.QKeySequence.Paste, self.toolbox)
        self.tool_paste.activated.connect(self.paste_image)
        self.toolbox.setLayout(qt.QVBoxLayout())
        self.toolbox.layout().setContentsMargins(0, 0, 0, 0)
        self.toolbox.setMinimumSize(296, 210)
        self.toolbox_grip = ResizeGrip(self.toolbox)
        self.resize_grips = [self.toolbox_grip]
        for edges in (Qt.LeftEdge, Qt.RightEdge, Qt.TopEdge, Qt.BottomEdge,
                      Qt.TopEdge | Qt.LeftEdge, Qt.TopEdge | Qt.RightEdge, Qt.BottomEdge | Qt.LeftEdge):
            self.resize_grips.append(ResizeGrip(self.toolbox, edges))
        self.toolbox.finished.connect(self.attach_panel)
        self.toolbox_save = qt.QShortcut(gui.QKeySequence.Save, self.toolbox)
        self.toolbox_save.activated.connect(self.project_button.click)
        app = qt.QApplication.instance()
        app.screenRemoved.connect(self.ensure_toolbox_visible)
        for screen in app.screens():
            screen.availableGeometryChanged.connect(self.ensure_toolbox_visible)
        title = qt.QHBoxLayout()
        self.grip = PanelGrip(self)
        title.addWidget(self.grip, 1)
        self.returning = False
        self.target = qt.QFrame(self.editor)
        self.target.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.target.setObjectName("dockTarget")
        self.target.setStyleSheet("QFrame#dockTarget {background:rgba(255,241,237,110);border:2px solid #f27865;border-radius:14px;}")
        self.target_opacity = qt.QGraphicsOpacityEffect(self.target)
        self.target.setGraphicsEffect(self.target_opacity)
        self.target.hide()
        self.dock_animation = core.QParallelAnimationGroup(self)
        self.dock_move = core.QPropertyAnimation(self.toolbox, b"pos")
        self.dock_fade = core.QPropertyAnimation(self.toolbox, b"windowOpacity")
        for animation in (self.dock_move, self.dock_fade):
            animation.setDuration(150)
            animation.setEasingCurve(core.QEasingCurve.OutCubic)
            self.dock_animation.addAnimation(animation)
        self.dock_animation.finished.connect(self.toolbox.reject)
        self.attach_button = PanelActionButton()
        self.attach_button.clicked.connect(self.return_panel)
        self.attach_button.hide()
        self.layout_button = PanelActionButton()
        self.layout_button.clicked.connect(self.switch_layout)
        self.layout_button.hide()
        title.addWidget(self.layout_button)
        title.addWidget(self.attach_button)
        self.position_button = qt.QPushButton("下方")
        self.position_button.setObjectName("view")
        self.position_button.setToolTip("切换操作面板位置")
        self.position_button.clicked.connect(self.switch_dock)
        title.addWidget(self.position_button)
        controls.addLayout(title)
        self.panel_scroll = qt.QScrollArea()
        self.panel_scroll.setFrameShape(qt.QFrame.NoFrame)
        self.panel_scroll.setWidgetResizable(True)
        self.panel_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.panel_scroll.setMinimumSize(0, 0)
        self.panel_scroll.setStyleSheet("""
            QScrollArea {border:0;}
            QScrollBar:vertical {width:8px;background:transparent;}
            QScrollBar::handle:vertical {background:#c3c6cf;border-radius:4px;min-height:28px;}
            QScrollBar::handle:vertical:hover {background:#9398a6;}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background:transparent;}
        """)
        controls.addWidget(self.panel_scroll, 1)
        content = qt.QWidget()
        self.groups = qt.QBoxLayout(qt.QBoxLayout.TopToBottom, content)
        self.groups.setContentsMargins(0, 0, 0, 0)
        self.panel_scroll.setWidget(content)
        self.adjustment_group = qt.QFrame()
        self.adjustment_group.setObjectName("adjustmentGroup")
        self.adjustments = qt.QVBoxLayout(self.adjustment_group)
        self.groups.addWidget(self.adjustment_group)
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
            slider.sliderReleased.connect(self.record_edit)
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
        controls.addWidget(self.hint)
        self.groups.addStretch()
        self.layout_panel()
        self.dock_handle.align()
        self.toolbox.installEventFilter(self)
        self.space_states = {}
        self.active_space = None
        self.set_space()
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

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.panel.parentWidget() is self.editor:
            self.resize_dock()
        self.update_headers()

    def update_headers(self):
        compact = (self.editor.width() - self.docked_width() < 630 and
                   self.panel.parentWidget() is self.editor and self.dock_side == "right")
        narrow = self.editor.width() < 880
        self.header.setSpacing(6 if narrow else 9)
        self.version_button.setText("另存版本" if narrow else "另存当前编辑")
        self.ratio_button.setStyleSheet("padding:0 8px;" if narrow else "")
        self.pixel_button.setStyleSheet("padding:0 8px;" if narrow else "")
        self.result_header.setDirection(qt.QBoxLayout.TopToBottom if compact else qt.QBoxLayout.LeftToRight)
        self.original_header.setFixedHeight(self.result_header.sizeHint().height())

    def docked_width(self):
        default = 252 if self.width() < 1024 else 268
        limit = min(520, int(self.editor.width() * 0.42), self.editor.width() - 480)
        return max(244, min(limit, default if self.right_width is None else self.right_width))

    def docked_height(self):
        limit = min(420, self.editor.height() // 2, self.editor.height() - 290)
        return max(180, min(limit, 264 if self.bottom_height is None else self.bottom_height))

    def resize_dock(self):
        if self.dock_side == "right":
            self.panel.setFixedWidth(self.docked_width())
        else:
            self.panel.setFixedHeight(self.docked_height())
        self.update_headers()
        self.editor.layout().activate()
        self.dock_handle.align()

    def switch_layout(self):
        self.dual_column = self.groups.direction() != qt.QBoxLayout.LeftToRight
        self.size_toolbox()

    def size_toolbox(self):
        self.toolbox.resize(core.QSize(620, 320) if self.dual_column else core.QSize(324, 540))
        self.layout_panel()

    def layout_panel(self):
        floating = self.panel.parentWidget() is self.toolbox
        width, height = self.toolbox.width(), self.toolbox.height()
        bottom = not floating and self.dock_side == "bottom"
        side_by_side = bottom or (floating and self.dual_column and width >= 580)
        self.groups.setDirection(qt.QBoxLayout.LeftToRight if side_by_side else qt.QBoxLayout.TopToBottom)
        self.groups.setStretch(0, int(side_by_side))
        self.groups.setStretch(2, int(side_by_side))
        self.groups.setStretch(3, int(not side_by_side))
        self.groups.setSpacing(12 if side_by_side else 9)
        maximum = qt.QWIDGETSIZE_MAX
        self.divider.setMaximumSize(1 if side_by_side else maximum, maximum if side_by_side else 1)
        margins = (12, 10, 12, 12) if floating else (12, 6, 4, 8)
        self.panel.layout().setContentsMargins(*margins)
        self.divider.setVisible(not floating)
        for group in (self.adjustment_group, self.channel_group):
            group.layout().setContentsMargins(*((10, 8, 10, 8) if floating else (0, 0, 0, 0)))
        if floating:
            if side_by_side:
                self.layout_button.set_symbol("single", "切换为单栏")
            else:
                self.layout_button.set_symbol("dual", "切换为双栏")
            self.attach_button.set_symbol(self.dock_side, "归位到右侧" if self.dock_side == "right" else "归位到底部")
            self.grip.setText("⠿  面板" if width < 346 else "⠿   操作面板")
            for grip in self.resize_grips:
                grip.align()
        spacing = 6
        if floating:
            baseline = 320 if side_by_side else 540
            spacing = max(4, min(18, 6 + (height - baseline) // 14))
        if bottom:
            spacing = 3
        self.adjustments.setSpacing(spacing)
        self.channels.setSpacing(spacing)

    def show_reset_menu(self):
        if self.reset_menu.isVisible():
            self.reset_menu.close()
            return
        self.position_reset_menu()

    def position_reset_menu(self):
        button = self.reset_button
        floating = self.panel.parentWidget() is self.toolbox
        top = button.rect().topRight()
        bottom = button.rect().bottomRight()
        if floating:
            top, bottom = button.mapToGlobal(top), button.mapToGlobal(bottom)
        else:
            top, bottom = self.screen_point(button, top), self.screen_point(button, bottom)
        area = (qt.QApplication.screenAt(bottom) or qt.QApplication.primaryScreen()).availableGeometry()
        proxy = self.graphicsProxyWidget()
        if proxy and not floating:
            view = proxy.scene().views()[0].viewport()
            bounds = core.QRect(view.mapToGlobal(core.QPoint()), view.size()).intersected(area)
            if bounds.contains(bottom):
                area = bounds
        size = self.reset_menu.sizeHint()
        x = max(area.left(), min(bottom.x() - size.width() + 1, area.right() - size.width() + 1))
        y = bottom.y() + 5
        if y + size.height() > area.bottom() + 1:
            y = max(area.top(), top.y() - size.height() - 4)
        point = core.QPoint(x, y)
        if self.reset_menu.isVisible():
            self.reset_menu.move(point)
        else:
            self.reset_menu.popup(point)

    def switch_dock(self):
        self.dock_side = "bottom" if self.dock_side == "right" else "right"
        if self.toolbox.isVisible():
            self.return_panel()
        else:
            self.place_panel()

    def place_panel(self):
        self.body.removeWidget(self.panel)
        self.editor.layout().removeWidget(self.panel)
        self.panel.setMinimumSize(0, 0)
        self.panel.setMaximumSize(qt.QWIDGETSIZE_MAX, qt.QWIDGETSIZE_MAX)
        bottom = self.dock_side == "bottom"
        self.position_button.setText("右侧" if bottom else "下方")
        if bottom:
            self.editor.layout().addWidget(self.panel)
            self.panel.setFixedHeight(self.docked_height())
        else:
            self.body.addWidget(self.panel)
            self.panel.setFixedWidth(self.docked_width())
        self.panel.setStyleSheet("")
        self.layout_panel()
        self.update_headers()
        self.panel.show()
        self.dock_handle.align()

    def toggle_histogram(self, visible):
        self.folder_menu.hist_label.hide()
        if visible:
            self.update_histogram()
        self.histogram.setVisible(visible)

    def update_histogram(self):
        if self.thumbnail is None:
            return
        space = self.space.checkedButton().text()
        names = list(SPACES[space])
        data = self.pixel_region() if self.pixel_center is not None else self.thumbnail
        source = "1:1 局部" if self.pixel_center is not None else "预览"
        if self.histogram.source.checkedId():
            parts = split(data, space)
        elif self.mode.checkedId() == 1:
            names = [self.channel.checkedButton().text()]
            parts = [self.process(data)[:, :, 0] / 255]
        else:
            rgb = self.process(data)
            parts = split(rgb, space)
            if self.mode.checkedId() == 2 and len(parts) == 3:
                names.append("调色图 · 亮度 Y")
                parts.append(split(rgb, "YCrCb")[0])
        self.histogram.plot(space, parts, names, source)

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
        scale = self.page_zoom.slider.value() / 100
        w = min(width, max(1, int(min(v.width() for v in views) * scale)))
        h = min(height, max(1, int(min(v.height() for v in views) * scale)))
        x = max(0, min(width - w, self.pixel_center.x() - w // 2))
        y = max(0, min(height - h, self.pixel_center.y() - h // 2))
        self.pixel_origin = (x, y)
        return self.frame[y:y+h, x:x+w]

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind in (core.QEvent.Move, core.QEvent.Resize) and obj in (
                getattr(self, "reset_button", None), getattr(self, "toolbox", None), getattr(self, "panel", None)):
            self.reposition_reset_menu()
        if obj is getattr(self, "panel", None) and kind in (core.QEvent.Move, core.QEvent.Resize):
            self.dock_handle.align()
        if isinstance(obj, Preview) and getattr(self, "pixel_center", None) is not None:
            if kind == core.QEvent.MouseButtonPress and event.button() == Qt.LeftButton and obj.original is None:
                self.pixel_drag = event.pos()
                return True
            if kind == core.QEvent.MouseMove and event.buttons() & Qt.LeftButton and obj.original is None:
                delta = event.pos() - getattr(self, "pixel_drag", event.pos())
                self.pixel_drag = event.pos()
                height, width = self.frame.shape[:2]
                pos = self.pixel_center - delta * (self.page_zoom.slider.value() / 100)
                self.pixel_center = core.QPoint(max(0, min(width-1, pos.x())), max(0, min(height-1, pos.y())))
                self.refresh()
                return True
            if kind == core.QEvent.Resize:
                self.schedule()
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
            self.reference.show_array(self.pixel_region() if self.pixel_center is not None else self.thumbnail)
            self.caption.setText("原图")

    def end_compare(self):
        self.results.setCurrentIndex(int(self.mode.checkedId() == 2))
        if self.original is not None:
            self.refresh()


    def reposition_reset_menu(self):
        if getattr(self, "reset_menu", None) and self.reset_menu.isVisible():
            core.QTimer.singleShot(0, self.update_reset_anchor)

    def update_reset_anchor(self):
        if self.reset_menu.isVisible():
            self.position_reset_menu()

    def screen_point(self, widget, point):
        proxy = self.graphicsProxyWidget()
        if proxy is None:
            return widget.mapToGlobal(point)
        view = proxy.scene().views()[0]
        scene_point = proxy.mapToScene(core.QPointF(widget.mapTo(self, point)))
        return view.viewport().mapToGlobal(view.mapFromScene(scene_point))

    def dock_rect(self, side=None):
        margins = self.editor.layout().contentsMargins()
        edge = self.editor.width() - margins.right()
        if (side or self.dock_side) == "bottom":
            height = self.docked_height()
            return core.QRect(margins.left(), self.editor.height() - margins.bottom() - height,
                              edge - margins.left(), height)
        top = self.body.geometry().top()
        left = edge - self.docked_width()
        return core.QRect(left, top, self.docked_width(), self.body.geometry().height())

    def dock_area(self, side=None):
        rect = self.dock_rect(side)
        area = core.QRect(self.screen_point(self.editor, rect.topLeft()),
                          self.screen_point(self.editor, rect.bottomRight()))
        proxy = self.graphicsProxyWidget()
        if proxy:
            viewport = proxy.scene().views()[0].viewport()
            visible = core.QRect(viewport.mapToGlobal(core.QPoint()), viewport.size())
            area = area.intersected(visible)
        return area

    def show_target(self, strength, side=None):
        if not strength:
            self.target.hide()
            return
        self.target.setGeometry(self.dock_rect(side))
        self.target_opacity.setOpacity(strength)
        self.target.show()
        self.target.raise_()

    def return_panel(self):
        if self.returning:
            return
        self.returning = True
        self.show_target(1)
        area = self.dock_area()
        self.dock_move.setStartValue(self.toolbox.pos())
        # 宽面板先贴近停靠边，再淡出，避免横跨画布。
        edge = area.right() + 1 - self.toolbox.frameGeometry().width()
        delta = max(-80, min(80, edge - self.toolbox.x()))
        lift = max(-100, min(100, area.y() - self.toolbox.y()))
        if self.dock_side == "bottom":
            delta = 0
        self.dock_move.setEndValue(self.toolbox.pos() + core.QPoint(delta, lift))
        self.dock_fade.setStartValue(1.0)
        self.dock_fade.setEndValue(0.0)
        self.dock_animation.start()

    def ensure_toolbox_visible(self):
        if self.toolbox.isVisible() and not any(
                screen.availableGeometry().contains(self.toolbox.frameGeometry().center())
                for screen in qt.QApplication.screens()):
            area = qt.QApplication.primaryScreen().availableGeometry()
            self.toolbox.move(area.center() - self.toolbox.rect().center())

    def detach_panel(self):
        self.dock_handle.hide()
        self.body.removeWidget(self.panel)
        self.editor.layout().removeWidget(self.panel)
        self.panel.setMinimumSize(0, 0)
        self.panel.setMaximumHeight(qt.QWIDGETSIZE_MAX)
        self.position_button.hide()
        self.panel.setMaximumWidth(qt.QWIDGETSIZE_MAX)
        self.toolbox.layout().addWidget(self.panel)
        self.panel.setStyleSheet("""
            QFrame#card {background:#f6f7f9;border:1px solid #dce0e6;border-radius:16px;}
            QFrame#adjustmentGroup, QFrame#channelGroup {
                background:white;border:1px solid #e6e8ed;border-radius:12px;
            }
            QFrame#card QLabel, QFrame#card QCheckBox, QFrame#card QSlider,
            QFrame#card QWidget#page, QFrame#card QWidget#channels {background:transparent;}
            QScrollArea, QScrollArea > QWidget > QWidget {background:transparent;}
        """)
        self.update_headers()
        self.attach_button.show()
        self.layout_button.show()
        for button in self.window_buttons:
            button.show()
        self.panel.show()
        self.size_toolbox()
        self.toolbox.showNormal()

    def attach_panel(self):
        self.dock_animation.stop()
        self.returning = False
        self.toolbox.setWindowOpacity(1.0)
        self.grip.start = None
        self.grip.setCursor(Qt.OpenHandCursor)
        self.grip.setText("⠿   操作面板")
        self.toolbox.layout().removeWidget(self.panel)
        self.attach_button.hide()
        self.layout_button.hide()
        for button in self.window_buttons:
            button.hide()
        self.position_button.show()
        self.place_panel()
        self.target.hide()

    def schedule(self):
        if self.original is not None:
            self.timer.start()
            if not any(slider.isSliderDown() for slider in self.sliders):
                self.record_edit()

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

    def update_output_labels(self, clipped=0):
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
        if clipped:
            hint += f"\n本次 HSI 调整裁剪 {clipped:,} 个像素"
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
        return process_rgb(data, self.settings())

    def refresh(self):
        if self.original is None:
            return
        dirty = self.settings() != self.saved_settings
        self.project_button.setText("保存到文件夹" if self.page.folder else "保存项目")
        if dirty:
            self.project_button.setText(self.project_button.text() + " *")
        self.project_button.setToolTip("有未保存修改" if dirty else "项目已保存" if self.project else "保存项目")
        self.caption.setToolTip("")
        if self.histogram.isVisible():
            self.update_histogram()
        if self.results.currentIndex() == 2:
            return
        data = self.pixel_region() if self.pixel_center is not None else self.thumbnail
        clipping = []
        result = process_rgb(data, self.settings(), clipping=clipping)
        self.update_output_labels(clipping[0] if clipping else 0)
        for preview in self.previews:
            preview.pixel_scale = self.page_zoom.slider.value() / 100 if self.pixel_center is not None else None
        self.before.show_array(data)
        if self.split_button.isChecked():
            self.after.original = self.before.source
        if self.mode.checkedId() == 2:
            self.preview_channels(result)
            return
        self.after.show_array(result)
        name = self.channel.checkedButton().text() if self.mode.checkedId() else "合并"
        self.caption.setText(self.space.checkedButton().text()+" · "+name)

    def preview_channels(self, rgb):
        space = self.space.checkedButton().text()
        images = [np.repeat(pixels(part)[:, :, None], 3, axis=2)
                  for part in split(rgb, space)]
        names = SPACES[space].copy()
        if len(images) == 3:
            images.append(rgb)
            names.append("合并结果" if self.grid_output.isChecked() else "调色结果")
        for (title, preview), name, image in zip(self.tiles, names, images):
            title.setText(name)
            preview.show_array(image)
        self.caption.setText(space + (" · 合并结果分量" if self.grid_output.isChecked() else " · 调色后全部通道"))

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
        if self.pages.currentWidget() is self.editor and self.page.folder:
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
            if not self.confirm_switch():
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
        self.hist_button.setChecked(False)
        self.split_button.setChecked(False)
        self.recording = False
        self.pixel_center = None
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
        self.before.setText("点击右上角 + 打开图片，或按 Ctrl+V 粘贴")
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

    def apply_settings(self, settings):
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
        self.timer.stop()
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
        if self.project is None or self.project.is_relative_to(self.store.archive):
            return self.save_as()
        if self.store.revision(self.project) != self.project_revision:
            if not ask(self, "项目已变化", "磁盘上的项目已修改或移走，另存为新版本？"):
                return False
            return self.save_as()
        return self.write_project(self.project, replace=True)

    def write_project(self, path, replace):
        settings = self.settings()
        try:
            original, alpha, thumbnail = self.original, self.alpha, self.thumbnail
            revision = self.project_revision if replace else None
            if not run_task(self, "正在保存项目", lambda task: self.store.save(
                    path, original, process_rgb(thumbnail, settings), settings, replace=replace,
                    alpha=alpha, task=task, revision=revision)):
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
        if self.page.folder:
            self.page.folder = path.parent
        self.page.name = path.stem
        self.page.clipboard = None
        self.saved_settings = settings
        self.image_name = path.stem
        self.update_info()
        self.timer.stop()
        self.refresh()
        self.caption.setText("项目已保存")
        self.caption.setToolTip(str(path))
        return True

    def confirm_switch(self):
        if self.original is None or self.settings() == self.saved_settings:
            return True
        if self.page.folder and self.autosave.isChecked():
            return self.save_project()
        box = Sheet(self, "保存项目")
        box.message("当前编辑尚未保存，是否保存项目？")
        row = box.buttons("保存项目", default=True)
        discard = qt.QPushButton("放弃更改")
        discard.setObjectName("primary")
        discard.clicked.connect(lambda: box.done(2))
        row.insertWidget(2, discard)
        choice = box.exec_()
        box.deleteLater()
        return choice == 2 or (choice == qt.QDialog.Accepted and self.save_project())

    def closeEvent(self, event):
        if not self.confirm_switch():
            event.ignore()
            return
        super().closeEvent(event)

    def open_project(self, path, *, record=True):
        if record and not self.confirm_switch():
            return False
        try:
            result = []
            revision = self.store.revision(path)
            if not run_task(self, "正在打开项目", lambda task: result.append(self.store.load(path))):
                return False
            if revision != self.store.revision(path):
                raise ValueError("项目在读取期间发生变化，请重新打开。")
            rgb, settings = result[0]
        except (OSError, ValueError, MemoryError) as error:
            notice(self, "打开项目失败", str(error))
            return False
        self.set_image(rgb, path.stem, path, settings, record=record)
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

    def load_file(self, path, *, record=True, folder=None):
        path = Path(path)
        result = []
        try:
            with Image.open(path) as image:
                if getattr(image, "n_frames", 1) > 1 or image.mode in ("I", "F", "I;16", "I;16B", "I;16L"):
                    if not ask(self, "导入图片", "仅处理首帧，按 8 位通道转换。继续？"):
                        return False
                if not run_task(self, "正在读取图片", lambda task: result.append(self.decode_image(image))):
                    return False
                rgb = result[0]
        except (OSError, ValueError, Image.DecompressionBombError, ImageCms.PyCMSError) as error:
            notice(self, "读取失败", str(error))
            return False
        if record and not self.confirm_switch():
            return False
        self.set_image(rgb, path.stem, source=path, record=record, folder=folder)
        return True

    @staticmethod
    def decode_image(image):
        image = ImageOps.exif_transpose(image)
        if image.mode.startswith("I;16"):
            image = Image.fromarray((np.asarray(image, dtype=np.uint16) >> 8).astype(np.uint8))
        alpha = image.convert("RGBA").getchannel("A") if "A" in image.getbands() or "transparency" in image.info else None
        if image.info.get("icc_profile"):
            profile = ImageCms.ImageCmsProfile(BytesIO(image.info["icc_profile"]))
            base = image if image.mode in ("CMYK", "L") else image.convert("RGB")
            rgb = ImageCms.profileToProfile(base, profile, ImageCms.createProfile("sRGB"), outputMode="RGB")
        else:
            rgb = image.convert("RGB")
        if alpha is not None:
            rgb.putalpha(alpha)
        return rgb

    def update_info(self):
        self.version_button.setVisible(self.project is not None)
        self.autosave.setVisible(bool(self.page.folder))
        self.project_button.setText("保存到文件夹" if self.page.folder else "保存项目")
        self.project_button.setToolTip("保存到当前文件夹，返回时自动保存修改 (Ctrl+S)" if self.page.folder else
                                       "保存当前项目，已有项目会更新 (Ctrl+S)")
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
        if not self.confirm_switch():
            return False
        self.set_image(rgb, Path(name).stem, folder=self.page.folder)
        return True

    def set_image(self, rgb, name, project=None, settings=None, *, source=None, record=True, folder=None):
        if record:
            self.set_history([*self.history, self.page])
        self.alpha = np.asarray(rgb.getchannel("A")) if "A" in rgb.getbands() else None
        rgb = rgb.convert("RGB")
        original = np.asarray(rgb)
        rgb.thumbnail((1200, 1200))
        thumbnail = np.asarray(rgb)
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
        self.project_revision = self.store.revision(project) if project else None
        self.source_path = source
        self.page = ImagePage(name, project or source, project is not None, folder=folder)
        if self.page.path is None:
            self.page.clipboard = np.dstack((original, self.alpha)) if self.alpha is not None else original
        self.image_name = name
        self.hist_button.setEnabled(True)
        self.lens_button.setEnabled(True)
        self.split_button.setChecked(False)
        self.after.divider = 0.5
        self.reset()
        if settings:
            self.apply_settings(settings)
        else:
            self.timer.stop()
            self.refresh()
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
    image = gui.QPixmap(20, 20)
    image.fill(Qt.transparent)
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
    """窗口控件位于视口外，页面缩放和滚动时始终可用。"""
    def __init__(self, window):
        super().__init__(window)
        self.setFixedHeight(46)
        self.setStyleSheet(STYLE + """
            QToolButton {background:transparent;border:none;border-radius:8px;}
            QToolButton:hover {background:#edeff2;}
            QToolButton:pressed {background:#e2e4e8;}
            QToolButton#close:hover {background:#ffdfd8;}
            QToolButton::menu-indicator {image:none;}
        """)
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


class StudioWindow(qt.QGraphicsView):
    """缩放整个工作区，并按可用的逻辑尺寸重新排版。"""
    def __init__(self, project_root=None):
        super().__init__()
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setFrameShape(qt.QFrame.NoFrame)
        self.viewport().setMouseTracking(True)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setBackgroundBrush(gui.QColor("#fafafa"))
        self.setRenderHint(gui.QPainter.SmoothPixmapTransform)
        self.setScene(qt.QGraphicsScene(self))
        self.studio = Studio(project_root)
        self.setWindowTitle(self.studio.windowTitle())
        self.setWindowIcon(window_icon("app"))
        self.title_bar = TitleBar(self)
        self.setViewportMargins(0, self.title_bar.height(), 0, 0)
        self.proxy = self.scene().addWidget(self.studio)
        self.studio.page_zoom.changed.connect(self.layout_page)
        self.horizontalScrollBar().valueChanged.connect(self.studio.reposition_reset_menu)
        self.verticalScrollBar().valueChanged.connect(self.studio.reposition_reset_menu)
        self.offsets = {}
        self.current_page = self.studio.editor
        self.studio.pages.currentChanged.connect(self.restore_scroll)
        for control in (self.studio.page_zoom, self.studio.browser.page_zoom):
            control.fit_button.clicked.connect(self.fit_window)
        for key, change in [("Ctrl+-", -10), ("Ctrl+=", 10), ("Ctrl++", 10), ("Ctrl+0", 0)]:
            shortcut = qt.QShortcut(gui.QKeySequence(key), self)
            shortcut.activated.connect(lambda step=change: self.studio.page_zoom.step(step))
        self.setMinimumSize(980, 640)
        self.resize(1270, 760)
        self.layout_page()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == core.QEvent.WindowStateChange and hasattr(self, "proxy"):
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
                self.studio.show_editor()
                event.acceptProposedAction()

    def fit_window(self):
        size = self.maximumViewportSize()
        scale = min(size.width() / 840, size.height() / 470, 1.0)
        self.studio.page_zoom.slider.setValue(int(scale * 100))
        self.horizontalScrollBar().setValue(0)
        self.verticalScrollBar().setValue(0)

    def restore_scroll(self):
        horizontal, vertical = self.horizontalScrollBar(), self.verticalScrollBar()
        self.offsets[self.current_page] = (horizontal.value(), vertical.value())
        self.current_page = self.studio.pages.currentWidget()
        x, y = self.offsets.get(self.current_page, (0, 0))
        horizontal.setValue(x)
        vertical.setValue(y)

    def layout_page(self):
        menu = self.studio.folder_menu
        menu.close_labels()
        menu.set_docked(self.isMaximized() or self.isFullScreen())
        scale = self.studio.page_zoom.slider.value() / 100
        self.setTransform(gui.QTransform.fromScale(scale, scale))
        size = self.viewport().size()
        logical = core.QSize(int(size.width() / scale), int(size.height() / scale))
        self.studio.resize(logical.expandedTo(self.studio.minimumSize()))
        menu.update_size()
        self.setSceneRect(self.proxy.sceneBoundingRect())
        self.studio.reposition_reset_menu()
        if self.studio.pixel_center is not None:
            self.studio.schedule()

    def moveEvent(self, event):
        super().moveEvent(event)
        if hasattr(self, "studio"):
            self.studio.reposition_reset_menu()

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        if not event.buttons():
            point = self.proxy.mapFromScene(self.mapToScene(event.pos())).toPoint()
            self.studio.folder_menu.track_pointer(point)

    def mouseReleaseEvent(self, event):
        point = self.proxy.mapFromScene(self.mapToScene(event.pos())).toPoint()
        self.studio.folder_menu.clicked_at(point)
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event):
        menu = self.studio.folder_menu
        menu.blocked = None
        if menu.rename_edit is None and not menu.menu_open and not qt.QApplication.activePopupWidget():
            menu.close_labels()
        super().leaveEvent(event)

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier and event.angleDelta().y():
            anchor = self.mapToScene(event.pos())
            self.studio.page_zoom.step(10 if event.angleDelta().y() > 0 else -10)
            offset = self.mapFromScene(anchor) - event.pos()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() + offset.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() + offset.y())
            event.accept()
            return
        super().wheelEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "proxy"):
            self.title_bar.setFixedWidth(self.width())
            self.layout_page()

    def closeEvent(self, event):
        if not self.studio.confirm_switch():
            event.ignore()
            return
        self.studio.toolbox.hide()
        self.studio.histogram.hide()
        super().closeEvent(event)


if __name__ == "__main__":
    qt.QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    app = qt.QApplication(sys.argv)
    window = StudioWindow()
    window.show()
    sys.exit(app.exec_())
