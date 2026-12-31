"""本次运行中访问过的页面，以及返回和刷新控件。"""
from dataclasses import dataclass
from pathlib import Path

from PyQt5 import QtCore as core, QtGui as gui, QtWidgets as qt

Qt = core.Qt
HISTORY_LIMIT = 30


class PopupMenu(qt.QMenu):
    """独立绘制圆角菜单和边框。"""
    def __init__(self, parent):
        super().__init__()
        flags = Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint
        self.setParent(parent, flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("""
            QMenu {background:white;border:1px solid #e3e4e8;border-radius:12px;padding:6px;menu-scrollable:1;}
            QMenu::item {padding:8px 22px 8px 14px;border-radius:8px;}
            QMenu::item:selected {background:#ffede9;color:#bc3827;}
            QMenu::item:disabled {color:#9b9da7;}
            QMenu::separator {height:1px;background:#e4e5e9;margin:4px 6px;}
        """)


@dataclass
class FolderPage:
    folder: Path | None
    all_projects: bool = False
    query: str = ""
    scroll: int = 0

    def title(self, store, *, include_query=True):
        if self.all_projects:
            name = "所有项目"
        elif self.folder is None:
            name = "所有文件夹"
        elif self.folder == store.trash:
            name = "回收站"
        elif self.folder == store.archive:
            name = "已归档"
        else:
            name = store.label(self.folder)
        return name + (" · " + self.query if include_query and self.query else "")


@dataclass(eq=False)
class ImagePage:
    name: str
    path: Path | None = None
    project: bool = False
    clipboard: object = None
    folder: Path | None = None

    def title(self, store):
        if self.project:
            return store.label(self.path.parent) + " / " + self.name
        if self.folder:
            return store.label(self.folder) + " / " + self.name
        return self.name


def recent_pages(pages):
    # 本地文件按路径重开，剪贴板图片需要保留像素数据。
    retained = []
    clipboard_bytes = 0
    for page in reversed(pages[-HISTORY_LIMIT:]):
        if isinstance(page, ImagePage) and page.clipboard is not None:
            clipboard_bytes += page.clipboard.nbytes
            if clipboard_bytes > 128 * 1024 ** 2 and retained:
                break
        retained.append(page)
    return retained[::-1]


def icon_canvas(size):
    # 留出高分屏所需像素，绘制和控件布局仍使用逻辑尺寸。
    canvas = gui.QPixmap(size * 2, size * 2)
    canvas.setDevicePixelRatio(2)
    canvas.fill(Qt.transparent)
    return canvas


def navigation_icon(back):
    icon = gui.QIcon()
    for mode, color in [(gui.QIcon.Normal, "#292b33"), (gui.QIcon.Disabled, "#b3b6bf")]:
        image = icon_canvas(20)
        painter = gui.QPainter(image)
        painter.setRenderHint(gui.QPainter.Antialiasing)
        painter.setPen(gui.QPen(gui.QColor(color), 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if back:
            painter.drawLine(3, 10, 18, 10)
            painter.drawLine(3, 10, 10, 3)
            painter.drawLine(3, 10, 10, 17)
        else:
            painter.drawArc(3, 3, 14, 14, 45 * 16, 305 * 16)
            painter.drawLine(16, 2, 16, 7)
            painter.drawLine(11, 7, 16, 7)
        painter.end()
        icon.addPixmap(image, mode)
    return icon


class PageZoom(qt.QToolButton):
    changed = core.pyqtSignal(int)

    def __init__(self, page):
        super().__init__(page)
        self.setAccessibleName("页面缩放")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(32, 32)
        self.setStyleSheet("""
            QToolButton {border:0;border-radius:16px;background:transparent;}
            QToolButton:hover, QToolButton:pressed {background:#eaeaf0;}
            QToolButton::menu-indicator {image:none;}
        """)
        icon = icon_canvas(20)
        painter = gui.QPainter(icon)
        painter.setRenderHint(gui.QPainter.Antialiasing)
        painter.setPen(gui.QPen(gui.QColor("#191b20"), 1.35, Qt.SolidLine, Qt.RoundCap))
        painter.drawEllipse(core.QRectF(1.5, 1.5, 14, 14))
        painter.drawLine(5, 9, 12, 9)
        painter.drawLine(14, 14, 19, 19)
        painter.end()
        self.setIcon(gui.QIcon(icon))
        self.setIconSize(core.QSize(20, 20))
        popup = PopupMenu(self)
        content = qt.QWidget()
        content.setStyleSheet("""
            QWidget {background:white;}
            QPushButton {border-radius:15px;padding:0 12px;}
        """)
        row = qt.QHBoxLayout(content)
        row.setContentsMargins(4, 4, 4, 4)
        self.slider = qt.QSlider(Qt.Horizontal)
        self.slider.setRange(60, 180)
        self.slider.setSingleStep(10)
        self.slider.setPageStep(20)
        self.slider.setFixedWidth(144)
        self.slider.setAccessibleName("页面缩放比例")
        self.slider.setValue(100)
        self.reset = qt.QPushButton()
        self.reset.setFixedWidth(65)
        self.reset.setToolTip("恢复到 100% (Ctrl+0)")
        self.reset.clicked.connect(lambda: self.slider.setValue(100))
        for sign, amount in [("−", -10), ("+", 10)]:
            button = qt.QPushButton(sign)
            button.setFixedSize(30, 30)
            button.setStyleSheet("QPushButton {padding:0;font-size:18px;border-radius:15px;}")
            button.clicked.connect(lambda checked, step=amount: self.step(step))
            row.addWidget(button)
            if amount < 0:
                row.addWidget(self.slider)
        row.addWidget(self.reset)
        self.fit_button = qt.QPushButton("适配窗口")
        self.reset.setFixedHeight(30)
        self.fit_button.setFixedHeight(30)
        row.addWidget(self.fit_button)
        action = qt.QWidgetAction(popup)
        action.setDefaultWidget(content)
        popup.addAction(action)
        self.setMenu(popup)
        self.setPopupMode(qt.QToolButton.InstantPopup)
        self.slider.valueChanged.connect(self.update_value)
        self.update_value(100)

    def update_value(self, value):
        self.reset.setText(f"{value}%")
        self.setToolTip(f"页面缩放 {value}%\nCtrl+滚轮调整，Ctrl+0 恢复")
        self.changed.emit(value)

    def step(self, amount):
        if self.isEnabled():
            self.slider.setValue(self.slider.value() + amount if amount else 100)

class RefreshButton(qt.QToolButton):
    def __init__(self):
        super().__init__()
        self.turn = core.QVariantAnimation(self, duration=580, startValue=0.0, endValue=360.0)
        self.turn.valueChanged.connect(self.update_angle)
        self.angle = 0

    def update_angle(self, value):
        self.angle = value
        self.update()

    def paintEvent(self, event):
        if not self.angle:
            super().paintEvent(event)
            return
        painter = gui.QPainter(self)
        painter.setRenderHint(gui.QPainter.SmoothPixmapTransform)
        painter.translate(self.width() / 2, self.height() / 2)
        painter.rotate(self.angle)
        self.icon().paint(painter, core.QRect(-9, -9, 18, 18))


class Navigation(qt.QWidget):
    def __init__(self, owner, store):
        super().__init__(owner)
        self.owner = owner
        self.store = store
        self.setStyleSheet("""
            QToolButton {border:0;border-radius:16px;background:transparent;}
            QToolButton:hover {background:#eaeaf0;}
            QToolButton:pressed {background:#ffede9;}
        """)
        layout = qt.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.back = qt.QToolButton()
        self.reload = RefreshButton()
        self.back.setToolTip("返回 (Alt+←)\n按住查看历史记录")
        self.reload.setToolTip("刷新 (Ctrl+R)")
        for button, name in [(self.back, "返回"), (self.reload, "刷新")]:
            button.setAccessibleName(name)
            button.setFixedSize(32, 32)
            button.setIconSize(core.QSize(18, 18))
            button.setIcon(navigation_icon(button is self.back))
            button.setCursor(Qt.PointingHandCursor)
            layout.addWidget(button)
        self.hold = core.QTimer(self, interval=420, singleShot=True)
        self.hold.timeout.connect(self.show_history)
        self.back.pressed.connect(self.hold.start)
        self.back.released.connect(self.hold.stop)
        self.back.clicked.connect(lambda: owner.go_back(len(owner.history) - 1))
        self.reload.clicked.connect(self.refresh_page)
        self.feedback = qt.QLabel(owner)
        self.feedback.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.feedback.setStyleSheet("background:#30323a;color:white;padding:7px 14px;border-radius:15px;")
        self.feedback.hide()
        self.feedback_timer = core.QTimer(self, singleShot=True, interval=1400)
        self.feedback_timer.timeout.connect(self.feedback.hide)
        self.back_shortcut = qt.QShortcut(gui.QKeySequence("Alt+Left"), owner)
        self.back_shortcut.setAutoRepeat(False)
        self.back_shortcut.activated.connect(self.back.click)
        self.refresh_shortcut = qt.QShortcut(gui.QKeySequence("Ctrl+R"), owner)
        self.refresh_shortcut.setAutoRepeat(False)
        self.refresh_shortcut.activated.connect(self.reload.click)
        self.sync()

    def refresh_page(self):
        self.reload.turn.stop()
        self.reload.turn.start()
        self.reload.repaint()
        result = self.owner.reload_page()
        if result is False:
            return
        self.feedback.setText(result or "已刷新项目库")
        self.feedback.adjustSize()
        pos = self.feedback.parentWidget().mapFromGlobal(
            self.reload.mapToGlobal(self.reload.rect().bottomLeft()))
        self.feedback.move(pos.x(), pos.y() + 8)
        self.feedback.show()
        self.feedback.raise_()
        self.feedback_timer.start()

    def set_shortcuts_enabled(self, enabled):
        self.back_shortcut.setEnabled(enabled)
        self.refresh_shortcut.setEnabled(enabled)

    def sync(self):
        self.back.setEnabled(bool(self.owner.history))

    def show_history(self):
        if not self.back.isDown():
            return
        self.back.setDown(False)
        menu = PopupMenu(self)
        owner = self.owner
        for index in reversed(range(len(owner.history))):
            title = owner.history[index].title(self.store)
            text = menu.fontMetrics().elidedText(title, Qt.ElideMiddle, 310)
            action = menu.addAction(text.replace("&", "&&"))
            action.setData(index)
        menu.triggered.connect(lambda action: owner.go_back(action.data()))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.back.mapToGlobal(core.QPoint(0, self.back.height())))
