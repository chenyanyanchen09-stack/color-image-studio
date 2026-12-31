"""编辑器控件与图像预览。"""
import numpy as np
from PyQt5 import QtCore as core, QtGui as gui, QtWidgets as qt

from project_browser import Sheet
from image_pipeline import RATIOS, crop_frame
from styles import STYLE
from navigation import icon_canvas

Qt = core.Qt


def tool_icon(name):
    icon = gui.QIcon()
    for state, color in [(gui.QIcon.Off, "#585e6b"), (gui.QIcon.On, "#d64b36")]:
        image = icon_canvas(18)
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
        painter.scale(self.width() / 28, self.height() / 28)
        color = gui.QColor("#585e6b")
        painter.setPen(gui.QPen(color, 1.55, Qt.SolidLine, Qt.RoundCap))
        painter.drawEllipse(core.QPointF(), 7.5, 7.5)
        painter.drawLine(core.QPointF(0, -0.4), core.QPointF(0, 3.6))
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(core.QPointF(0, -3.35), 1.1, 1.1)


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
        image = preview_image(thumb)
        if image.hasAlphaChannel():
            background = gui.QPixmap(image.size())
            painter = gui.QPainter(background)
            painter.drawTiledPixmap(background.rect(), checkerboard())
            painter.drawImage(0, 0, image)
            painter.end()
            image = background.toImage()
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


class Histogram(qt.QWidget):
    def __init__(self, parent):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint)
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

    def plot(self, space, series, source):
        self.space = space
        self.title.setText(space + " · 通道直方图")
        self.source_text = source
        self.series = series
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


def preview_image(data):
    height, width, channels = data.shape
    fmt = gui.QImage.Format_RGBA8888 if channels == 4 else gui.QImage.Format_RGB888
    return gui.QImage(data.tobytes(), width, height, width * channels, fmt)


def checkerboard():
    tile = gui.QPixmap(16, 16)
    tile.fill(gui.QColor("#ffffff"))
    painter = gui.QPainter(tile)
    for x, y in ((0, 0), (8, 8)):
        painter.fillRect(x, y, 8, 8, gui.QColor("#dce0e6"))
    painter.end()
    return tile


class Preview(qt.QLabel):
    def __init__(self, message):
        super().__init__(message)
        self.setObjectName("photo")
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(qt.QSizePolicy.Ignored, qt.QSizePolicy.Ignored)
        self.source = None
        self.checker = checkerboard()
        self.original = None
        self.divider = 0.5
        self.divider_drag = None
        self.lens = None
        self.zoom = 2.0
        self.pixel_scale = None
        self.setMouseTracking(True)

    def show_array(self, data):
        self.source = gui.QPixmap.fromImage(preview_image(data))
        self.update()

    def image_rect(self):
        if not self.source:
            return core.QRect()
        if self.pixel_scale:
            size = self.source.size() / self.pixel_scale
        else:
            size = self.source.size().scaled(self.size(), Qt.KeepAspectRatio)
        size = size.expandedTo(core.QSize(1, 1))
        return qt.QStyle.alignedRect(Qt.LeftToRight, Qt.AlignCenter, size, self.rect())

    def paintEvent(self, event):
        if not self.source:
            super().paintEvent(event)
            return
        rect = self.image_rect()
        if rect.isEmpty():
            return
        painter = gui.QPainter(self)
        painter.setRenderHint(gui.QPainter.SmoothPixmapTransform, self.pixel_scale is None)
        if self.source.hasAlphaChannel():
            painter.drawTiledPixmap(rect, self.checker)
        painter.drawPixmap(rect, self.source)
        if self.original is not None:
            x = rect.x() + round(self.divider * rect.width())
            painter.save()
            painter.setClipRect(rect.x(), rect.y(), x - rect.x(), rect.height())
            if self.original.hasAlphaChannel():
                painter.drawTiledPixmap(rect, self.checker)
            painter.drawPixmap(rect, self.original)
            painter.restore()
            x = min(x, rect.right())
            # 双层细线兼顾明暗背景，线宽不随画布缩放而增加。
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
        if self.source.hasAlphaChannel():
            painter.drawTiledPixmap(rect, self.checker)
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
