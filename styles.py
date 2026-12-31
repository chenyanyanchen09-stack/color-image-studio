"""编辑器和浮动面板共用的 Qt 样式。"""
import re

from PyQt5 import QtWidgets as qt


def scaled_style(style, scale):
    def pixels(match):
        value = int(match.group(1))
        if abs(value) <= 1:
            return match.group(0)
        return f"{round(value * scale)}px"

    return re.sub(r"(-?\d+)px", pixels, style)


class LayoutMetrics:
    """记录一次设计尺寸，每次从原值计算，避免连续缩放累积取整误差。"""
    def __init__(self, root):
        self.layouts = []
        self.spacers = []
        self.controls = []
        self.styles = []
        self.collect(root.layout())

    def collect(self, layout):
        self.layouts.append((layout, layout.getContentsMargins(), layout.spacing()))
        for index in range(layout.count()):
            item = layout.itemAt(index)
            widget = item.widget()
            if item.layout():
                self.collect(item.layout())
            elif item.spacerItem():
                spacer = item.spacerItem()
                self.spacers.append((spacer, spacer.sizeHint(), spacer.sizePolicy()))
            elif widget:
                if widget.styleSheet() and widget.objectName() != "flyout":
                    self.styles.append((widget, widget.styleSheet()))
                if not isinstance(widget, (qt.QStackedWidget, qt.QScrollArea)) and widget.objectName() != "card":
                    icon = widget.iconSize() if isinstance(widget, qt.QAbstractButton) else None
                    self.controls.append((widget, widget.minimumSize(), widget.maximumSize(), icon))
                if isinstance(widget, qt.QStackedWidget):
                    for page in range(widget.count()):
                        child = widget.widget(page)
                        if child.layout():
                            self.collect(child.layout())
                elif widget.layout() and not isinstance(widget, qt.QAbstractScrollArea):
                    self.collect(widget.layout())

    def apply(self, scale):
        for widget, style in self.styles:
            widget.setStyleSheet(scaled_style(style, scale))
        for widget, minimum, maximum, icon in self.controls:
            if icon is not None:
                widget.setIconSize(icon * scale)
            for size, limit, set_min, set_max in (
                    (minimum.width(), maximum.width(), widget.setMinimumWidth, widget.setMaximumWidth),
                    (minimum.height(), maximum.height(), widget.setMinimumHeight, widget.setMaximumHeight)):
                if size:
                    set_min(max(1, round(size * scale)))
                if limit < qt.QWIDGETSIZE_MAX:
                    set_max(max(1, round(limit * scale)))
        for spacer, size, policy in self.spacers:
            spacer.changeSize(round(size.width() * scale), round(size.height() * scale),
                              policy.horizontalPolicy(), policy.verticalPolicy())
        for layout, margins, spacing in self.layouts:
            layout.setContentsMargins(*(round(n * scale) for n in margins))
            if spacing >= 0:
                layout.setSpacing(round(spacing * scale))
            layout.invalidate()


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
QPushButton#open {font-size:13px;padding:0 10px;border-radius:14px;color:#b64030;background:#fff0ec;border-color:#f5d2c9;}
QPushButton#open:hover {background:#ffdfd8;}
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


TITLE_STYLE = """
QToolButton {background:transparent;border:none;border-radius:8px;}
QToolButton:hover {background:#edeff2;}
QToolButton:pressed {background:#e2e4e8;}
QToolButton#close:hover {background:#ffdfd8;}
QToolButton::menu-indicator {image:none;}
"""


PANEL_SCROLL_STYLE = """
QScrollArea {border:0;}
QScrollBar:vertical {width:8px;background:transparent;}
QScrollBar::handle:vertical {background:#c3c6cf;border-radius:4px;min-height:28px;}
QScrollBar::handle:vertical:hover {background:#9398a6;}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {background:transparent;}
"""


FLOATING_PANEL_STYLE = """
QFrame#card {background:#f6f7f9;border:1px solid #dce0e6;border-radius:16px;}
QFrame#adjustmentGroup, QFrame#channelGroup {
    background:white;border:1px solid #e6e8ed;border-radius:12px;
}
QFrame#card QLabel, QFrame#card QCheckBox, QFrame#card QSlider,
QFrame#card QWidget#page, QFrame#card QWidget#channels {background:transparent;}
QScrollArea, QScrollArea > QWidget > QWidget {background:transparent;}
"""
